"""Explicit frontend profiles. Original bytes and normalized drafts are always retained.

This is an import boundary, not a solver or a certification of model stability.
"""

import json
import math
from dataclasses import dataclass
from typing import Any

from pydantic import ValidationError

from fea_backend.domain.models import (
    BuildingDefinition,
    CanonicalModel,
    Contract,
    FrameEndGeometry,
    FrameStiffnessModifiers,
    Issue,
    RectangularOpening,
    SurfaceStiffnessModifiers,
)
from fea_backend.domain.sections import CALCULATOR_VERSION, circular_properties
from fea_backend.domain.serialization import digest
from fea_backend.domain.validation import reference_issues
from fea_backend.errors import BackendError

PROFILES = frozenset(
    {
        "frontend-fea2d-v1",
        "frontend-fea3d-v2",
        "frontend-fea3d-legacy-v0",
        "frontend-fea3d-workspace-v1",
    }
)


@dataclass(frozen=True)
class ImporterResult:
    source_hash: str
    profile_version: str
    source_json: bytes
    normalized_json: bytes | None
    canonical_model: CanonicalModel | None
    issues: tuple[Issue, ...]
    mapping: tuple[tuple[str, str], ...]


class Reader:
    def __init__(self) -> None:
        self.issues: list[Issue] = []
        self.mapping: list[tuple[str, str]] = []

    def issue(self, code: str, pointer: str, message: str, *, warning: bool = False) -> None:
        self.issues.append(
            Issue(
                code=code,
                pointer=pointer,
                message=message,
                stage="input",
                severity="warning" if warning else "error",
            )
        )

    def object(self, value: Any, allowed: str, pointer: str) -> dict[str, Any]:
        if not isinstance(value, dict):
            raise BackendError("SOURCE_SCHEMA_INVALID", "Expected an object", pointer)
        for key in value.keys() - set(allowed.split()):
            escaped = str(key).replace("~", "~0").replace("/", "~1")
            self.issue(
                "UNKNOWN_SOURCE_FIELD",
                f"{pointer}/{escaped}",
                "Unknown field retained in original source; semantics require review",
            )
        return value

    def rows(self, value: Any, pointer: str) -> list[Any]:
        if not isinstance(value, list):
            raise BackendError("SOURCE_SCHEMA_INVALID", "Expected an array", pointer)
        return value

    def number(self, value: Any, pointer: str, factor: float = 1) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise BackendError("SOURCE_SCHEMA_INVALID", "Finite number required", pointer)
        try:
            result = value * factor
            if math.isfinite(result):
                return float(result)
        except OverflowError:
            pass
        raise BackendError("NONFINITE_VALUE", "Finite number required", pointer)

    def identifier(self, value: Any, prefix: str, pointer: str, *, library: bool = False) -> str:
        if library:
            if not isinstance(value, str) or not value.strip():
                raise BackendError(
                    "PROPERTY_REFERENCE_MISSING", "Property reference required", pointer
                )
        elif type(value) is not int or not 1 <= value <= 9007199254740991:
            raise BackendError("SOURCE_ID_INVALID", "Positive safe integer ID required", pointer)
        result = f"{prefix}:{value}"
        self.mapping.append((pointer, result))
        return result

    def dofs(self, value: Any, pointer: str) -> list[str]:
        values = self.rows(value, pointer)
        if len(set(values)) != len(values) or any(
            item not in {"UX", "UY", "UZ", "RX", "RY", "RZ"} for item in values
        ):
            raise BackendError("SOURCE_DOF_INVALID", "Unique valid DOFs required", pointer)
        return values


def _reject_constant(value: str) -> None:
    raise BackendError("NONFINITE_VALUE", "JSON NaN/Infinity is invalid")


def _unique_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise BackendError("DUPLICATE_JSON_KEY", "Duplicate JSON object key")
        result[key] = value
    return result


def parse_source_document(source: bytes, *, max_bytes: int = 10_485_760) -> dict[str, Any]:
    """Strict JSON envelope shared by draft saving and profile import boundaries."""
    if len(source) > max_bytes:
        raise BackendError("INPUT_TOO_LARGE", "Source exceeds byte limit")
    try:
        value = json.loads(
            source.decode("utf-8"), parse_constant=_reject_constant, object_pairs_hook=_unique_keys
        )
        if not isinstance(value, dict):
            raise BackendError("SOURCE_SCHEMA_INVALID", "Source must be a JSON object")
        return value
    except (ValueError, UnicodeError, RecursionError, OverflowError):
        raise BackendError("SOURCE_JSON_INVALID", "Malformed or excessive JSON input") from None


def import_document(source: bytes, profile: str, *, max_bytes: int = 10_485_760) -> ImporterResult:
    reader = Reader()
    model: CanonicalModel | None = None
    normalized: bytes | None = None
    try:
        if profile not in PROFILES:
            raise BackendError("UNIT_PROFILE_REQUIRED", "An explicit supported profile is required")
        raw = parse_source_document(source, max_bytes=max_bytes)
        if profile == "frontend-fea3d-legacy-v0":
            raw = _legacy(reader, raw)
        draft = _convert(
            reader,
            raw,
            profile == "frontend-fea2d-v1",
            assigned_library=profile == "frontend-fea3d-workspace-v1",
        )
        normalized = json.dumps(draft, allow_nan=False, ensure_ascii=False).encode("utf-8")
        candidate = CanonicalModel.model_validate(draft)
        reader.issues.extend(reference_issues(candidate))
        if not any(item.severity == "error" for item in reader.issues):
            model = candidate
    except BackendError as exc:
        reader.issue(exc.code, exc.pointer, exc.message)
    except ValidationError as exc:
        for error in exc.errors(include_input=False, include_url=False):
            pointer = "/" + "/".join(str(part) for part in error["loc"])
            reader.issue("CANONICAL_SCHEMA_INVALID", pointer, str(error["msg"]))
    except (ValueError, UnicodeError, RecursionError, OverflowError):
        reader.issue("SOURCE_JSON_INVALID", "", "Malformed or excessive JSON input")
    except (KeyError, TypeError, AttributeError):
        reader.issue("SOURCE_SCHEMA_INVALID", "", "Missing or malformed source fields")
    return ImporterResult(
        digest(source),
        profile + "/1",
        source,
        normalized,
        model,
        tuple(reader.issues),
        tuple(reader.mapping),
    )


