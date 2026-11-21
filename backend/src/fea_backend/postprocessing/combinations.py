"""Signed static superposition within one frozen system; scalar component envelopes."""

from dataclasses import replace

import numpy as np

from fea_backend.domain.contracts import ResultField
from fea_backend.domain.results import (
    ComponentExtrema,
    EnvelopeComponent,
    EnvelopeSpec,
    PostprocessSettings,
    ResultControl,
)
from fea_backend.errors import BackendError
from fea_backend.postprocessing.quality import CaseVectors
from fea_backend.postprocessing.recovery import MemberView, Observation


def add_cases(
    cases: tuple[CaseVectors, ...],
    views: tuple[MemberView, ...],
    factors: dict[str, dict[str, float]],
    settings: PostprocessSettings,
    nonzero_boundary: bool,
) -> tuple[tuple[CaseVectors, ...], tuple[MemberView, ...]]:
    output, members = list(cases), list(views)
    for definition in settings.combinations:
        lookup = {c.id: c for c in output}
        if definition.id in lookup or any(t.case_id not in lookup for t in definition.terms):
            raise BackendError("RESULT_COMBINATION_INVALID", "Duplicate or unknown static case")
        if nonzero_boundary and not np.isclose(
            sum(t.factor for t in definition.terms), 1.0, rtol=0, atol=1e-12
        ):
            raise BackendError(
                "RESULT_COMBINATION_INVALID", "Combination would scale nonzero boundary values"
            )
        shape = output[0].u.shape
        arrays = [np.zeros(shape, dtype=np.float64) for _ in range(3)]
        expanded: dict[str, float] = {}
        for term in definition.terms:
            source = lookup[term.case_id]
            for array, source_array in zip(arrays, (source.u, source.f, source.r), strict=True):
                array += term.factor * source_array
            for pattern, factor_value in factors[term.case_id].items():
                expanded[pattern] = expanded.get(pattern, 0.0) + term.factor * factor_value
        factors[definition.id] = expanded
        output.append(CaseVectors(definition.id, *arrays))
        by_case = {
            term.case_id: {m.child_id: m for m in members if m.case_id == term.case_id}
            for term in definition.terms
        }
        first = by_case[definition.terms[0].case_id]
        if any(set(group) != set(first) for group in by_case.values()):
            raise BackendError("RESULT_COMBINATION_INVALID", "Member grids differ")
        for key, template in first.items():
            d, actions, q = np.zeros(12), np.zeros(12), np.zeros(3)
            for term in definition.terms:
                value = by_case[term.case_id][key]
                if (value.length, value.start, value.axes, value.node_ids) != (
                    template.length,
                    template.start,
                    template.axes,
                    template.node_ids,
                ):
                    raise BackendError("RESULT_COMBINATION_INVALID", "Member geometry differs")
                d += term.factor * value.d
                actions += term.factor * value.actions
                q += term.factor * value.q
            observations = []
            for index, sample in enumerate(template.observations):
                vectors = []
                for attr in ("force", "moment", "translation"):
                    row = []
                    for component in range(3):
                        value_sum, available = 0.0, True
                        for term in definition.terms:
                            source_samples = by_case[term.case_id][key].observations
                            if (
                                len(source_samples) != len(template.observations)
                                or source_samples[index].x != sample.x
                            ):
                                raise BackendError(
                                    "RESULT_COMBINATION_INVALID", "Sample grids differ"
                                )
                            value = getattr(source_samples[index], attr)[component]
                            if value is None:
                                available = False
                            else:
                                value_sum += term.factor * value
                        row.append(value_sum if available else None)
                    vectors.append(tuple(row))
                observations.append(Observation(sample.x, *vectors))
            members.append(
                replace(
                    template,
                    case_id=definition.id,
                    d=d,
                    actions=actions,
                    q=q,
                    observations=tuple(observations),
                )
            )
    return tuple(output), tuple(members)


