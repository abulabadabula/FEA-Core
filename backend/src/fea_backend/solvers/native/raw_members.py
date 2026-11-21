"""Portable planar member recovery export shared by native and continuum entry points."""

import numpy as np

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.numerics import MemberSample, NativeMemberCase, NativeMemberResult
from fea_backend.solvers.native.kernel import NativeSolution, sample_element


def member_results(
    model: AnalysisModel, result: NativeSolution, member_stations: int, include_samples: bool = True
) -> tuple[NativeMemberResult, ...]:
    stations = tuple(float(v) for v in np.linspace(0, 1, member_stations))
    members = []
    for element in model.elements:
        if element.kind not in {"frame2d", "truss2d"}:
            continue
        response = result.elements[element.source_id]
        members.append(
            NativeMemberResult(
                entity_id=element.source_id,
                analysis_id=element.analysis_id,
                kind="frame2d" if element.kind == "frame2d" else "truss2d",
                node_ids=(
                    model.nodes[element.node_indices[0]].source_id,
                    model.nodes[element.node_indices[1]].source_id,
                ),
                length=response.length,
                axial_rigidity=response.EA,
                bending_rigidity=response.EI,
                local_axes=element.local_axes,
                releases_i=element.releases_i,
                releases_j=element.releases_j,
                original_stiffness=tuple(
                    tuple(float(v) for v in row) for row in response.original_stiffness
                ),
                cases=tuple(
                    NativeMemberCase(
                        case_id=case_id,
                        local_displacements=tuple(response.local_displacements[:, column]),
                        end_actions=tuple(response.end_forces[:, column]),
                        consistent_loads=tuple(response.consistent_loads[:, column]),
                        effective_loads=tuple(response.effective_loads[:, column]),
                        distributed=(
                            float(response.distributed[0, column]),
                            float(response.distributed[1, column]),
                        ),
                        samples=tuple(
                            MemberSample(**sample.__dict__)
                            for sample in sample_element(response, column, stations)
                        )
                        if include_samples
                        else (),
                    )
                    for column, case_id in enumerate(result.cases)
                ),
            )
        )
    return tuple(members)
