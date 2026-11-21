"""Real upstream analytic gate. No fixture solver or fake numerical results."""

import json
import math
from importlib.util import find_spec
from pathlib import Path
from typing import Any
from uuid import UUID

from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.planning import SolverOption, VerificationReceipt
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.base import SolverAdapter
from fea_backend.solvers.pynite_adapter.adapter import PyniteAdapter
from fea_backend.solvers.pynite_adapter.engine import SpatialSolution, solve
from fea_backend.solvers.registry import capabilities_hash

SUITE_VERSION = "pynite-spatial-analytic/1"


def benchmark_model() -> dict[str, Any]:
    return dict(
        dimension=3,
        coordinate_system=dict(plane="XYZ", up_axis="Z"),
        nodes=[dict(id="node:i", coordinates=[0, 0, 0]), dict(id="node:j", coordinates=[3, 0, 0])],
        materials=[dict(id="mat:1", E=200e9, nu=0.3, mass_density=7850)],
        sections=[
            dict(id="sec:1", kind="frame3d", material_id="mat:1", A=0.01, Iy=4e-6, Iz=8e-6, J=1e-5)
        ],
        elements=[
            dict(id="member:1", kind="frame3d", node_ids=["node:i", "node:j"], section_id="sec:1")
        ],
        supports=[dict(node_id="node:i", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])],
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