def _legacy(r: Reader, raw: Any) -> dict[str, Any]:
    value = r.object(raw, "points lines faces", "")
    nodes = []
    for i, point in enumerate(r.rows(value["points"], "/points")):
        p = r.object(point, "id x y z restraints", f"/points/{i}")
        if p.get("restraints"):
            r.issue(
                "LEGACY_RESTRAINTS_UNDEFINED",
                f"/points/{i}/restraints",
                "Legacy support semantics are undefined; retained in original source",
            )
        nodes.append({**p, "restraints": []})
    return {
        "version": 2,
        "nodes": nodes,
        "frames": [
            {
                "id": i + 1,
                "nodes": ids,
                "sectionId": "",
                "rotation": 0,
                "releasesI": [],
                "releasesJ": [],
            }
            for i, ids in enumerate(r.rows(value["lines"], "/lines"))
        ],
        "shells": [
            {"id": i + 1, "nodes": ids, "sectionId": ""}
            for i, ids in enumerate(r.rows(value["faces"], "/faces"))
        ],
        "shellSections": [],
        "constraints": [],
        "groups": [],
        "patterns": [],
        "loads": [],
    }


def _gravity(r: Reader, value: Any, pointer: str, planar: bool) -> list[float]:
    values = r.rows(value, pointer)
    if len(values) != 3:
        raise BackendError(
            "SOURCE_SCHEMA_INVALID", "Three global gravity components required", pointer
        )
    result = [r.number(v, f"{pointer}/{i}") for i, v in enumerate(values)]
    if planar and result[2] != 0:
        raise BackendError("SOURCE_VALUE_INVALID", "Planar gravity must lie in XY", pointer + "/2")
    return result


