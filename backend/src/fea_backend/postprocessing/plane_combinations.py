"""Bounded signed superposition after frozen raw validation; no solver imports."""

from collections.abc import Sequence

import numpy as np
from scipy.sparse import csr_matrix

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.numerics import (
    MemberSample,
    NativeCaseResult,
    NativeMemberCase,
    NumericalMeasurements,
)
from fea_backend.domain.plane import PlaneElementResult, PlaneSolveResult
from fea_backend.domain.results import PostprocessSettings
from fea_backend.errors import BackendError
from fea_backend.postprocessing.inputs import pattern_factors


def weighted(rows: Sequence[Sequence[float]], coefficients: Sequence[float]) -> tuple[float, ...]:
    vector = np.zeros(len(rows[0]), dtype=np.float64)
    for row, coefficient in zip(rows, coefficients, strict=True):
        vector += coefficient * np.asarray(row)
    return tuple(float(v) for v in vector)


def derive_response(
    model: AnalysisModel, raw: PlaneSolveResult, settings: PostprocessSettings
) -> tuple[PlaneSolveResult | None, dict[str, dict[str, float]]]:
    """Temporary response view only; never serialized as an engine's raw execution.

    Keep linear end actions and tensors, but recompute quadratic discrete energy.
    Definition order is the DAG order: forward/unknown references fail explicitly.
    """
    count = len(settings.combinations)
    if not count:
        return None, {}
    points = sum(len(p.points) for p in raw.plane_elements if p.case_id == raw.cases[0].case_id)
    samples = sum(len(m.cases[0].samples) for m in raw.members)
    if (
        count * len(model.dof_map.entries) > 1_000_000
        or count * points > 100_000
        or count * samples > 100_000
    ):
        raise BackendError(
            "POSTPROCESSING_RESOURCE_LIMIT", "Derived plane response budget exceeded"
        )
    declared = {c.id for c in model.cases}
    cases = {c.case_id: c for c in raw.cases}
    planes = {
        c.case_id: {p.entity_id: p for p in raw.plane_elements if p.case_id == c.case_id}
        for c in raw.cases
    }
    members = {m.entity_id: {c.case_id: c for c in m.cases} for m in raw.members}
    factors = pattern_factors(model)
    assert raw.system is not None
    matrix = raw.system.stiffness
    k = csr_matrix((matrix.data, matrix.indices, matrix.indptr), shape=(matrix.size, matrix.size))
    fixed, free = list(model.dof_map.constrained_indices), list(model.dof_map.free_indices)
    fixed_set = set(fixed)
    expansion_work = 0
    nonzero = any(d.prescribed_value not in (None, 0.0) for d in model.dof_map.entries)
    origins = {
        n.source_id: np.asarray(n.coordinates[:2]) - np.asarray(model.nodes[0].coordinates[:2])
        for n in model.nodes
    }
    output, plane_output = [], []
    for definition in settings.combinations:
        if (
            definition.id in declared
            or definition.id in cases
            or any(t.case_id not in cases for t in definition.terms)
        ):
            raise BackendError(
                "RESULT_COMBINATION_INVALID", "Duplicate, shadowed, forward or unknown static case"
            )
        coefficients = tuple(t.factor for t in definition.terms)
        if nonzero and not np.isclose(sum(coefficients), 1, rtol=0, atol=1e-12):
            raise BackendError(
                "RESULT_COMBINATION_INVALID", "Combination would scale nonzero boundary values"
            )
        sources = [cases[t.case_id] for t in definition.terms]
        vectors = {
            key: weighted([getattr(c, key) for c in sources], coefficients)
            for key in ("displacements", "applied_loads", "reactions")
        }
        u, f, r = (
            np.asarray(vectors[key]) for key in ("displacements", "applied_loads", "reactions")
        )
        energy = float(u @ k @ u / 2)
        work, prescribed_work = float(u @ f), float(u[fixed] @ r[fixed])
        balance = np.zeros(3)
        for d in model.dof_map.entries:
            v = f[d.index] + (r[d.index] if d.index in fixed_set else 0)
            x, y = origins[d.node_id]
            balance += (
                [v, 0, -y * v] if d.dof == "UX" else [0, v, x * v] if d.dof == "UY" else [0, 0, v]
            )
        residual = k @ u - f
        measurement = NumericalMeasurements(
            free_residual=float(np.max(np.abs(residual[free]), initial=0)),
            equilibrium=tuple(float(v) for v in balance),
            equilibrium_relative=float(np.max(np.abs(balance), initial=0))
            / max(float(np.max(np.abs(f), initial=0)), float(np.max(np.abs(r), initial=0)), 1e-300),
            discrete_strain_energy=energy,
            load_work=work,
            prescribed_work=prescribed_work,
            energy_relative=abs(2 * energy - work - prescribed_work)
            / max(abs(2 * energy), abs(work) + abs(prescribed_work), 1e-300),
        )
        case = NativeCaseResult.model_validate(
            dict(case_id=definition.id, measurements=measurement, **vectors)
        )
        output.append(case)
        cases[definition.id] = case
        expanded: dict[str, float] = {}
        for term in definition.terms:
            for pattern, factor in factors[term.case_id].items():
                expansion_work += 1
                if expansion_work > 500_000:
                    raise BackendError(
                        "POSTPROCESSING_RESOURCE_LIMIT",
                        "Derived coefficient expansion budget exceeded",
                    )
                expanded[pattern] = expanded.get(pattern, 0) + term.factor * factor
        if not all(np.isfinite(v) for v in expanded.values()):
            raise BackendError("NONFINITE_RESULT", "Derived plane load coefficients overflow")
        factors[definition.id] = expanded
        template_planes = planes[definition.terms[0].case_id]
        derived_planes = {}
        for entity, template in template_planes.items():
            other = [planes[t.case_id][entity] for t in definition.terms]
            point_output = []
            for index, point in enumerate(template.points):
                source_points = [p.points[index] for p in other]
                data = point.model_dump()
                for key in ("strain", "stress"):
                    data[key] = weighted([getattr(p, key) for p in source_points], coefficients)
                for key in ("epsilon_zz", "sigma_zz"):
                    data[key] = weighted([(getattr(p, key),) for p in source_points], coefficients)[
                        0
                    ]
                point_output.append(type(point).model_validate(data))
            derived = PlaneElementResult.model_validate(
                {**template.model_dump(), "case_id": definition.id, "points": point_output}
            )
            plane_output.append(derived)
            derived_planes[entity] = derived
        planes[definition.id] = derived_planes
        for member in raw.members:
            source_members = [members[member.entity_id][t.case_id] for t in definition.terms]
            data = {
                key: weighted([getattr(m, key) for m in source_members], coefficients)
                for key in (
                    "local_displacements",
                    "end_actions",
                    "consistent_loads",
                    "effective_loads",
                    "distributed",
                )
            }
            samples_out = []
            for index, sample in enumerate(source_members[0].samples):
                row = {
                    key: weighted(
                        [(getattr(m.samples[index], key),) for m in source_members], coefficients
                    )[0]
                    for key in (
                        "axial_force",
                        "shear_force",
                        "bending_moment",
                        "axial_displacement",
                        "transverse_displacement",
                    )
                }
                samples_out.append(MemberSample.model_validate(dict(x=sample.x, **row)))
            members[member.entity_id][definition.id] = NativeMemberCase.model_validate(
                dict(case_id=definition.id, samples=samples_out, **data)
            )
    ids = tuple(c.case_id for c in output)
    derived_members = tuple(
        m.model_copy(update={"cases": tuple(members[m.entity_id][key] for key in ids)})
        for m in raw.members
    )
    response = raw.model_copy(
        update={
            "cases": tuple(output),
            "plane_elements": tuple(plane_output),
            "members": derived_members,
            "factorizations": 0,
        }
    )
    response = PlaneSolveResult.model_validate_json(response.model_dump_json())
    return response, {key: factors[key] for key in ids}
