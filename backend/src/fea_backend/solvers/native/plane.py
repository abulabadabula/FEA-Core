"""Explicit offline continuum entry point; not a production adapter or published bundle."""

import json
from pathlib import Path

import numpy as np

from fea_backend.domain.compilation import CompileRequest
from fea_backend.domain.numerics import NativeCaseResult, NumericalMeasurements, SparseMatrix
from fea_backend.domain.plane import (
    PlaneElementResult,
    PlaneIntegrationPoint,
    PlaneSolveRequest,
    PlaneSolveResult,
    PlaneSystemData,
    plane_request_hash,
)
from fea_backend.domain.serialization import content_hash, digest
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.solvers.native.adapter import NativeAdapter
from fea_backend.solvers.native.kernel import solve
from fea_backend.solvers.native.raw_members import member_results


def implementation_hash() -> str:
    root = Path(__file__).resolve().parents[2]
    paths = (
        "domain/plane.py",
        "domain/compilation.py",
        "domain/models.py",
        "domain/contracts.py",
        "domain/numerics.py",
        "domain/validation.py",
        "domain/serialization.py",
        "errors.py",
        "preprocessing/compiler.py",
        "preprocessing/validation.py",
        "preprocessing/geometry.py",
        "solvers/native/plane.py",
        "solvers/native/plane_elements.py",
        "solvers/native/elements.py",
        "solvers/native/kernel.py",
        "solvers/native/adapter.py",
        "solvers/native/raw_members.py",
        "solvers/native/version.py",
    )
    hashes = {name: digest((root / name).read_bytes()) for name in paths}
    return digest(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode())


def solve_plane(
    request: PlaneSolveRequest, *, condition_limit: float = 1e12, residual_tolerance: float = 1e-8
) -> PlaneSolveResult:
    NativeAdapter().initialize()  # same installed NumPy/SciPy pins as the shared sparse solver
    canonical = request.model
    if canonical.dimension != 2 or canonical.constraints:
        raise BackendError("UNSUPPORTED_FEATURE", "Offline plane solve requires 2D and no MPC")
    revision_hash = content_hash(canonical)
    compiled = compile_model(
        canonical,
        CompileRequest(
            revision_id=request.revision_id, revision_hash=revision_hash, settings=request.compiler
        ),
    )
    if compiled.model is None:
        first = next(i for i in compiled.report.issues if i.severity == "error")
        raise BackendError(first.code, first.message, first.pointer)
    model = compiled.model
    if not any(e.kind in {"plane3", "plane4"} for e in model.elements):
        raise BackendError(
            "INPUT_INVALID", "Offline plane solve requires at least one plane element"
        )
    case_count = len(request.case_ids) if request.case_ids is not None else len(model.cases)
    point_rows = sum(
        1 if e.kind == "plane3" else 4 for e in model.elements if e.kind in {"plane3", "plane4"}
    )
    if point_rows * case_count > 100_000 or len(model.dof_map.entries) * case_count > 1_000_000:
        raise BackendError("INPUT_INVALID", "Offline plane result row budget exceeded")
    member_rows = (
        sum(e.kind in {"frame2d", "truss2d"} for e in model.elements)
        * case_count
        * request.member_stations
    )
    if member_rows > 100_000:
        raise BackendError("INPUT_INVALID", "Offline mixed member sample budget exceeded")
    solution = solve(
        model,
        request.case_ids,
        edge_tractions=request.edge_tractions,
        condition_limit=condition_limit,
        residual_tolerance=residual_tolerance,
    )
    warnings = {issue.code for issue in compiled.report.issues if issue.severity == "warning"}
    warnings.add("DISPLACEMENT_ELEMENTS_REQUIRE_MESH_CONVERGENCE_CHECK")
    if any(e.kind in {"frame2d", "truss2d"} for e in model.elements):
        warnings.add("SHARED_TRANSLATIONS_DO_NOT_TRANSFER_FRAME_ROTATIONS")
    cases = []
    planes = []
    for column, case_id in enumerate(solution.cases):
        measurement = solution.diagnostics[column]
        cases.append(
            NativeCaseResult(
                case_id=case_id,
                displacements=tuple(solution.displacements[:, column]),
                applied_loads=tuple(solution.loads[:, column]),
                reactions=tuple(solution.reactions[:, column]),
                measurements=NumericalMeasurements(
                    free_residual=measurement.free_residual,
                    equilibrium=measurement.equilibrium,
                    equilibrium_relative=measurement.equilibrium_relative,
                    discrete_strain_energy=measurement.strain_energy,
                    load_work=measurement.load_work,
                    prescribed_work=measurement.prescribed_work,
                    energy_relative=measurement.energy_relative,
                ),
            )
        )
        for element in model.elements:
            if element.source_id not in solution.plane_elements:
                continue
            plane = solution.plane_elements[element.source_id]
            if plane.max_jacobian_condition > 10:
                warnings.add("PLANE_JACOBIAN_CONDITION_ABOVE_10")
            if plane.nu >= 0.45 and plane.mode == "plane-strain":
                warnings.add("PLANE_STRAIN_VOLUMETRIC_LOCKING_RISK")
            u = solution.displacements[list(element.dof_indices), column]
            points = []
            for ip in plane.points:
                strain = ip.B @ u
                stress = plane.D @ strain
                zz = plane.nu * (stress[0] + stress[1]) if plane.mode == "plane-strain" else 0.0
                ezz = (
                    -plane.nu / plane.E * (stress[0] + stress[1])
                    if plane.mode == "plane-stress"
                    else 0.0
                )
                xy = plane.coordinates[0] + ip.shape @ (plane.coordinates - plane.coordinates[0])
                if not np.isfinite((*strain, *stress, zz, ezz, *xy)).all():
                    raise BackendError("NONFINITE_RESULT", "Nonfinite plane integration point")
                points.append(
                    PlaneIntegrationPoint(
                        natural_coordinates=ip.natural,
                        coordinates=(float(xy[0]), float(xy[1]), 0.0),
                        integration_measure=ip.measure,
                        strain=tuple(strain),
                        stress=tuple(stress),
                        epsilon_zz=float(ezz),
                        sigma_zz=float(zz),
                    )
                )
            planes.append(
                PlaneElementResult(
                    entity_id=element.source_id,
                    case_id=case_id,
                    topology="plane3" if element.kind == "plane3" else "plane4",
                    formulation=plane.mode,
                    points=tuple(points),
                )
            )
    return PlaneSolveResult(
        request_hash=plane_request_hash(request),
        revision_hash=revision_hash,
        implementation_hash=implementation_hash(),
        compiled_hash=model.compiled_hash,
        dof_map=model.dof_map,
        cases=tuple(cases),
        plane_elements=tuple(planes),
        condition_estimate=solution.condition_estimate,
        factorizations=solution.factorizations,
        members=member_results(model, solution, request.member_stations),
        warnings=tuple(sorted(warnings)),
        system=PlaneSystemData(
            nodes=model.nodes,
            stiffness=SparseMatrix(
                size=solution.stiffness.shape[0],
                indptr=tuple(int(v) for v in solution.stiffness.indptr),
                indices=tuple(int(v) for v in solution.stiffness.indices),
                data=tuple(solution.stiffness.data),
            ),
        ),
    )