def _convert(
    r: Reader, raw: Any, planar: bool, *, assigned_library: bool = False
) -> dict[str, Any]:
    if not planar and isinstance(raw, dict) and "model" in raw:
        r.object(raw, "model library format units" if assigned_library else "model library", "")
        if assigned_library:
            if raw.get("format", "Test-PDF 3D Preprocessor") != "Test-PDF 3D Preprocessor":
                r.issue("SOURCE_VERSION_UNSUPPORTED", "/format", "Unknown workspace format")
            units = r.object(
                raw.get("units", {"force": "kN", "length": "m"}), "force length", "/units"
            )
            if units != {"force": "kN", "length": "m"}:
                r.issue("UNIT_PROFILE_MISMATCH", "/units", "Workspace profile requires kN and m")
    root = r.object(
        raw,
        "version nodes frames areas definitions loads gravity meshSettings modalAnalysis library"
        if planar
        else ("format units " if assigned_library else "")
        + "model library version nodes frames shells shellSections constraints groups "
        "patterns loads combinations massSources functions loadCases gravity building "
        "meshSettings modalAnalysis spectrumDefinitions historyDefinitions unilateralAnalysis materialStaticPath directHistory pDeltaAnalysis",
        "",
    )
    value = root if planar else root.get("model", root)
    prefix = "" if planar or "model" not in root else "/model"
    value = r.object(
        value,
        "version nodes frames areas definitions loads gravity meshSettings modalAnalysis library"
        if planar
        else "version nodes frames shells shellSections constraints groups patterns loads "
        "combinations massSources functions loadCases gravity building meshSettings modalAnalysis "
        "spectrumDefinitions historyDefinitions unilateralAnalysis materialStaticPath directHistory pDeltaAnalysis",
        prefix,
    )
    if type(value.get("version")) is not int or value["version"] != (1 if planar else 2):
        raise BackendError(
            "SOURCE_VERSION_UNSUPPORTED", "Profile does not match version", prefix + "/version"
        )
    result: dict[str, Any] = {
        "schema_version": "fea-model/1.0",
        "dimension": 2 if planar else 3,
        "coordinate_system": {
            "plane": "XY" if planar else "XYZ",
            "up_axis": "Y" if planar else "Z",
            "handedness": "right",
        },
        "gravity": _gravity(r, value["gravity"], prefix + "/gravity", planar)
        if "gravity" in value
        else None,
        "nodes": [],
        "materials": [],
        "sections": [],
        "elements": [],
        "supports": [],
        "constraints": [],
        "load_patterns": [],
        "loads": [],
        "load_cases": [],
        "load_combinations": [],
        "mass_sources": [],
        "functions": [],
        "groups": [],
        "metadata": {
            "importer_version": "frontend-importer/1",
            "section_calculator": CALCULATOR_VERSION,
        },
    }
    if "meshSettings" in value:
        from fea_backend.domain.mesh import MeshSettings

        result["metadata"]["mesh_settings"] = _spatial_contract(
            MeshSettings, value["meshSettings"], prefix + "/meshSettings"
        )
    if "modalAnalysis" in value:
        from fea_backend.domain.modal import ModalInput

        result["metadata"]["modal_analysis"] = _spatial_contract(
            ModalInput, value["modalAnalysis"], prefix + "/modalAnalysis"
        )
    if "pDeltaAnalysis" in value:
        from fea_backend.domain.advanced3d import PDeltaSettings

        pointer = prefix + "/pDeltaAnalysis"
        raw_settings = value["pDeltaAnalysis"]
        if len(json.dumps(raw_settings, ensure_ascii=False, separators=(",", ":")).encode()) > 65536:
            raise BackendError("PDELTA_DEFINITION_BUDGET", "P-Delta definition limit", pointer)
        settings = _spatial_contract(PDeltaSettings, raw_settings, pointer)
        if settings["load_steps"] * settings["max_iterations"] * len(settings["case_ids"]) > 100000:
            raise BackendError("PDELTA_ITERATION_BUDGET", "P-Delta iteration record limit", pointer)
        result["metadata"]["p_delta_analysis"] = settings
    if "directHistory" in value:
        from fea_backend.domain.direct_history import DirectHistoryDefinition

        pointer = prefix + "/directHistory"
        raw_direct = value["directHistory"]
        if len(json.dumps(raw_direct, ensure_ascii=False, separators=(",", ":")).encode()) > 1048576:
            raise BackendError("DIRECT_HISTORY_DEFINITION_BUDGET", "Direct definition limit", pointer)
        result["metadata"]["direct_history"] = _spatial_contract(DirectHistoryDefinition, raw_direct, pointer)
    if "materialStaticPath" in value:
        from fea_backend.domain.material_static import HingePathDefinition, LayeredPathDefinition

        pointer = prefix + "/materialStaticPath"
        raw_path = value["materialStaticPath"]
        if len(json.dumps(raw_path, ensure_ascii=False, separators=(",", ":")).encode()) > 1048576:
            raise BackendError("MATERIAL_STATIC_DEFINITION_BUDGET", "Material path definition limit", pointer)
        schema = LayeredPathDefinition if isinstance(raw_path, dict) and raw_path.get("material_policy") == "fixed_geometry_j2_mitc4_layers" else HingePathDefinition
        result["metadata"]["material_static_path"] = _spatial_contract(schema, raw_path, pointer)
    if "unilateralAnalysis" in value:
        from fea_backend.domain.unilateral import CanonicalAxialSettings

        pointer = prefix + "/unilateralAnalysis"
        raw_axial = value["unilateralAnalysis"]
        if len(json.dumps(raw_axial, ensure_ascii=False, separators=(",", ":")).encode()) > 1048576:
            raise BackendError("UNILATERAL_DEFINITION_BUDGET", "Axial definition limit", pointer)
        result["metadata"]["unilateral_analysis"] = _spatial_contract(CanonicalAxialSettings, raw_axial, pointer)
    if "historyDefinitions" in value:
        from fea_backend.domain.inelastic3d import ModalHistorySettings

        pointer = prefix + "/historyDefinitions"
        rows = r.rows(value["historyDefinitions"], pointer)
        if len(rows) > 16 or len(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()) > 1048576:
            raise BackendError("HISTORY_DEFINITION_BUDGET", "History definition limit", pointer)
        histories = [_spatial_contract(ModalHistorySettings, row, f"{pointer}/{index}")
                     for index, row in enumerate(rows)]
        if len({row["id"] for row in histories}) != len(histories):
            raise BackendError("HISTORY_DEFINITION_DUPLICATE", "Duplicate history ID", pointer)
        if len(json.dumps(histories, ensure_ascii=False, separators=(",", ":")).encode()) > 1048576:
            raise BackendError("HISTORY_DEFINITION_BUDGET", "Normalized history definition limit", pointer)
        result["metadata"]["history_definitions"] = histories
    if "spectrumDefinitions" in value:
        from fea_backend.domain.advanced3d import SpectrumSettings

        pointer = prefix + "/spectrumDefinitions"
        rows = r.rows(value["spectrumDefinitions"], pointer)
        if (
            len(rows) > 32
            or len(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode()) > 1_048_576
        ):
            raise BackendError("SPECTRUM_DEFINITION_BUDGET", "Spectrum definition limit", pointer)
        spectra = []
        identifiers = set()
        for index, row in enumerate(rows):
            location = f"{pointer}/{index}"
            if not isinstance(row, dict) or not {
                "minimum_mass_ratio",
                "insufficient_mass",
            }.issubset(row):
                raise BackendError(
                    "SPECTRUM_DEFINITION_POLICY_REQUIRED", "Explicit coverage required", location
                )
            definition = _spatial_contract(SpectrumSettings, row, location)
            if definition["id"] in identifiers:
                raise BackendError(
                    "SPECTRUM_DEFINITION_DUPLICATE", "Duplicate spectrum ID", location + "/id"
                )
            identifiers.add(definition["id"])
            spectra.append(definition)
        if len(json.dumps(spectra, ensure_ascii=False, separators=(",", ":")).encode()) > 1_048_576:
            raise BackendError("SPECTRUM_DEFINITION_BUDGET", "Spectrum definition limit", pointer)
        result["metadata"]["spectrum_definitions"] = spectra
    for i, item in enumerate(r.rows(value["nodes"], prefix + "/nodes")):
        p = f"{prefix}/nodes/{i}"
        node = r.object(item, "id x y restraints" if planar else "id x y z restraints", p)
        node_id = r.identifier(node["id"], "node", p + "/id")
        coordinates = [r.number(node[axis], p + "/" + axis) for axis in ("x", "y")]
        coordinates.append(0.0 if planar else r.number(node["z"], p + "/z"))
        result["nodes"].append({"id": node_id, "coordinates": coordinates})
        if planar:
            restraints = r.object(node["restraints"], "ux uy rz", p + "/restraints")
            if any(type(restraints.get(key)) is not bool for key in ("ux", "uy", "rz")):
                raise BackendError("SOURCE_DOF_INVALID", "Boolean restraints required", p)
            fixed = [key.upper() for key in ("ux", "uy", "rz") if restraints[key]]
        else:
            fixed = r.dofs(node["restraints"], p + "/restraints")
        if fixed:
            result["supports"].append({"node_id": node_id, "fixed_dofs": fixed})
    if planar:
        _planar_elements(r, value, result)
    else:
        assigned = None
        if assigned_library:
            assigned = frozenset(
                str(row.get("sectionId"))
                for row in r.rows(value["frames"], prefix + "/frames")
                if isinstance(row, dict)
            )
            result["metadata"]["library_scope"] = "assigned-frame-sections/1"
        _library(r, root.get("library"), result, assigned=assigned)
        _spatial_elements(r, value, result, prefix)
    definitions = value.get("definitions", {}) if planar else value
    if planar:
        definitions = r.object(
            definitions,
            "patterns areaSections combinations massSources functions loadCases",
            "/definitions",
        )
        _area_definitions(r, definitions.get("areaSections", []), result)
    _definitions(r, definitions, result, "/definitions" if planar else prefix)
    _loads(r, value.get("loads", []), result, planar, prefix)
    modal = result["metadata"].get("modal_analysis")
    if modal:
        for collection, reference, targets in (
            ("nodal", "node_id", result["nodes"]),
            ("load_patterns", "pattern_id", result["load_patterns"]),
        ):
            existing = {row["id"] for row in targets}
            for index, row in enumerate(modal["mass"][collection]):
                if row[reference] not in existing:
                    r.issue(
                        "MODAL_MASS_REFERENCE_INVALID",
                        f"{prefix}/modalAnalysis/mass/{collection}/{index}/{reference}",
                        "Modal mass requires an existing source reference",
                    )
    pdelta = result["metadata"].get("p_delta_analysis")
    if pdelta is not None:
        static_cases = {c["id"] for c in result["load_cases"] if c["kind"] == "linear_static"}
        static_cases.update(c["id"] for c in result["load_combinations"] if c["kind"] == "linear_add")
        for index, case_id in enumerate(pdelta["case_ids"]):
            if case_id not in static_cases:
                r.issue("PDELTA_CASE_REFERENCE_INVALID", f"{prefix}/pDeltaAnalysis/case_ids/{index}",
                    "P-Delta requires an existing static case or linear-add combination")
    direct = result["metadata"].get("direct_history")
    if direct is not None:
        frames = {e["id"] for e in result["elements"] if e["kind"] == "frame3d"}
        nodes = {n["id"] for n in result["nodes"]}
        patterns = {p["id"] for p in result["load_patterns"]}
        for index, hinge in enumerate(direct["settings"]["constitutive"]["hinges"]):
            if hinge["element_id"] not in frames:
                r.issue("DIRECT_HISTORY_MEMBER_REFERENCE_INVALID", f"{prefix}/directHistory/settings/constitutive/hinges/{index}/element_id", "Direct hinge requires an existing source frame")
        for collection, name, existing in (("nodal", "node_id", nodes), ("load_patterns", "pattern_id", patterns)):
            for index, row in enumerate(direct["settings"]["mass"][collection]):
                if row[name] not in existing:
                    r.issue("DIRECT_HISTORY_MASS_REFERENCE_INVALID", f"{prefix}/directHistory/settings/mass/{collection}/{index}/{name}", "Direct mass requires an existing source reference")
    material_path = result["metadata"].get("material_static_path")
    if material_path is not None:
        settings = material_path["settings"]
        frames = {e["id"] for e in result["elements"] if e["kind"] == "frame3d"}
        nodes = {n["id"] for n in result["nodes"]}
        cases = {c["id"] for c in result["load_cases"] if c["kind"] == "linear_static"}
        cases.update(c["id"] for c in result["load_combinations"] if c["kind"] == "linear_add")
        for index, hinge in enumerate(settings["constitutive"]["hinges"]):
            if hinge["element_id"] not in frames:
                r.issue("MATERIAL_STATIC_MEMBER_REFERENCE_INVALID", f"{prefix}/materialStaticPath/settings/constitutive/hinges/{index}/element_id", "Hinge requires an existing source frame")
        shells = {e["id"]: e for e in result["elements"] if e["kind"] == "surface"}
        sections = {section["id"]: section for section in result["sections"]}
        for index, assignment in enumerate(settings["constitutive"]["shells"]):
            element = shells.get(assignment["element_id"])
            pointer = f"{prefix}/materialStaticPath/settings/constitutive/shells/{index}"
            if (element is None or element["formulation"] != "Shell-Thick" or len(element["node_ids"]) != 4
                    or element.get("stiffness_modifiers") is not None or element.get("openings")):
                r.issue("LAYERED_SHELL_UNSUPPORTED", pointer, "Layer assignment requires an original unmodified Q4 Shell-Thick")
            elif not math.isclose(sum(layer["thickness"] for layer in assignment["layers"]), sections[element["section_id"]]["thickness"], rel_tol=1e-10, abs_tol=0):
                r.issue("LAYER_THICKNESS_MISMATCH", pointer, "Layer thickness sum differs from physical shell section")
        for name in ("case_id", "preload_case_id"):
            if settings[name] is not None and settings[name] not in cases:
                r.issue("MATERIAL_STATIC_CASE_REFERENCE_INVALID", f"{prefix}/materialStaticPath/settings/{name}", "Material path requires an existing static case/combination")
        if settings["control_node"] is not None and settings["control_node"] not in nodes:
            r.issue("MATERIAL_STATIC_CONTROL_REFERENCE_INVALID", f"{prefix}/materialStaticPath/settings/control_node", "Control requires an existing source node")
    axial = result["metadata"].get("unilateral_analysis")
    if axial is not None:
        frames = {e["id"] for e in result["elements"] if e["kind"] == "frame3d"}
        static_cases = {c["id"] for c in result["load_cases"] if c["kind"] == "linear_static"}
        static_cases.update(c["id"] for c in result["load_combinations"] if c["kind"] == "linear_add")
        for index, assignment in enumerate(axial["assignments"]):
            if assignment["element_id"] not in frames:
                r.issue("UNILATERAL_MEMBER_REFERENCE_INVALID", f"{prefix}/unilateralAnalysis/assignments/{index}/element_id", "Axial assignment requires an existing source frame")
        for index, case_id in enumerate(axial["case_ids"]):
            if case_id not in static_cases:
                r.issue("UNILATERAL_CASE_REFERENCE_INVALID", f"{prefix}/unilateralAnalysis/case_ids/{index}", "Axial analysis requires an existing static case/combination")
    for h_index, history in enumerate(result["metadata"].get("history_definitions", [])):
        for collection, reference, targets in (
            ("nodal", "node_id", result["nodes"]),
            ("load_patterns", "pattern_id", result["load_patterns"]),
        ):
            existing = {row["id"] for row in targets}
            for index, row in enumerate(history["mass"][collection]):
                if row[reference] not in existing:
                    r.issue("HISTORY_MASS_REFERENCE_INVALID",
                        f"{prefix}/historyDefinitions/{h_index}/mass/{collection}/{index}/{reference}",
                        "History mass requires an existing source reference")
    return result


