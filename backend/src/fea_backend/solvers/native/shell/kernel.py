"""Unified native shell/beam sparse static solve. Five physical shell DOFs, no penalty."""

from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.sparse import coo_matrix

from fea_backend.domain.compilation import CompiledElement
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import Frame3DSection, SurfaceSection
from fea_backend.domain.shell_results import ShellCaseResult, ShellMemberResult, ShellPoint
from fea_backend.domain.spatial_connections import SpatialConstraintCase
from fea_backend.domain.spatial_results import (
    SpatialCaseResult,
    SpatialMemberCase,
    SpatialSample,
    SpatialSubmember,
)
from fea_backend.errors import BackendError
from fea_backend.preprocessing.shell_geometry import (
    SURFACE_FORMULATIONS,
    require_surface_load,
    shell_dofs,
    surface_formulation,
    surface_geometry,
)
from fea_backend.solvers.native.elements import Array
from fea_backend.solvers.native.frame3d import elements as beam
from fea_backend.solvers.native.frame3d.kernel import DOFS, MemberAssembly, segments
from fea_backend.solvers.native.kernel import _case_factors, solve_reduced
from fea_backend.solvers.native.shell import elements as shell
from fea_backend.solvers.native.shell import formulations, isoparametric


@dataclass(frozen=True)
class ShellAssembly:
    element: CompiledElement
    constitutive: shell.ShellElement
    transform: Array
    load: Array


@dataclass(frozen=True)
class ShellSolution:
    stiffness: Any
    cases: tuple[SpatialCaseResult, ...]
    shells: tuple[ShellMemberResult, ...]
    submembers: tuple[SpatialSubmember, ...]
    condition_estimate: float
    factorizations: int
    connection_cases: tuple[SpatialConstraintCase, ...] = ()


def validate(model: AnalysisModel) -> None:
    if (
        model.settings.shell_policy == "reject"
        and any(e.kind in {"shell3", "shell4"} for e in model.elements)
    ) or any(
        v is not None
        for v in (model.equal_reduction, model.body_reduction, model.diaphragm_reduction)
    ):
        raise BackendError("UNSUPPORTED_FEATURE", "Use explicit MITC4 policy without MPC")
    if (
        (
            not any(e.kind in {"shell3", "shell4"} for e in model.elements)
            and model.spatial_reduction is None
        )
        or len(model.dof_map.entries) > 6000
        or len(model.elements) > 2000
        or len(model.cases) > 32
    ):
        raise BackendError("SHELL_RESOURCE_LIMIT", "MITC4 shell/DOF/element/case budget exceeded")
    if (
        model.spatial_reduction is not None
        and model.settings.constraint_policy != "spatial_rigid_3d"
    ):
        raise BackendError("UNSUPPORTED_FEATURE", "Spatial reduction requires its explicit policy")
    if any(
        (
            e.kind not in {"shell3", "shell4"}
            or e.kind == "shell3"
            and (
                e.formulation != "Membrane"
                or model.settings.shell_policy != "planar_surface_cartesian"
            )
            or e.formulation not in SURFACE_FORMULATIONS
            or model.settings.shell_policy == "mitc4_rectangular_cartesian"
            and e.formulation != "Shell-Thick"
        )
        and (
            e.kind != "frame3d"
            or e.formulation
            not in (
                {"euler_bernoulli", "timoshenko"}
                if model.spatial_reduction is not None
                else {"euler_bernoulli"}
            )
        )
        for e in model.elements
    ):
        raise BackendError(
            "UNSUPPORTED_FEATURE",
            "Only explicitly selected rectangular surface behaviors and spatial EB frames verified",
        )
    if model.spatial_reduction is None and any(
        e.stiffness_modifiers is not None for e in model.elements
    ):
        raise BackendError(
            "UNSUPPORTED_FEATURE", "Effective stiffness requires native-connected-3d"
        )
    if any(not n.dof_indices for n in model.nodes):
        raise BackendError("UNSUPPORTED_FEATURE", "Shell execution requires connected nodes")
    if any(load.kind not in {"nodal", "uniform_frame", "surface_traction"} for load in model.loads):
        raise BackendError("UNSUPPORTED_FEATURE", "Unverified shell/beam load")
    if any(c.kind not in {"linear_static", "linear_add"} for c in model.cases):
        raise BackendError("UNSUPPORTED_FEATURE", "Shell execution requires signed linear cases")


