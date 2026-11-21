"""Executable mixed analytical references, independent of the test package."""

import math
from typing import Any
from uuid import UUID

from fea_backend.domain.models import CanonicalModel
from fea_backend.domain.plane import PlaneCheckSettings, PlaneSolveRequest
from fea_backend.errors import BackendError
from fea_backend.postprocessing.plane import check_plane
from fea_backend.solvers.native.plane import solve_plane


def benchmark_mixed(
    topology: str, mode: str, kind: str = "frame2d", release: str = ""
) -> dict[str, Any]:
    from fea_backend.solvers.native.plane_verification import benchmark_model

    value = benchmark_model(topology, mode)
    section = dict(id="member:s", kind=kind, material_id="m", A=0.01)
    if kind == "frame2d":
        section["Iz"] = 1e-5
    value["sections"].append(section)
    value["elements"].append(
        dict(id="member", kind=kind, node_ids=["a", "b"], section_id="member:s")
    )
    if kind == "frame2d":
        value["supports"].extend([dict(node_id=n, fixed_dofs=["RZ"]) for n in ("a", "b")])
    value["loads"].append(
        dict(
            id="axial",
            kind="nodal",
            target_id="b",
            pattern_id="p",
            force=[12 * (0.91 if mode == "plane-strain" else 1), 0, 0],
            moment=[0, 0, 0],
        )
    )
    if release:
        member = value["elements"][-1]
        member["releases_j"] = ["RZ"]
        member["releases_i"] = ["RZ"] if release == "both" else []
        value["supports"] = [
            dict(node_id=n, fixed_dofs=["UX", "UY"] + (["RZ"] if n in {"a", "b"} else []))
            for n in "abcd"
        ]
        value["loads"] = [
            dict(
                id="q",
                kind="uniform_frame",
                target_id="member",
                pattern_id="p",
                coordinate_system="local",
                value=[0, -1000, 0],
            )
        ]
    return value


def mixed_observations() -> list[dict[str, object]]:
    observations: list[dict[str, object]] = []

    def check(name: str, actual: float, expected: float, absolute: float = 1e-12) -> None:
        if not math.isfinite(actual) or not math.isclose(
            actual, expected, rel_tol=3e-11, abs_tol=absolute
        ):
            raise BackendError(
                "CAPABILITY_VERIFICATION_FAILED", "Mixed plane analytical acceptance failed"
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
            for kind in ("frame2d", "truss2d"):
                request = PlaneSolveRequest(
                    model=CanonicalModel.model_validate(benchmark_mixed(topology, mode, kind)),
                    revision_id=UUID(int=20),
                    member_stations=5,
                )
                raw = solve_plane(request)
                if (
                    check_plane(request, raw, PlaneCheckSettings(allow_mixed=True)).quality.status
                    != "passed"
                ):
                    raise BackendError(
                        "CAPABILITY_VERIFICATION_FAILED", "Independent mixed acceptance failed"
                    )
                prefix = f"mixed/{topology}/{mode}/{kind}"
                expected = 12 * (0.91 if mode == "plane-strain" else 1)
                for sample in raw.members[0].cases[0].samples:
                    check(prefix + "/axial", sample.axial_force, expected, 1e-7)
                for element in raw.plane_elements:
                    for point in element.points:
                        check(prefix + "/sxx", point.stress[0], 1200, 1e-7)
                        check(
                            prefix + "/szz",
                            point.sigma_zz,
                            360 if mode == "plane-strain" else 0,
                            1e-7,
                        )
                rotations = {d.node_id for d in raw.dof_map.entries if d.dof == "RZ"}
                if rotations != ({"a", "b"} if kind == "frame2d" else set()):
                    raise BackendError(
                        "CAPABILITY_VERIFICATION_FAILED", "Mixed DOF activation differs"
                    )
        for release in ("one", "both"):
            request = PlaneSolveRequest(
                model=CanonicalModel.model_validate(
                    benchmark_mixed(topology, "plane-stress", release=release)
                ),
                revision_id=UUID(int=20),
                member_stations=5,
            )
            raw = solve_plane(request)
            if (
                check_plane(request, raw, PlaneCheckSettings(allow_mixed=True)).quality.status
                != "passed"
            ):
                raise BackendError(
                    "CAPABILITY_VERIFICATION_FAILED", "Independent release acceptance failed"
                )
            member = raw.members[0].cases[0]
            prefix = f"mixed/{topology}/{release}"
            check(
                prefix + "/midspan",
                member.samples[2].transverse_displacement,
                -1000 / (200e9 * 1e-5) * (5 / 384 if release == "both" else 1 / 192),
            )
            check(prefix + "/hinge_moment", member.end_actions[5], 0, 1e-7)
            if release == "both":
                check(prefix + "/root_moment", member.end_actions[2], 0, 1e-7)
            if abs(member.local_displacements[5]) <= 1e-12:
                raise BackendError(
                    "CAPABILITY_VERIFICATION_FAILED", "Released member slope was lost"
                )
    return observations