def _planar_elements(r: Reader, value: dict[str, Any], result: dict[str, Any]) -> None:
    for collection, kind in [("frames", "frame"), ("areas", "area")]:
        for i, item in enumerate(r.rows(value[collection], "/" + collection)):
            p = f"/{collection}/{i}"
            allowed = (
                "id nodes E A I massDensity releasesI releasesJ"
                if kind == "frame"
                else "id nodes E nu thickness behavior massDensity openings"
            )
            # The planar editor embeds assigned numerical properties on each element.
            # These references and the project library are provenance for the editor.
            row = r.object(item, allowed + " materialSource sectionSource", p)
            entity_id = r.identifier(row["id"], kind, p + "/id")
            mat_id, sec_id = f"material:{kind}:{row['id']}", f"section:{kind}:{row['id']}"
            material: dict[str, Any] = {"id": mat_id, "E": r.number(row["E"], p + "/E", 1000)}
            if "massDensity" in row:
                density = r.number(row["massDensity"], p + "/massDensity")
                if density <= 0:
                    raise BackendError(
                        "SOURCE_VALUE_INVALID", "Positive mass density required", p + "/massDensity"
                    )
                material["mass_density"] = density  # explicit kg/mÂ³; never infer from E/section
            if kind == "area":
                material["nu"] = r.number(row["nu"], p + "/nu")
            result["materials"].append(material)
            section: dict[str, Any] = {"id": sec_id, "material_id": mat_id}
            if kind == "frame":
                section.update(
                    kind="frame2d", A=r.number(row["A"], p + "/A"), Iz=r.number(row["I"], p + "/I")
                )
            else:
                section.update(
                    kind="surface",
                    thickness=r.number(row["thickness"], p + "/thickness"),
                    behavior=row["behavior"],
                )
            result["sections"].append(section)
            ids = [
                r.identifier(n, "node", f"{p}/nodes/{j}")
                for j, n in enumerate(r.rows(row["nodes"], p + "/nodes"))
            ]
            result["elements"].append(
                {
                    "id": entity_id,
                    "kind": section["kind"],
                    "formulation": "euler_bernoulli" if kind == "frame" else row["behavior"],
                    "node_ids": ids,
                    "section_id": sec_id,
                }
            )
            if kind == "area" and "openings" in row:
                result["elements"][-1]["openings"] = [
                    _spatial_contract(RectangularOpening, h, f"{p}/openings/{j}")
                    for j, h in enumerate(r.rows(row["openings"], p + "/openings"))
                ]
            if kind == "frame":
                for source_key, target_key in (
                    ("releasesI", "releases_i"),
                    ("releasesJ", "releases_j"),
                ):
                    if source_key in row:
                        releases = r.dofs(row[source_key], p + "/" + source_key)
                        if any(dof != "RZ" for dof in releases):
                            raise BackendError(
                                "SOURCE_DOF_INVALID",
                                "Planar frame releases support local RZ only",
                                p + "/" + source_key,
                            )
                        result["elements"][-1][target_key] = releases


