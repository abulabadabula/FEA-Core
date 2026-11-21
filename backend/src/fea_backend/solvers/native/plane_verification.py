"""Analytical acceptance of pure-plane raw numerics before advertising the rule."""

import json
import math
from pathlib import Path
from typing import Any
from uuid import UUID

from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.plane import PlaneSolveRequest
from fea_backend.domain.planning import VerificationReceipt
from fea_backend.domain.serialization import digest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.plane import check_plane, checker_hash
from fea_backend.solvers.base import SolverAdapter
from fea_backend.solvers.native.plane import implementation_hash, solve_plane
from fea_backend.solvers.native.plane_adapter import NativePlaneAdapter
from fea_backend.solvers.registry import capabilities_hash

SUITE_VERSION = "native-plane-analytic-acceptance/3"


def benchmark_model(topology: str = "q4", mode: str = "plane-stress") -> dict[str, Any]:
    cells = (("a", "b", "c", "d"),) if topology == "q4" else (("a", "b", "c"), ("a", "c", "d"))
    return dict(
        dimension=2,
        coordinate_system=dict(plane="XY", up_axis="Y"),
        nodes=[
            dict(id=k, coordinates=v)
            for k, v in zip("abcd", ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0)), strict=True)
        ],
        materials=[dict(id="m", E=200e9, nu=0.3, mass_density=1000)],
        sections=[dict(id="s", kind="surface", material_id="m", thickness=0.1, behavior=mode)],
        elements=[
            dict(id=f"e:{i}", kind="surface", formulation=mode, node_ids=ids, section_id="s")
            for i, ids in enumerate(cells)
        ],
        supports=[dict(node_id="a", fixed_dofs=["UX", "UY"]), dict(node_id="d", fixed_dofs=["UX"])],
        load_patterns=[dict(id="p", name="Analytical plane", self_weight_multiplier=0)],
        loads=[
            dict(
                id="t",
                kind="edge_traction",
                pattern_id="p",
                target_id="e:0",
                edge=1,
                coordinate_system="global",
                value=[1200, 0, 0],
            )
        ],
        load_cases=[
            dict(id="case:1", kind="linear_static", patterns=[dict(pattern_id="p", factor=1)])
        ],
    )


def verification_report(adapter: NativePlaneAdapter) -> dict[str, Any]:
    adapter.initialize()
    observations: list[dict[str, object]] = []

    def check(name: str, actual: float, expected: float, absolute: float = 1e-12) -> None:
        if not math.isfinite(actual) or not math.isclose(
            actual, expected, rel_tol=3e-11, abs_tol=absolute
        ):
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Plane analytical acceptance failed"
            )
        observations.append(
            dict(
                name=name,
                observed=actual,
                expected=expected,
                absolute_tolerance=absolute,
                relative_tolerance=3e-11,
            )
        )

    for topology in ("cst", "q4"):
        for mode in ("plane-stress", "plane-strain"):
            request = PlaneSolveRequest(
                model=CanonicalModel.model_validate(benchmark_model(topology, mode)),
                revision_id=UUID(int=20),
            )
            result = solve_plane(request)
            if check_plane(request, result).quality.status != "passed":
                raise BackendError(
                    "CAPABILITY_VERIFICATION_FAILED", "Independent plane acceptance failed"
                )
            prefix = f"{topology}/{mode}"
            for element in result.plane_elements:
                for i, point in enumerate(element.points):
                    label = f"{prefix}/{element.entity_id}/{i}"
                    check(label + "/sxx", point.stress[0], 1200, 1e-7)
                    check(label + "/syy", point.stress[1], 0, 1e-7)
                    check(label + "/txy", point.stress[2], 0, 1e-7)
                    check(
                        label + "/szz", point.sigma_zz, 360 if mode == "plane-strain" else 0, 1e-7
                    )
            ux = next(d.index for d in result.dof_map.entries if d.node_id == "b" and d.dof == "UX")
            check(
                prefix + "/tip_ux",
                result.cases[0].displacements[ux],
                1200 / 200e9 * (0.91 if mode == "plane-strain" else 1),
            )
            check(
                prefix + "/reaction",
                sum(
                    result.cases[0].reactions[d.index]
                    for d in result.dof_map.entries
                    if d.dof == "UX"
                ),
                -120,
                1e-7,
            )
        value = benchmark_model(topology)
        value["loads"] = []
        value["gravity"] = [2, 0, 0]
        value["load_patterns"][0]["self_weight_multiplier"] = 1
        request = PlaneSolveRequest(
            model=CanonicalModel.model_validate(value), revision_id=UUID(int=20)
        )
        result = solve_plane(request)
        if check_plane(request, result).quality.status != "passed":
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Plane body load acceptance failed"
            )
        check(
            topology + "/body_resultant",
            sum(
                result.cases[0].applied_loads[d.index]
                for d in result.dof_map.entries
                if d.dof == "UX"
            ),
            200,
            1e-7,
        )
    from fea_backend.solvers.native.plane_mixed_verification import mixed_observations

    observations.extend(mixed_observations())
    root = Path(__file__).resolve().parent
    report: dict[str, Any] = dict(
        suite_version=SUITE_VERSION,
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        solver_implementation_hash=implementation_hash(),
        checker_implementation_hash=checker_hash(),
        source_hashes={
            name: digest((root / name).read_bytes())
            for name in (
                "plane_adapter.py",
                "plane_verification.py",
                "plane_mixed_verification.py",
                "plane_post_verification.py",
            )
        },
        observations=observations,
        result_stage="raw",
        quality_certified=False,
    )

    from fea_backend.solvers.native.plane_post_verification import post_observations

    report["observations"].extend(post_observations(adapter, report))
    return report


def verify(adapter: SolverAdapter) -> VerificationReceipt:
    if not isinstance(adapter, NativePlaneAdapter):
        raise BackendError("CAPABILITY_VERIFICATION_FAILED", "Wrong plane adapter implementation")
    report = verification_report(adapter)
    return VerificationReceipt(
        capabilities_hash=capabilities_hash(adapter.capabilities()),
        rule_ids=tuple(r.rule_id for r in adapter.capabilities().verified_rules),
        suite_version=SUITE_VERSION,
        evidence_hash=digest(
            json.dumps(report, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        ),
    )