def control(row: ResultField, index: int) -> ResultControl:
    value = row.components[index]
    assert value is not None
    building_control = next(
        (c for c in row.building_controls if c.component == row.component_names[index]), None
    )
    return ResultControl(
        building_location=building_control.location
        if building_control is not None
        else row.building_location,
        station_reference=row.station_reference,
        mesh_cell_id=row.mesh_cell_id,
        value=value,
        case_id=row.case_id,
        entity_id=row.entity_id,
        station=row.station,
        subelement_id=row.subelement_id,
        side=row.side,
        point_index=row.point_index,
        coordinates=building_control.coordinates
        if building_control is not None
        else row.coordinates
        if row.point_index is not None or row.building_location is not None
        else None,
        natural_coordinates=row.natural_coordinates,
        surface_side=row.surface_side,
    )


def row_key(row: ResultField) -> tuple[object, ...]:
    return (
        row.building_location,
        row.field,
        row.entity_id,
        row.subelement_id,
        row.station,
        row.side,
        row.component_names,
        row.point_index,
        row.natural_coordinates,
        row.mesh_cell_id,
    )


def envelopes(
    fields: tuple[ResultField, ...], specs: tuple[EnvelopeSpec, ...], limit: int = 200_000
) -> tuple[EnvelopeComponent, ...]:
    result: list[EnvelopeComponent] = []
    by_case: dict[str, dict[tuple[object, ...], ResultField]] = {}
    for row in fields:
        by_case.setdefault(row.case_id, {})[row_key(row)] = row
    for spec in specs:
        if (
            spec.id in by_case
            or len(set(spec.case_ids)) != len(spec.case_ids)
            or any(c not in by_case for c in spec.case_ids)
        ):
            raise BackendError(
                "RESULT_ENVELOPE_INVALID", "Invalid or non-static envelope references"
            )
        first = by_case[spec.case_ids[0]]
        if any(set(by_case[c]) != set(first) for c in spec.case_ids):
            raise BackendError("RESULT_ENVELOPE_INVALID", "Envelope grids differ")
        for key, template in first.items():
            for i, name in enumerate(template.component_names):
                if len(result) >= limit:
                    raise BackendError(
                        "POSTPROCESSING_RESOURCE_LIMIT", "Envelope component limit exceeded"
                    )
                rows = [by_case[c][key] for c in spec.case_ids]
                available = all(r.availability[i] for r in rows)
                controls = [control(r, i) for r in rows] if available else []
                result.append(
                    EnvelopeComponent(
                        mesh_cell_id=template.mesh_cell_id,
                        envelope_id=spec.id,
                        field=template.field,
                        entity_id=template.entity_id,
                        subelement_id=template.subelement_id,
                        station=template.station,
                        side=template.side,
                        point_index=template.point_index,
                        coordinates=template.coordinates
                        if template.point_index is not None
                        else None,
                        natural_coordinates=template.natural_coordinates,
                        component=name,
                        unit=template.unit,
                        available=available,
                        minimum=min(controls, key=lambda c: c.value) if controls else None,
                        maximum=max(controls, key=lambda c: c.value) if controls else None,
                    )
                )
    return tuple(result)


def summary_extrema(fields: tuple[ResultField, ...]) -> tuple[ComponentExtrema, ...]:
    groups: dict[tuple[str, str, str], tuple[ResultControl, ResultControl]] = {}
    for row in fields:
        for i, name in enumerate(row.component_names):
            if row.availability[i]:
                key = (row.field, name, row.unit)
                value = control(row, i)
                low, high = groups.get(key, (value, value))
                groups[key] = (
                    value if value.value < low.value else low,
                    value if value.value > high.value else high,
                )
    return tuple(
        ComponentExtrema(
            field=key[0],
            component=key[1],
            unit=key[2],
            minimum=values[0],
            maximum=values[1],
        )
        for key, values in sorted(groups.items())
    )