def _area_definitions(r: Reader, rows: Any, result: dict[str, Any]) -> None:
    for i, item in enumerate(r.rows(rows, "/definitions/areaSections")):
        p = f"/definitions/areaSections/{i}"
        row = r.object(item, "id name E nu thickness behavior massDensity catalog", p)
        sec = r.identifier(row["id"], "section:definition", p + "/id")
        mat = f"material:definition:{row['id']}"
        material = {
            "id": mat,
            "E": r.number(row["E"], p + "/E", 1000),
            "nu": r.number(row["nu"], p + "/nu"),
        }
        if "massDensity" in row:
            material["mass_density"] = r.number(row["massDensity"], p + "/massDensity")
        result["materials"].append(material)
        result["sections"].append(
            {
                "id": sec,
                "kind": "surface",
                "material_id": mat,
                "thickness": r.number(row["thickness"], p + "/thickness"),
                "behavior": row["behavior"],
            }
        )


def _library(
    r: Reader, library: Any, result: dict[str, Any], *, assigned: frozenset[str] | None = None
) -> None:
    if library is None:
        r.issue("PROPERTY_LIBRARY_MISSING", "/library", "3D model requires its property library")
        return
    lib = r.object(library, "materials sections", "/library")
    for i, item in enumerate(r.rows(lib["materials"], "/library/materials")):
        p = f"/library/materials/{i}"
        row = r.object(
            item, "id name type youngsModulus poissonRatio density source createdAt shearModulus catalog", p
        )
        result["materials"].append(
            {
                "id": r.identifier(row["id"], "material", p + "/id", library=True),
                "E": r.number(row["youngsModulus"], p + "/youngsModulus", 1e6),
                "nu": r.number(row["poissonRatio"], p + "/poissonRatio"),
                "mass_density": r.number(row["density"], p + "/density")
                if "density" in row
                else None,
            }
        )
        if "shearModulus" in row:
            result["materials"][-1]["G"] = r.number(row["shearModulus"], p + "/shearModulus", 1e6)
    for i, item in enumerate(r.rows(lib["sections"], "/library/sections")):
        p = f"/library/sections/{i}"
        row = r.object(
            item,
            "id name type materialId area Ix Iy width height dimensions "
            "source createdAt torsion shear catalog",
            p,
        )
        if assigned is not None and str(row["id"]) not in assigned:
            r.issue(
                "UNUSED_LIBRARY_SECTION_RETAINED",
                p,
                "Unassigned catalog section remains in the original source and full library "
                "snapshot; it is not an analysis section",
                warning=True,
            )
            continue
        section: dict[str, Any] = {
            "id": r.identifier(row["id"], "section", p + "/id", library=True),
            "kind": "frame3d",
            "material_id": r.identifier(
                row["materialId"], "material", p + "/materialId", library=True
            ),
            "A": r.number(row["area"], p + "/area", 1e-6),
            "Iy": r.number(row["Ix"], p + "/Ix", 1e-12),
            "Iz": r.number(row["Iy"], p + "/Iy", 1e-12),
        }
        if row["type"] == "L-Section":
            raise BackendError(
                "SECTION_PRINCIPAL_AXES_REQUIRED",
                "L-section library inertias are geometric-axis values; use verified principal "
                "inertias in a Custom section for uncoupled 3D analysis",
                p + "/type",
            )
        dimensions = r.object(
            row["dimensions"],
            "diameter outerDiameter thickness width height "
            "outsideWidth depth flangeWidth webThickness flangeThickness "
            "legA legB area Ix Iy",
            p + "/dimensions",
        )
        if row["type"] in {"Circular", "Circular Tube"}:
            diameter_key = "diameter" if row["type"] == "Circular" else "outerDiameter"
            diameter = r.number(dimensions[diameter_key], p + "/dimensions/" + diameter_key, 1e-3)
            thickness = (
                None
                if row["type"] == "Circular"
                else r.number(dimensions["thickness"], p + "/dimensions/thickness", 1e-3)
            )
            properties = circular_properties(diameter, thickness)
            if not all(
                math.isclose(section[key], getattr(properties, key), rel_tol=1e-9)
                for key in ("A", "Iy", "Iz")
            ):
                r.issue(
                    "SECTION_PROPERTIES_INCONSISTENT",
                    p,
                    "Stored circular properties disagree with geometry",
                )
            section["J"] = properties.J
            if "torsion" in row:
                supplied = _explicit_torsion(r, row["torsion"], p + "/torsion")
                if not math.isclose(supplied, properties.J, rel_tol=1e-9):
                    r.issue(
                        "SECTION_PROPERTIES_INCONSISTENT",
                        p + "/torsion/J",
                        "Supplied J disagrees with circular geometry",
                    )
        elif "torsion" in row:
            section["J"] = _explicit_torsion(r, row["torsion"], p + "/torsion")
        else:
            r.issue(
                "SECTION_PROPERTY_MISSING",
                p + "/J",
                "No verified torsion constant J; original geometry retained",
            )
        if "torsion" in row:
            section["torsion_source"] = _section_source(r, row["torsion"], p + "/torsion", "mm4")
        if "shear" in row:
            shear = r.object(row["shear"], "Ay Az unit basis source method version", p + "/shear")
            section["shear_area_source"] = _section_source(r, shear, p + "/shear", "mm2")
            if shear.get("basis") != "effective_includes_shear_correction":
                raise BackendError(
                    "SECTION_SHEAR_BASIS_REQUIRED",
                    "Effective shear-area basis required",
                    p + "/shear/basis",
                )
            for name in ("Ay", "Az"):
                section[name] = _positive_section_number(
                    r, shear.get(name), p + "/shear/" + name, 1e-6
                )
            section["shear_area_basis"] = shear["basis"]
        result["sections"].append(section)