def assemble(
    model: AnalysisModel, case_ids: tuple[str, ...] | None, split: bool
) -> tuple[Any, Array, tuple[str, ...], tuple[ShellAssembly, ...], tuple[MemberAssembly, ...]]:
    validate(model)
    cases, factors = _case_factors(model, case_ids)
    count = len(cases)
    materials = {m.id: m for m in model.materials}
    patterns = {p.id: i for i, p in enumerate(model.patterns)}
    distributed: dict[str, Array] = {}
    loads = np.zeros((len(model.dof_map.entries), count))
    for load in model.loads:
        weights = factors[patterns[load.pattern_id]]
        if load.kind == "nodal":
            for index, value in load.nodal_values:
                loads[index] += value * weights
        else:
            target = next(e for e in model.elements if e.analysis_id == load.target_analysis_id)
            density = np.asarray(load.values)
            if load.coordinate_system == "global":
                density = np.asarray(target.local_axes) @ density
            if target.kind in {"shell3", "shell4"}:
                require_surface_load(
                    target.formulation, (float(density[0]), float(density[1]), float(density[2]))
                )
            distributed.setdefault(target.analysis_id, np.zeros((3, count)))[:] += (
                density[:, None] * weights
            )
    rows: list[int] = []
    columns: list[int] = []
    values: list[float] = []
    shells = []
    beams = []

    def add(indices: tuple[int, ...], K: Array, f: Array) -> None:
        size = len(indices)
        rows.extend(np.repeat(indices, size).tolist())
        columns.extend(np.tile(indices, size).tolist())
        values.extend(((K + K.T) / 2).ravel().tolist())
        loads[list(indices)] += f

    for element in model.elements:
        if element.kind not in {"shell3", "shell4"}:
            continue
        section = element.section
        assert isinstance(section, SurfaceSection)
        material = materials[section.material_id]
        if material.nu is None:
            raise BackendError("MATERIAL_INVALID", "Shell requires explicit Poisson ratio")
        points = tuple(model.nodes[i].coordinates for i in element.node_indices)
        axes, _, local_coordinates = surface_geometry(
            points, element.formulation, model.settings.shell_policy
        )
        active = tuple(
            DOFS.index(d)
            for d in shell_dofs(points, element.formulation, model.settings.shell_policy)
        )
        if not np.allclose(axes, element.local_axes, rtol=0, atol=1e-12) or len(
            element.dof_indices
        ) != len(points) * len(active):
            raise BackendError("INPUT_INVALID", "Compiled shell mapping differs")
        T = shell.transform(np.asarray(axes), active, len(points))
        if model.settings.shell_policy == "planar_surface_cartesian" and element.formulation in {
            "Membrane",
            "Shell-Thick",
        }:
            data = isoparametric.build(
                np.asarray(local_coordinates),
                section.thickness,
                material.E,
                material.nu,
                element.formulation,
            )
        else:
            data = formulations.build(
                local_coordinates[1][0],
                local_coordinates[3][1],
                section.thickness,
                material.E,
                material.nu,
                element.formulation,
            )
        if element.stiffness_modifiers is not None:
            from fea_backend.domain.models import SurfaceStiffnessModifiers
            from fea_backend.solvers.native.shell.modifiers import apply

            assert isinstance(element.stiffness_modifiers, SurfaceStiffnessModifiers)
            data = apply(data, element.stiffness_modifiers)
        f = formulations.uniform_load(
            data, distributed.get(element.analysis_id, np.zeros((3, count)))
        )
        add(element.dof_indices, T.T @ data.stiffness @ T, T.T @ f)
        shells.append(ShellAssembly(element, data, T, f))
    frame_model = model.model_copy(
        update={"elements": tuple(e for e in model.elements if e.kind == "frame3d")}
    )
    for child in segments(frame_model, split):
        e = child.parent
        section = e.section
        assert isinstance(section, Frame3DSection)
        material = materials[section.material_id]
        if material.nu is None:
            raise BackendError("MATERIAL_INVALID", "Spatial frame requires nu")
        L = child.end - child.start
        from fea_backend.solvers.native.frame3d.properties import effective

        EA, EIy, EIz, GJ, GAy, GAz = effective(e, material)
        shear = (GAy, GAz) if GAy is not None and GAz is not None else None
        K = beam.stiffness(L, 1.0, 1.0, EA, EIy, EIz, GJ, shear_areas=shear)
        released = tuple(DOFS.index(d) for d in child.releases_i) + tuple(
            6 + DOFS.index(d) for d in child.releases_j
        )
        condensation = beam.condense(K, released)
        T = beam.transformation(np.asarray(e.local_axes))
        # A connected frame activates all six DOFs at both ends; interior split
        # nodes must also be actual frame nodes, not shell-only five-DOF nodes.
        if any(len(model.nodes[i].dof_indices) != 6 for i in child.node_indices):
            raise BackendError(
                "SHELL_CONNECTION_UNSUPPORTED", "Split beams require explicit six-DOF frame nodes"
            )
        indices = tuple(i for node in child.node_indices for i in model.nodes[node].dof_indices)
        q = distributed.get(e.analysis_id, np.zeros((3, count)))
        f = beam.uniform_load(L, q)
        add(indices, T.T @ condensation.stiffness @ T, T.T @ condensation.loads(f))
        beams.append(
            MemberAssembly(
                child,
                indices,
                T,
                condensation,
                q,
                f,
                (EA, EIy, EIz),
                shear,
            )
        )
    Kglobal = coo_matrix((values, (rows, columns)), shape=(loads.shape[0], loads.shape[0])).tocsr()
    Kglobal.sum_duplicates()
    Kglobal.eliminate_zeros()
    Kglobal.sort_indices()
    if not np.isfinite(Kglobal.data).all() or not np.isfinite(loads).all():
        raise BackendError("NONFINITE_RESULT", "Non-finite shell/beam assembly")
    return Kglobal, loads, cases, tuple(shells), tuple(beams)


