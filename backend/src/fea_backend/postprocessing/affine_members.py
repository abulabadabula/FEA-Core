"""Common independent member metadata/K/load checks for affine constraint solvers."""

from collections.abc import Callable
from typing import Any

import numpy as np

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import Frame2DSection, Truss2DSection
from fea_backend.domain.numerics import NativeMemberResult
from fea_backend.domain.results import QualityPolicy
from fea_backend.errors import BackendError


def check_member_inputs(
    model: AnalysisModel,
    members: tuple[NativeMemberResult, ...],
    originals: dict[str, tuple[Any, ...]],
    member_stations: int,
    policy: QualityPolicy,
    metric: Callable[[str, float, float, str, float, str | None, str], None],
    prefix: str,
) -> None:
    lookup = {e.source_id: e for e in model.elements}
    material = {m.id: m for m in model.materials}
    if {m.entity_id for m in members} != set(lookup):
        raise BackendError("RESULT_MAPPING_INVALID", "Equal member coverage differs")
    for member in members:
        e = lookup[member.entity_id]
        section = e.section
        if not isinstance(section, (Frame2DSection, Truss2DSection)) or (
            member.kind != e.kind
            or member.analysis_id != e.analysis_id
            or member.axial_rigidity != material[section.material_id].E * section.A
            or member.bending_rigidity
            != (
                material[section.material_id].E * section.Iz
                if isinstance(section, Frame2DSection)
                else None
            )
            or member.releases_i != e.releases_i
            or member.releases_j != e.releases_j
        ):
            raise BackendError(
                "RESULT_MAPPING_INVALID", "Equal member formulation or rigidity differs"
            )
        local_k, local_f, effective_f, distributed = originals[member.entity_id]
        actual_stiffness = np.asarray(member.original_stiffness)
        scale = np.sqrt(np.abs(local_k.diagonal()))
        denom = np.maximum(np.outer(scale, scale), np.abs(local_k))
        error = float(
            np.max(np.abs(actual_stiffness - local_k) / np.maximum(denom, 1e-300), initial=0)
        )
        metric(
            prefix + "_member_original_stiffness",
            error,
            1,
            "relative",
            0,
            None,
            "independent uncondensed member quadrature",
        )
        for j, member_case in enumerate(member.cases):
            if len(member_case.samples) != member_stations:
                raise BackendError("RESULT_MAPPING_INVALID", "Equal requested samples are missing")
            for force_slots, unit, floor in (
                (
                    [0, 1, 3, 4] if member.kind == "frame2d" else list(range(4)),
                    "N",
                    policy.force_absolute,
                ),
                ([2, 5] if member.kind == "frame2d" else [], "N*m", policy.moment_absolute),
            ):
                for name, actual, target in (
                    ("consistent", member_case.consistent_loads, local_f[:, j]),
                    ("effective", member_case.effective_loads, effective_f[:, j]),
                ):
                    error = float(
                        np.max(
                            np.abs(np.asarray(actual)[force_slots] - target[force_slots]), initial=0
                        )
                    )
                    metric(
                        prefix + "_member_" + name + "_" + unit,
                        error,
                        float(np.max(np.abs(target[force_slots]), initial=0)),
                        unit,
                        floor,
                        member_case.case_id,
                        "independent integrated and released physical load",
                    )
            error = (
                float(
                    np.max(
                        np.abs(np.asarray(member_case.distributed) - distributed[:, j]), initial=0
                    )
                )
                * member.length
            )
            metric(
                prefix + "_member_distributed_load",
                error,
                float(np.max(np.abs(distributed[:, j]), initial=0)) * member.length,
                "N",
                policy.force_absolute,
                member_case.case_id,
                "source intensity integrated over member length",
            )