def _explicit_torsion(r: Reader, value: Any, pointer: str) -> float:
    torsion = r.object(value, "J unit source method version", pointer)
    if (
        torsion.get("unit") != "mm4"
        or not isinstance(torsion.get("source"), str)
        or not torsion["source"].strip()
    ):
        raise BackendError(
            "SECTION_PROPERTY_PROVENANCE_REQUIRED",
            "Explicit J requires mm4 and a nonempty source",
            pointer,
        )
    return _positive_section_number(r, torsion.get("J"), pointer + "/J", 1e-12)


def _positive_section_number(r: Reader, value: Any, pointer: str, factor: float) -> float:
    result = r.number(value, pointer, factor)
    if result <= 0:
        raise BackendError(
            "SECTION_PROPERTY_INVALID", "Positive section property required", pointer
        )
    return result


def _section_source(r: Reader, value: Any, pointer: str, unit: str) -> dict[str, Any]:
    if (
        value.get("unit") != unit
        or not isinstance(value.get("source"), str)
        or not value["source"].strip()
    ):
        raise BackendError(
            "SECTION_PROPERTY_PROVENANCE_REQUIRED", "Input unit and source required", pointer
        )
    if value.get("method", "explicit") != "explicit":
        raise BackendError(
            "SECTION_PROPERTY_METHOD_UNSUPPORTED", "Explicit input required", pointer + "/method"
        )
    version = value.get("version", "section-input/1")
    if not isinstance(version, str) or not version.strip() or len(version) > 128:
        raise BackendError(
            "SECTION_PROPERTY_PROVENANCE_REQUIRED", "Input version required", pointer + "/version"
        )
    return dict(method="explicit", version=version, unit=unit, source=value["source"])


def _spatial_elements(
    r: Reader, value: dict[str, Any], result: dict[str, Any], prefix: str
) -> None:
    for i, item in enumerate(r.rows(value["frames"], prefix + "/frames")):
        p = f"{prefix}/frames/{i}"
        row = r.object(
            item,
            "id nodes sectionId rotation releasesI releasesJ formulation "
            "endGeometry stiffnessModifiers",
            p,
        )
        section_ref = row["sectionId"]
        if section_ref == "":
            r.issue("SECTION_REFERENCE_MISSING", p + "/sectionId", "Missing frame section")
            section_id = ""
        else:
            section_id = r.identifier(section_ref, "section", p + "/sectionId", library=True)
        result["elements"].append(
            {
                "id": r.identifier(row["id"], "frame", p + "/id"),
                "kind": "frame3d",
                "node_ids": [
                    r.identifier(n, "node", f"{p}/nodes/{j}")
                    for j, n in enumerate(r.rows(row["nodes"], p + "/nodes"))
                ],
                "section_id": section_id,
                "rotation": r.number(row["rotation"], p + "/rotation", math.pi / 180),
                "releases_i": r.dofs(row["releasesI"], p + "/releasesI"),
                "releases_j": r.dofs(row["releasesJ"], p + "/releasesJ"),
            }
        )
        if "formulation" in row:
            if not isinstance(row["formulation"], str) or row["formulation"] not in {
                "euler_bernoulli",
                "timoshenko",
            }:
                raise BackendError(
                    "FRAME_FORMULATION_INVALID", "Choose EB or Timoshenko", p + "/formulation"
                )
            result["elements"][-1]["formulation"] = row["formulation"]
        for source_key, target_key, schema in (
            ("endGeometry", "end_geometry", FrameEndGeometry),
            ("stiffnessModifiers", "stiffness_modifiers", FrameStiffnessModifiers),
        ):
            if source_key in row:
                result["elements"][-1][target_key] = _spatial_contract(
                    schema, row[source_key], p + "/" + source_key
                )
    for i, item in enumerate(r.rows(value["shellSections"], prefix + "/shellSections")):
        p = f"{prefix}/shellSections/{i}"
        row = r.object(item, "id name materialId thickness behavior catalog", p)
        result["sections"].append(
            {
                "id": r.identifier(row["id"], "section:shell", p + "/id"),
                "kind": "surface",
                "material_id": r.identifier(
                    row["materialId"], "material", p + "/materialId", library=True
                ),
                "thickness": r.number(row["thickness"], p + "/thickness"),
                "behavior": row["behavior"],
            }
        )
    by_id = {s["id"]: s for s in result["sections"]}
    for i, item in enumerate(r.rows(value["shells"], prefix + "/shells")):
        p = f"{prefix}/shells/{i}"
        row = r.object(item, "id nodes sectionId stiffnessModifiers openings", p)
        # UI stores ShellSection.id as number, Shell3D.sectionId as its decimal string.
        section_id = "section:shell:" + str(row["sectionId"])
        section = by_id.get(section_id)
        if section is None:
            r.issue("SECTION_REFERENCE_MISSING", p + "/sectionId", "Missing shell section")
        result["elements"].append(
            {
                "id": r.identifier(row["id"], "shell", p + "/id"),
                "kind": "surface",
                "formulation": section["behavior"] if section else None,
                "node_ids": [
                    r.identifier(n, "node", f"{p}/nodes/{j}")
                    for j, n in enumerate(r.rows(row["nodes"], p + "/nodes"))
                ],
                "section_id": section_id,
            }
        )
        if "openings" in row:
            result["elements"][-1]["openings"] = [
                _spatial_contract(RectangularOpening, h, f"{p}/openings/{j}")
                for j, h in enumerate(r.rows(row["openings"], p + "/openings"))
            ]
        if "stiffnessModifiers" in row:
            result["elements"][-1]["stiffness_modifiers"] = _spatial_contract(
                SurfaceStiffnessModifiers, row["stiffnessModifiers"], p + "/stiffnessModifiers"
            )
    for i, item in enumerate(r.rows(value["constraints"], prefix + "/constraints")):
        p = f"{prefix}/constraints/{i}"
        row = r.object(item, "id name type nodes dofs referenceNodeId", p)
        result["constraints"].append(
            {
                "id": r.identifier(row["id"], "constraint", p + "/id"),
                "kind": row["type"],
                "dofs": r.dofs(row["dofs"], p + "/dofs"),
                "node_ids": [
                    r.identifier(n, "node", f"{p}/nodes/{j}")
                    for j, n in enumerate(r.rows(row["nodes"], p + "/nodes"))
                ],
            }
        )
        if "referenceNodeId" in row:
            if row["type"] not in ("Body", "Diaphragm"):
                raise BackendError("SOURCE_SPATIAL_INVALID", "Equal uses coincident named DOFs", p)
            reference = r.identifier(row["referenceNodeId"], "node", p + "/referenceNodeId")
            if reference not in {node["id"] for node in result["nodes"]} or (
                reference not in result["constraints"][-1]["node_ids"]
            ):
                raise BackendError(
                    "SOURCE_SPATIAL_REFERENCE_INVALID",
                    "Reference must be an existing node inside the declared constraint group",
                    p + "/referenceNodeId",
                )
            result["constraints"][-1]["body" if row["type"] == "Body" else "diaphragm"] = {
                "reference_node_id": reference
            }
    if "building" in value:
        result["building"] = _spatial_contract(
            BuildingDefinition, value["building"], prefix + "/building"
        )
    for i, item in enumerate(r.rows(value["groups"], prefix + "/groups")):
        p = f"{prefix}/groups/{i}"
        row = r.object(item, "id name objects", p)
        result["groups"].append(
            {
                "id": r.identifier(row["id"], "group", p + "/id"),
                "name": row["name"],
                "entity_ids": row["objects"],
            }
        )