def verification_report(adapter: PyniteAdapter) -> dict[str, Any]:
    adapter.initialize()
    observations: list[dict[str, Any]] = []

    def run(value: dict[str, Any], *, split: bool = False) -> SpatialSolution:
        canonical = CanonicalModel.model_validate(value)
        compiled = compile_model(
            canonical,
            CompileRequest(
                revision_id=UUID(int=10),
                revision_hash=content_hash(canonical),
            ),
        )
        if compiled.model is None:
            raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Spatial benchmark rejected")
        settings = (SolverOption(name="split_at_existing_nodes", value=split),)
        if adapter.validate(compiled.model, settings):
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Spatial adapter rejected benchmark"
            )
        return solve(compiled.model, tuple(c.id for c in compiled.model.cases))

    def check(name: str, actual: float, expected: float, absolute: float = 1e-12) -> None:
        if not math.isfinite(actual) or not math.isclose(
            actual,
            expected,
            rel_tol=2e-10,
            abs_tol=absolute,
        ):
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Spatial analytic acceptance failed"
            )
        observations.append(
            dict(
                name=name,
                observed=actual,
                expected=expected,
                absolute_error=abs(actual - expected),
                relative_tolerance=2e-10,
                absolute_tolerance=absolute,
            )
        )

    value = benchmark_model()
    value["loads"][0]["force"] = [1000, -1000, 700]
    value["loads"][0]["moment"] = [500, 0, 0]
    first = run(value)
    tip = first.cases[0].displacements[6:]
    check("axial_extension", tip[0], 1000 * 3 / (200e9 * 0.01))
    check("bend_about_z", tip[1], -1000 * 3**3 / (3 * 200e9 * 8e-6))
    check("bend_about_y", tip[2], 700 * 3**3 / (3 * 200e9 * 4e-6))
    check("torsion", tip[3], 500 * 3 / (200e9 / 2.6 * 1e-5))
    check("rotation_y", tip[4], -700 * 3**2 / (2 * 200e9 * 4e-6))
    check("rotation_z", tip[5], -1000 * 3**2 / (2 * 200e9 * 8e-6))
    for i, expected in enumerate((-1000, 1000, -700, -500, 2100, 3000)):
        check(f"root_reaction_{i}", first.cases[0].reactions[i], expected, 1e-7)
    check(
        "axial_section_tension_sign",
        first.submembers[0].cases[0].samples[5].local_force[0],
        -1000,
        1e-7,
    )

    # Circular shaft J is prescribed independently; never approximate J by unrelated I values.
    value = benchmark_model()
    radius = 0.05
    value["sections"][0].update(
        A=math.pi * radius**2,
        Iy=math.pi * radius**4 / 4,
        Iz=math.pi * radius**4 / 4,
        J=math.pi * radius**4 / 2,
    )
    value["loads"][0].update(force=[0, 0, 0], moment=[500, 0, 0])
    check(
        "circular_shaft",
        run(value).cases[0].displacements[9],
        500 * 3 / (200e9 / 2.6 * math.pi * radius**4 / 2),
    )

    value = benchmark_model()
    angle = math.pi / 5
    value["elements"][0]["rotation"] = angle
    rotated = run(value)
    c, s = math.cos(angle), math.sin(angle)
    check(
        "rotated_asymmetric_y",
        rotated.cases[0].displacements[7],
        -1000 * 3**3 / (3 * 200e9) * (c * c / 8e-6 + s * s / 4e-6),
    )
    check(
        "rotated_asymmetric_z",
        rotated.cases[0].displacements[8],
        -1000 * 3**3 / (3 * 200e9) * c * s * (1 / 8e-6 - 1 / 4e-6),
    )

    # Released, globally loaded pin-ended beam: exact midspan bending and deflection.
    for release, direction, component, inertia in (
        ("RZ", [0, -5000, 0], 1, 8e-6),
        ("RY", [0, 0, -5000], 2, 4e-6),
    ):
        value = benchmark_model()
        value["elements"][0].update(releases_i=[release], releases_j=[release])
        value["supports"].append(
            dict(node_id="node:j", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])
        )
        value["loads"] = [
            dict(
                id="udl:1",
                kind="uniform_frame",
                pattern_id="pattern:1",
                target_id="member:1",
                coordinate_system="global",
                value=direction,
            )
        ]
        result = run(value)
        sample = result.submembers[0].cases[0].samples[5]
        check(
            release + "_released_mid_deflection",
            sample.local_translation[component],
            -5 * 5000 * 3**4 / (384 * 200e9 * inertia),
        )
        index = 5 if release == "RZ" else 4
        check(
            release + "_released_end_moment",
            result.submembers[0].cases[0].end_actions[index],
            0,
            1e-7,
        )
        check(release + "_released_reaction", result.cases[0].reactions[component], 7500, 1e-7)

    value = benchmark_model()
    value["elements"][0]["releases_i"] = ["RX"]
    value["nodes"].append(dict(id="node:k", coordinates=[6, 0, 0]))
    value["elements"].append(
        dict(id="member:2", kind="frame3d", node_ids=["node:j", "node:k"], section_id="sec:1")
    )
    value["loads"][0].update(force=[0, 0, 0], moment=[500, 0, 0])
    value["supports"].append(
        dict(node_id="node:k", fixed_dofs=["UX", "UY", "UZ", "RX", "RY", "RZ"])
    )
    released = run(value)
    check("released_torsion_end_action", released.submembers[0].cases[0].end_actions[3], 0)
    check(
        "released_torsion_joint_rotation",
        released.cases[0].displacements[9],
        500 * 3 / (200e9 / 2.6 * 1e-5),
    )

    value = benchmark_model()
    value["loads"] = []
    value["gravity"] = [0, 0, -10]
    value["load_patterns"][0]["self_weight_multiplier"] = 2
    value["load_cases"].append(
        dict(id="case:2", kind="linear_static", patterns=[dict(pattern_id="pattern:1", factor=3)])
    )
    value["load_combinations"] = [
        dict(
            id="combo:1",
            kind="linear_add",
            cases=[dict(case_id="case:1", factor=2), dict(case_id="case:2", factor=-1)],
        )
    ]
    result = run(value)
    expected_deflection = -2 * 7850 * 0.01 * 10 * 3**4 / (8 * 200e9 * 4e-6)
    for i, multiplier in enumerate((1, 3, -1)):
        check(
            f"self_weight_case_{i}",
            result.cases[i].displacements[8],
            multiplier * expected_deflection,
        )
    # A second solve in the same process must not inherit loads/combos from previous instances.
    check(
        "sequential_model_isolation",
        run(benchmark_model()).cases[0].displacements[7],
        -1000 * 3**3 / (3 * 200e9 * 8e-6),
    )

    value = benchmark_model()
    value["nodes"].append(dict(id="node:m", coordinates=[1.5, 0, 0]))
    value["elements"].append(
        dict(id="member:branch", kind="frame3d", node_ids=["node:m", "node:j"], section_id="sec:1")
    )
    # Parallel second half doubles EI there. Integrate M(x)*m(x)/EI(x) independently.
    value["loads"] = [
        dict(
            id="udl:1",
            kind="uniform_frame",
            pattern_id="pattern:1",
            target_id="member:1",
            coordinate_system="local",
            value=[0, -500, 0],
        )
    ]
    split = run(value, split=True)
    children = [m for m in split.submembers if m.entity_id == "member:1"]
    check("physical_child_count", float(len(children)), 2)
    check("physical_child_station", children[1].station_start, 1.5)
    check(
        "physical_split_udl_deflection",
        split.cases[0].displacements[7],
        -500 * (3**4 - 1.5**4 / 2) / (8 * 200e9 * 8e-6),
    )
    check("physical_split_udl_reaction", split.cases[0].reactions[1], 1500, 1e-7)

    root = Path(__file__).resolve().parent
    spec = find_spec("Pynite")
    assert spec is not None and spec.origin is not None
    upstream = Path(spec.origin).parent
    return dict(
        suite_version=SUITE_VERSION,
        engine_version=adapter.capabilities().engine_version,
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        source_hashes={
            name: digest((root / name).read_bytes())
            for name in ("adapter.py", "engine.py", "verification.py", "version.py")
        },
        upstream_source_hashes={
            name: digest((upstream / name).read_bytes())
            for name in (
                "__init__.py",
                "FEModel3D.py",
                "Member3D.py",
                "PhysMember.py",
                "Analysis.py",
                "FixedEndReactions.py",
            )
        },
        observations=observations,
        result_stage="raw",
        quality_certified=False,
    )


def verify(adapter: SolverAdapter) -> VerificationReceipt:
    if not isinstance(adapter, PyniteAdapter):
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Wrong spatial adapter implementation")
    report = verification_report(adapter)
    return VerificationReceipt(
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        rule_ids=tuple(r.rule_id for r in adapter.capabilities().verified_rules),
        suite_version=SUITE_VERSION,
        evidence_hash=digest(
            json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ),
    )
