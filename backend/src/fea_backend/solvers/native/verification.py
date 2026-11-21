"""Small independently specified analytic acceptance suite, run only when allowlisted.

This verifies raw numerics. It cannot certify a ResultBundle or publication pipeline.
"""

import json
import math
from pathlib import Path
from typing import Any
from uuid import UUID

from fea_backend.domain.compilation import CompileRequest, CompileSettings, PrescribedDisplacement
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import VerificationReceipt
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.base import SolverAdapter
from fea_backend.solvers.native.adapter import NativeAdapter
from fea_backend.solvers.native.kernel import sample_element, solve
from fea_backend.solvers.registry import capabilities_hash

SUITE_VERSION = "native-analytic-acceptance/1"


def benchmark_model() -> dict[str, Any]:
    return dict(
        dimension=2,
        coordinate_system=dict(plane="XY", up_axis="Y"),
        nodes=[dict(id="node:i", coordinates=[0, 0, 0]), dict(id="node:j", coordinates=[3, 0, 0])],
        materials=[dict(id="mat:1", E=200e9, mass_density=7850)],
        sections=[dict(id="sec:1", kind="frame2d", material_id="mat:1", A=0.01, Iz=8.33e-6)],
        elements=[
            dict(id="member:1", kind="frame2d", node_ids=["node:i", "node:j"], section_id="sec:1")
        ],
        supports=[dict(node_id="node:i", fixed_dofs=["UX", "UY", "RZ"])],
        load_patterns=[dict(id="pattern:1", name="benchmark", self_weight_multiplier=0)],
        loads=[
            dict(
                id="load:1",
                kind="nodal",
                pattern_id="pattern:1",
                target_id="node:j",
                force=[0, -1000, 0],
                moment=[0, 0, 0],
            )
        ],
        load_cases=[
            dict(
                id="case:1", kind="linear_static", patterns=[dict(pattern_id="pattern:1", factor=1)]
            )
        ],
    )