def _spatial_contract(schema: type[Contract], value: Any, pointer: str) -> dict[str, Any]:
    """These subtrees already use canonical SI; never scale, infer or silently drop fields."""
    try:
        return dict(schema.model_validate(value).model_dump(mode="json"))
    except ValidationError as exc:
        error = exc.errors(include_input=False, include_url=False)[0]
        path = pointer + "".join("/" + str(part) for part in error["loc"])
        raise BackendError("SOURCE_SPATIAL_INVALID", str(error["msg"]), path) from None


def _factors(r: Reader, rows: Any, pointer: str, *, cases: bool = False) -> list[dict[str, Any]]:
    output = []
    key, prefix = ("caseId", "case") if cases else ("patternId", "pattern")
    for i, item in enumerate(r.rows(rows, pointer)):
        p = f"{pointer}/{i}"
        row = r.object(item, key + " factor", p)
        output.append(
            {
                ("case_id" if cases else "pattern_id"): r.identifier(
                    row[key], prefix, p + "/" + key
                ),
                "factor": r.number(row["factor"], p + "/factor"),
            }
        )
    return output


def _definitions(r: Reader, value: dict[str, Any], result: dict[str, Any], prefix: str) -> None:
    for i, item in enumerate(r.rows(value.get("patterns", []), prefix + "/patterns")):
        p = f"{prefix}/patterns/{i}"
        row = r.object(item, "id name type selfWeight", p)
        result["load_patterns"].append(
            {
                "id": r.identifier(row["id"], "pattern", p + "/id"),
                "name": row["name"],
                "self_weight_multiplier": r.number(row["selfWeight"], p + "/selfWeight"),
            }
        )
    for i, item in enumerate(r.rows(value.get("massSources", []), prefix + "/massSources")):
        p = f"{prefix}/massSources/{i}"
        row = r.object(item, "id name elementSelfMass fromLoads gravity patterns", p)
        if any(type(row[key]) is not bool for key in ("elementSelfMass", "fromLoads")):
            raise BackendError("SOURCE_SCHEMA_INVALID", "Mass flags require booleans", p)
        result["mass_sources"].append(
            {
                "id": r.identifier(row["id"], "mass", p + "/id"),
                "element_self_mass": row["elementSelfMass"],
                "from_loads": row["fromLoads"],
                "gravity": r.number(row["gravity"], p + "/gravity"),
                "patterns": _factors(r, row["patterns"], p + "/patterns"),
            }
        )
    for i, item in enumerate(r.rows(value.get("functions", []), prefix + "/functions")):
        p = f"{prefix}/functions/{i}"
        row = r.object(item, "id name type damping points", p)
        kinds = {"Response Spectrum": "response_spectrum", "Time History": "time_history"}
        if row["type"] not in kinds:
            raise BackendError("SOURCE_SCHEMA_INVALID", "Unknown function type", p + "/type")
        result["functions"].append(
            {
                "id": r.identifier(row["id"], "function", p + "/id"),
                "kind": kinds[row["type"]],
                "damping": r.number(row["damping"], p + "/damping"),
                "points": row["points"],
            }
        )
    nonlinear_cases = {}
    for i, item in enumerate(r.rows(value.get("loadCases", []), prefix + "/loadCases")):
        p = f"{prefix}/loadCases/{i}"
        kinds = {
            "Linear Static": "linear_static",
            "Nonlinear Static": "linear_static",
            "Modal": "modal",
            "Response Spectrum": "response_spectrum",
            "Linear Modal Time History": "modal_time_history",
        }
        allowed = {
            "Linear Static": "patterns",
            "Nonlinear Static": "patterns geometricNonlinearity pDelta",
            "Modal": "massSourceId modes method",
            "Response Spectrum": "modalCaseId damping modalCombination directionCombination "
            "excitations",
            "Linear Modal Time History": "modalCaseId damping timeStep steps excitations",
        }
        if (
            not isinstance(item, dict) or item.get("type") not in kinds
            or result["dimension"] == 2 and item.get("type") == "Nonlinear Static"
        ):
            raise BackendError("SOURCE_SCHEMA_INVALID", "Unknown case type", p + "/type")
        row = r.object(item, "id name type " + allowed[item["type"]], p)
        case: dict[str, Any] = {
            "id": r.identifier(row["id"], "case", p + "/id"),
            "kind": kinds[row["type"]],
        }
        if case["kind"] == "linear_static":
            case["patterns"] = _factors(r, row["patterns"], p + "/patterns")
            if row["type"] == "Nonlinear Static":
                from fea_backend.domain.advanced3d import PDeltaSettings

                geometry = row.get("geometricNonlinearity")
                if geometry not in ("none", "p_delta") or ("pDelta" in row) != (geometry == "p_delta"):
                    raise BackendError(
                        "SOURCE_SCHEMA_INVALID", "Invalid static nonlinear geometry controls",
                        p + "/geometricNonlinearity",
                    )
                settings = {"geometric_nonlinearity": geometry}
                if geometry == "p_delta":
                    parameters = r.object(
                        row["pDelta"],
                        "load_steps max_iterations displacement_tolerance residual_tolerance max_reduced_dofs",
                        p + "/pDelta",
                    )
                    settings["p_delta"] = _spatial_contract(
                        PDeltaSettings, {"case_ids": [case["id"]], **parameters}, p + "/pDelta",
                    )
                nonlinear_cases[case["id"]] = settings
        elif case["kind"] == "modal":
            case.update(
                mass_source_id=r.identifier(row["massSourceId"], "mass", p + "/massSourceId"),
                modes=row["modes"],
                method=row["method"],
            )
        else:
            case.update(
                modal_case_id=r.identifier(row["modalCaseId"], "case", p + "/modalCaseId"),
                damping=r.number(row["damping"], p + "/damping"),
                excitations=[],
            )
            for j, item_ex in enumerate(r.rows(row["excitations"], p + "/excitations")):
                ep = f"{p}/excitations/{j}"
                ex = r.object(item_ex, "direction functionId scale", ep)
                case["excitations"].append(
                    {
                        "direction": ex["direction"],
                        "function_id": r.identifier(
                            ex["functionId"], "function", ep + "/functionId"
                        ),
                        "scale": r.number(ex["scale"], ep + "/scale"),
                    }
                )
            if case["kind"] == "response_spectrum":
                case.update(
                    modal_combination=row["modalCombination"],
                    direction_combination=row["directionCombination"],
                )
            else:
                case.update(
                    time_step=r.number(row["timeStep"], p + "/timeStep"), steps=row["steps"]
                )
        result["load_cases"].append(case)
    if nonlinear_cases:
        result["metadata"]["nonlinear_static_cases"] = nonlinear_cases
    for i, item in enumerate(r.rows(value.get("combinations", []), prefix + "/combinations")):
        p = f"{prefix}/combinations/{i}"
        row = r.object(item, "id name method cases", p)
        if row["method"] not in {"Linear Add", "Envelope"}:
            raise BackendError("SOURCE_SCHEMA_INVALID", "Unknown combination method", p + "/method")
        factors = _factors(r, row["cases"], p + "/cases", cases=True)
        if any(factor["case_id"] in nonlinear_cases for factor in factors):
            raise BackendError(
                "SOURCE_SCHEMA_INVALID", "Static nonlinear cases are solved independently",
                p + "/cases",
            )
        result["load_combinations"].append(
            {
                "id": r.identifier(row["id"], "combination", p + "/id"),
                "kind": "linear_add" if row["method"] == "Linear Add" else "envelope",
                "cases": factors,
            }
        )