def solve(
    model: AnalysisModel,
    case_ids: tuple[str, ...] | None = None,
    *,
    split: bool = False,
    stations: int = 11,
    condition_limit: float = 1e12,
    residual_tolerance: float = 1e-8,
) -> ShellSolution:
    try:
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            return _solve(model, case_ids, split, stations, condition_limit, residual_tolerance)
    except (FloatingPointError, OverflowError) as exc:
        raise BackendError("NONFINITE_RESULT", "Non-finite shell arithmetic") from exc


def _solve(
    model: AnalysisModel,
    case_ids: tuple[str, ...] | None,
    split: bool,
    stations: int,
    condition_limit: float,
    residual_tolerance: float,
) -> ShellSolution:
    if (
        type(stations) is not int
        or not 2 <= stations <= 101
        or not 1e4 <= condition_limit <= 1e12
        or not 1e-14 <= residual_tolerance <= 1e-8
    ):
        raise BackendError("INPUT_INVALID", "Invalid shell numerical settings")
    K, f, cases, shells, beams = assemble(model, case_ids, split)
    if (
        len(cases)
        * (sum(len(formulations.samples(s.constitutive)) for s in shells) + stations * len(beams))
        > 100_000
    ):
        raise BackendError("SHELL_RESOURCE_LIMIT", "Shell/beam observation budget exceeded")
    free, fixed = list(model.dof_map.free_indices), list(model.dof_map.constrained_indices)
    u = np.zeros_like(f)
    for i in fixed:
        u[i] = float(model.dof_map.entries[i].prescribed_value or 0)
    condition, count = 1.0, 0
    connection_cases: tuple[SpatialConstraintCase, ...] = ()
    projection = None
    if model.spatial_reduction is not None:
        from fea_backend.solvers.native.spatial_constraints import solve as constrained_solve

        u, condition, count, connection_cases, projection = constrained_solve(
            K,
            f,
            cases,
            model.spatial_reduction,
            tuple(e.dof for e in model.dof_map.entries),
            condition_limit,
        )
    elif free:
        u[free], condition = solve_reduced(
            K[free][:, free].tocsc(), f[free] - K[free][:, fixed] @ u[fixed], condition_limit
        )
        count = 1
    reactions = np.asarray(K @ u - f)
    if not np.isfinite(u).all() or not np.isfinite(reactions).all():
        raise BackendError("NONFINITE_RESULT", "Non-finite shell solution")
    output = []
    for column, case in enumerate(cases):
        free_residual = (
            np.asarray(projection.T @ reactions[:, column])
            if projection is not None
            else reactions[free, column]
        )
        error = float(np.max(np.abs(free_residual), initial=0)) / max(
            float(np.max(np.abs(f[:, column]), initial=0)),
            float(np.max(np.abs((K @ u)[:, column]), initial=0)),
            1.0,
        )
        if error > residual_tolerance:
            raise BackendError("NUMERICAL_RESIDUAL", "Shell free residual exceeds tolerance")
        output.append(
            SpatialCaseResult(
                case_id=case,
                displacements=tuple(u[:, column]),
                applied_loads=tuple(f[:, column]),
                reactions=tuple(reactions[:, column]),
                free_residual_relative=error,
            )
        )
    shell_output = []
    for item in shells:
        e, data = item.element, item.constitutive
        local = item.transform @ u[list(e.dof_indices)]
        actions = data.stiffness @ local - item.load
        case_output = []
        coordinates = np.asarray([model.nodes[i].coordinates for i in e.node_indices])
        for column, case in enumerate(cases):
            points = []
            for index, (xi, eta, weight) in enumerate(formulations.samples(data)):
                N, Bm, Bb, Bs = formulations.operators(data, xi, eta)
                strain, curvature, shear = (
                    Bm @ local[:, column],
                    Bb @ local[:, column],
                    Bs @ local[:, column],
                )
                n, m, q = (
                    data.membrane @ strain,
                    data.bending @ curvature,
                    formulations.shear_recovery(data, xi, eta) @ local[:, column],
                )
                points.append(
                    ShellPoint(
                        point_index=index,
                        natural_coordinates=(xi, eta),
                        coordinates=tuple(N @ coordinates),
                        integration_measure=formulations.integration_measure(data, xi, eta, weight),
                        membrane_strain=tuple(strain),
                        curvature=tuple(curvature),
                        shear_strain=tuple(shear),
                        membrane_force=tuple(n),
                        bending_moment=tuple(m),
                        shear_force=tuple(q),
                        top_stress=tuple(n / data.thickness + 6 * m / data.thickness**2),
                        bottom_stress=tuple(n / data.thickness - 6 * m / data.thickness**2),
                    )
                )
            case_output.append(
                ShellCaseResult(
                    case_id=case,
                    local_displacements=tuple(local[:, column]),
                    end_actions=tuple(actions[:, column]),
                    points=tuple(points),
                )
            )
        shell_output.append(
            ShellMemberResult(
                formulation=surface_formulation(e.formulation, len(e.node_indices)),
                entity_id=e.source_id,
                analysis_id=e.analysis_id,
                node_ids=tuple(model.nodes[i].source_id for i in e.node_indices),
                local_axes=e.local_axes,
                cases=tuple(case_output),
            )
        )
    beam_output = []
    for beam_item in beams:
        child = beam_item.segment
        e = child.parent
        L = child.end - child.start
        joint = beam_item.transform @ u[list(beam_item.indices)]
        internal = beam_item.condensation.recover(joint, beam_item.load)
        actions = beam_item.condensation.original @ internal - beam_item.load
        case_output_beam = []
        origin = np.asarray(model.nodes[child.node_indices[0]].coordinates)
        for column, case in enumerate(cases):
            samples = []
            for x in np.linspace(0, L, stations):
                if beam_item.shear_rigidities is not None:
                    from fea_backend.solvers.native.frame3d.timoshenko import sample as shear_sample

                    d, force, moment = shear_sample(
                        L,
                        beam_item.rigidities,
                        beam_item.shear_rigidities,
                        internal[:, column],
                        actions[:, column],
                        beam_item.q[:, column],
                        float(x),
                    )
                else:
                    d, force, moment = beam.sample(
                        L,
                        beam_item.rigidities,
                        internal[:, column],
                        actions[:, column],
                        beam_item.q[:, column],
                        float(x),
                    )
                samples.append(
                    SpatialSample(
                        station=child.start + float(x),
                        coordinates=tuple(origin + x * np.asarray(e.local_axes[0])),
                        local_translation=tuple(d),
                        local_force=tuple(force),
                        local_moment=tuple(moment),
                    )
                )
            case_output_beam.append(
                SpatialMemberCase(
                    case_id=case,
                    local_joint_displacements=tuple(joint[:, column]),
                    end_actions=tuple(actions[:, column]),
                    samples=tuple(samples),
                )
            )
        beam_output.append(
            SpatialSubmember(
                entity_id=e.source_id,
                analysis_id=e.analysis_id,
                engine_member_id=e.analysis_id,
                engine_submember_id=f"{e.analysis_id}:native:{child.number}",
                node_ids=tuple(model.nodes[i].source_id for i in child.node_indices),
                station_start=child.start,
                station_end=child.end,
                local_axes=e.local_axes,
                releases_i=child.releases_i,
                releases_j=child.releases_j,
                cases=tuple(case_output_beam),
            )
        )
    return ShellSolution(
        K,
        tuple(output),
        tuple(shell_output),
        tuple(beam_output),
        condition,
        count,
        connection_cases,
    )