def verification_report(adapter: NativeAdapter) -> dict[str, Any]:
    adapter.initialize()
    observations: list[dict[str, Any]] = []

    def check(name: str, actual: float, expected: float, absolute: float = 1e-13) -> None:
        if not math.isfinite(actual) or not math.isclose(
            actual, expected, rel_tol=2e-11, abs_tol=absolute
        ):
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Native analytic acceptance failed"
            )
        observations.append(
            dict(
                name=name,
                observed=actual,
                expected=expected,
                absolute_error=abs(actual - expected),
                relative_tolerance=2e-11,
                absolute_tolerance=absolute,
            )
        )

    def compiled(value: dict[str, Any], settings: CompileSettings | None = None) -> Any:
        canonical = CanonicalModel.model_validate(value)
        result = compile_model(
            canonical,
            CompileRequest(
                revision_id=UUID(int=9),
                revision_hash=content_hash(canonical),
                settings=settings or CompileSettings(),
            ),
        )
        if result.model is None:
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Native acceptance input rejected")
        return result.model

    value = benchmark_model()
    model = compiled(value)
    result = solve(model)
    check(
        "cantilever_tip_v",
        float(result.displacements[model.dofs.index(("node:j", "UY")), 0]),
        -1000 * 3**3 / (3 * 200e9 * 8.33e-6),
    )
    check(
        "cantilever_root_reaction",
        float(result.reactions[model.dofs.index(("node:i", "UY")), 0]),
        1000,
        1e-7,
    )
    check(
        "cantilever_root_moment",
        float(result.reactions[model.dofs.index(("node:i", "RZ")), 0]),
        3000,
        1e-7,
    )

    value = benchmark_model()
    value["sections"][0] = dict(id="sec:1", kind="truss2d", material_id="mat:1", A=0.01)
    value["elements"][0]["kind"] = "truss2d"
    value["supports"] = [
        dict(node_id="node:i", fixed_dofs=["UX", "UY"]),
        dict(node_id="node:j", fixed_dofs=["UY"]),
    ]
    value["loads"][0]["force"] = [1000, 0, 0]
    model = compiled(value)
    result = solve(model)
    check(
        "truss_axial_u",
        float(result.displacements[model.dofs.index(("node:j", "UX")), 0]),
        1000 * 3 / (200e9 * 0.01),
    )
    value["supports"][1]["fixed_dofs"] = ["UX", "UY"]
    value["loads"] = []
    model = compiled(
        value,
        CompileSettings(
            prescribed_displacements=(
                PrescribedDisplacement(node_id="node:j", dof="UX", value=0.001),
            )
        ),
    )
    result = solve(model)
    check(
        "settlement_reaction",
        float(result.reactions[model.dofs.index(("node:j", "UX")), 0]),
        200e9 * 0.01 / 3 * 0.001,
        1e-7,
    )

    for released in (False, True):
        value = benchmark_model()
        value["nodes"][1]["coordinates"] = [6, 0, 0]
        value["supports"] = [
            dict(node_id="node:i", fixed_dofs=["UX", "UY"]),
            dict(node_id="node:j", fixed_dofs=["UY"]),
        ]
        if released:
            value["elements"][0].update(releases_i=["RZ"], releases_j=["RZ"])
            for support in value["supports"]:
                support["fixed_dofs"].append("RZ")
        value["loads"] = [
            dict(
                id="udl:1",
                kind="uniform_frame",
                pattern_id="pattern:1",
                target_id="member:1",
                coordinate_system="local",
                value=[0, -5000, 0],
            )
        ]
        model = compiled(value)
        result = solve(model)
        sample = sample_element(result.elements["member:1"], 0, (0.5,))[0]
        prefix = "released" if released else "pin_roller"
        check(
            prefix + "_reaction",
            float(result.reactions[model.dofs.index(("node:i", "UY")), 0]),
            15000,
            1e-7,
        )
        check(prefix + "_mid_moment", sample.bending_moment, 5000 * 6**2 / 8, 1e-7)
        check(
            prefix + "_mid_v",
            sample.transverse_displacement,
            -5 * 5000 * 6**4 / (384 * 200e9 * 8.33e-6),
        )

    value = benchmark_model()
    value["nodes"].append(dict(id="node:k", coordinates=[6, 0, 0]))
    value["sections"].append(dict(id="sec:bar", kind="truss2d", material_id="mat:1", A=0.01))
    value["elements"].append(
        dict(id="bar:1", kind="truss2d", node_ids=["node:j", "node:k"], section_id="sec:bar")
    )
    value["supports"].append(dict(node_id="node:k", fixed_dofs=["UY"]))
    value["loads"].append(
        dict(
            id="load:bar",
            kind="nodal",
            pattern_id="pattern:1",
            target_id="node:k",
            force=[1000, 0, 0],
            moment=[0, 0, 0],
        )
    )
    value["load_cases"].append(
        dict(id="case:2", kind="linear_static", patterns=[dict(pattern_id="pattern:1", factor=2)])
    )
    value["load_combinations"] = [
        dict(id="combo:1", kind="linear_add", cases=[dict(case_id="case:1", factor=2)])
    ]
    model = compiled(value)
    result = solve(model)
    check(
        "mixed_tip_u",
        float(result.displacements[model.dofs.index(("node:k", "UX")), 0]),
        1000 * 6 / (200e9 * 0.01),
    )
    check(
        "mixed_combo_u",
        float(result.displacements[model.dofs.index(("node:k", "UX")), 2]),
        2 * 1000 * 6 / (200e9 * 0.01),
    )

    value = benchmark_model()
    value["gravity"] = [0, -10, 0]
    value["load_patterns"][0]["self_weight_multiplier"] = 1
    value["loads"] = []
    model = compiled(value)
    result = solve(model)
    check(
        "self_weight_v",
        float(result.displacements[model.dofs.index(("node:j", "UY")), 0]),
        -7850 * 0.01 * 10 * 3**4 / (8 * 200e9 * 8.33e-6),
    )

    # Evidence binds the actual installed implementation as well as analytical observations.
    root = Path(__file__).resolve().parent
    source_hashes = {
        name: digest((root / name).read_bytes())
        for name in (
            "elements.py",
            "kernel.py",
            "plane_elements.py",
            "adapter.py",
            "raw_members.py",
            "verification.py",
            "version.py",
        )
    }
    return dict(
        suite_version=SUITE_VERSION,
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        source_hashes=source_hashes,
        observations=observations,
        result_stage="raw",
        quality_certified=False,
    )


def verify(adapter: SolverAdapter) -> VerificationReceipt:
    if not isinstance(adapter, NativeAdapter):
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Wrong native adapter implementation")
    report = verification_report(adapter)
    return VerificationReceipt(
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        rule_ids=tuple(r.rule_id for r in adapter.capabilities().verified_rules),
        suite_version=SUITE_VERSION,
        evidence_hash=digest(
            json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ),
    )
