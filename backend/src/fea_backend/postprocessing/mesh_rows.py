"""Preserve FE sampling identity while returning frozen original-object coordinates."""

from fea_backend.domain.contracts import AnalysisModel, ResultField
from fea_backend.domain.mesh_binding import FrozenMeshBinding


def source_mesh_rows(
    rows: tuple[ResultField, ...], model: AnalysisModel, binding: FrozenMeshBinding | None
) -> tuple[ResultField, ...]:
    if binding is None:
        return rows
    parents = {e.input_id: e for e in binding.elements}
    lengths = {e.source_id: e.measure for e in model.elements}
    result = []
    for row in rows:
        if row.location == "integration_point":
            row = row.model_copy(
                update=dict(entity_id=parents[row.entity_id].source_id, mesh_cell_id=row.entity_id)
            )
        elif row.location == "member_station":
            parent = parents[row.entity_id]
            if parent.member_span_m is not None:
                assert row.station is not None
                start, end = parent.member_span_m
                station = (
                    start
                    if row.station == 0
                    else end
                    if row.station == lengths[row.entity_id]
                    else start + row.station
                )
                row = row.model_copy(
                    update=dict(
                        entity_id=parent.source_id,
                        station=station,
                        subelement_id=f"{parent.input_id}/{row.subelement_id}",
                    )
                )
        result.append(row)
    return tuple(result)