def _loads(r: Reader, rows: Any, result: dict[str, Any], planar: bool, prefix: str) -> None:
    for i, item in enumerate(r.rows(rows, prefix + "/loads")):
        p = f"{prefix}/loads/{i}"
        row = r.object(item, "id patternId target values kind coordinateSystem", p)
        values = [
            r.number(v, f"{p}/values/{j}", 1000)
            for j, v in enumerate(r.rows(row["values"], p + "/values"))
        ]
        if len(values) != (3 if planar else 6):
            raise BackendError("SOURCE_LOAD_INVALID", "Invalid component count", p + "/values")
        load: dict[str, Any] = {
            "id": r.identifier(row["id"], "load", p + "/id"),
            "pattern_id": r.identifier(row["patternId"], "pattern", p + "/patternId"),
            "target_id": row["target"],
            "coordinate_system": "global",
        }
        target_kind = str(row["target"]).split(":")[0]
        if target_kind not in ({"node", "frame", "area"} if planar else {"node", "frame", "shell"}):
            raise BackendError("SOURCE_LOAD_INVALID", "Unknown load target", p + "/target")
        surface = not planar and target_kind == "shell"
        if not surface and ("kind" in row or "coordinateSystem" in row):
            raise BackendError("SOURCE_LOAD_INVALID", "Surface options require a shell target", p)
        kind = row.get("kind", "surface_traction")
        coordinate = row.get("coordinateSystem", "global")
        if surface and kind not in ("surface_traction", "normal_pressure"):
            raise BackendError("SOURCE_LOAD_INVALID", "Unknown surface load kind", p + "/kind")
        if surface and coordinate not in ("global", "local"):
            raise BackendError(
                "SOURCE_LOAD_INVALID", "Unknown surface axes", p + "/coordinateSystem"
            )
        if surface and kind == "normal_pressure":
            if row.get("coordinateSystem", "local") != "local" or any(values[1:]):
                raise BackendError(
                    "SOURCE_LOAD_INVALID", "Pressure is one local minus-normal scalar", p
                )
            load.update(kind="normal_pressure", coordinate_system="local", pressure=values[0])
            result["loads"].append(load)
            continue
        if surface:
            load["coordinate_system"] = coordinate
        if target_kind == "node":
            load.update(
                kind="nodal",
                force=[values[0], values[1], 0] if planar else values[:3],
                moment=[0, 0, values[2]] if planar else values[3:],
            )
        else:
            if (planar and values[2] != 0) or (not planar and any(values[3:])):
                raise BackendError(
                    "UNSUPPORTED_FEATURE",
                    "Distributed moment components are not supported",
                    p + "/values",
                )
            load.update(
                kind="uniform_frame"
                if target_kind == "frame"
                else "body_force"
                if planar
                else "surface_traction",
                value=[values[0], values[1], 0] if planar else values[:3],
            )
        result["loads"].append(load)
