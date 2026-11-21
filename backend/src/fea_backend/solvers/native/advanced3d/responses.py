"""Signed response channels assembled BEFORE spectral scalar peak combination."""

import json

import numpy as np

from fea_backend.domain.advanced3d import ResponseChannel
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import CanonicalModel
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import constraint_actions
from fea_backend.solvers.native.elements import Array
from fea_backend.solvers.native.shell import formulations
from fea_backend.solvers.native.shell.kernel import assemble


def responses(
    model: AnalysisModel,
    displacement: Array,
    residual: Array,
    *,
    beam_actions: dict[str, Array] | None = None,
) -> tuple[tuple[ResponseChannel, ...], Array]:
    """Columns are signed states/modes. Forces are elastic end actions unless supplied."""
    channels: list[ResponseChannel] = []
    values: list[Array] = []

    def add(
        entity: str,
        field: str,
        component: str,
        unit: str,
        value: Array,
        analysis_entity_id: str | None = None,
    ) -> None:
        if (len(values) + 1) * displacement.shape[1] > 2_000_000:
            raise BackendError("ADVANCED_RESPONSE_BUDGET", "Response channel/mode budget exceeded")
        channels.append(
            ResponseChannel(
                entity_id=entity,
                field=field,
                component=component,
                unit=unit,
                analysis_entity_id=analysis_entity_id,
            )
        )
        values.append(value)

    for entry in model.dof_map.entries:
        add(
            entry.node_id,
            "nodal_displacement",
            entry.dof,
            "m" if entry.dof.startswith("U") else "rad",
            displacement[entry.index],
        )
    support, constraint = constraint_actions(model, residual)
    for entry in model.dof_map.entries:
        unit = "N" if entry.dof.startswith("U") else "N*m"
        add(entry.node_id, "support_action", entry.dof, unit, support[entry.index])
        add(entry.node_id, "constraint_action", entry.dof, unit, constraint[entry.index])
    # Resultants must be formed for each signed mode; never sum support peaks.
    wrench = np.zeros((6, displacement.shape[1]))
    lookup: dict[tuple[str, str], int] = {
        (e.node_id, e.dof): e.index for e in model.dof_map.entries
    }
    for node in model.nodes:
        v = np.zeros_like(wrench)
        for j, d in enumerate(("UX", "UY", "UZ", "RX", "RY", "RZ")):
            if (node.source_id, d) in lookup:
                v[j] = support[lookup[node.source_id, d]]
        wrench[:3] += v[:3]
        wrench[3:] += v[3:] + np.cross(np.asarray(node.coordinates), v[:3].T).T
    for j, c in enumerate(("FX", "FY", "FZ", "MX", "MY", "MZ")):
        add("global-origin", "support_resultant", c, "N" if j < 3 else "N*m", wrench[j])
    _, _, _, shells, beams = assemble(model, None, False)
    for item in beams:
        e = item.segment.parent
        if beam_actions is None:
            joint = item.transform @ displacement[list(item.indices)]
            local = item.condensation.recover(joint, np.zeros_like(joint))
            actions = item.condensation.original @ local
        else:
            actions = beam_actions[e.analysis_id]
        for j in range(12):
            add(
                e.source_id,
                "member_generalized_end_action",
                f"{'I' if j < 6 else 'J'}:{('FX', 'FY', 'FZ', 'MX', 'MY', 'MZ')[j % 6]}",
                "N" if j % 6 < 3 else "N*m",
                actions[j],
                e.analysis_id,
            )
    for shell_item in shells:
        e, data = shell_item.element, shell_item.constitutive
        local = shell_item.transform @ displacement[list(e.dof_indices)]
        actions = data.stiffness @ local
        for j in range(actions.shape[0]):
            add(
                e.source_id,
                "surface_elastic_end_action",
                f"{j // 6}:{('FX', 'FY', 'FZ', 'MX', 'MY', 'MZ')[j % 6]}",
                "N" if j % 6 < 3 else "N*m",
                actions[j],
                e.analysis_id,
            )
        for p, (x, y, _) in enumerate(formulations.samples(data)):
            _, Bm, Bb, _ = formulations.operators(data, x, y)
            for field, unit, block, components in (
                ("surface_membrane", "N/m", data.membrane @ Bm @ local, ("NXX", "NYY", "NXY")),
                ("surface_bending", "N", data.bending @ Bb @ local, ("MXX", "MYY", "MXY")),
                (
                    "surface_shear",
                    "N/m",
                    formulations.shear_recovery(data, x, y) @ local,
                    ("QX", "QY"),
                ),
            ):
                for j, component in enumerate(components):
                    add(e.source_id, field, f"{p}:{component}", unit, block[j], e.analysis_id)
    source = CanonicalModel.model_validate(json.loads(model.canonical_snapshot)["model"])
    if source.building is not None:
        previous = source.building.base_elevation
        for story in source.building.stories:
            for pair in story.drift_pairs:
                for d in ("UX", "UY"):
                    drift = (
                        displacement[lookup[pair.top_node_id, d]]
                        - displacement[lookup[pair.bottom_node_id, d]]
                    )
                    add(story.id, "story_monitor_drift", f"{pair.id}:{d}", "m", drift)
                    add(
                        story.id,
                        "story_monitor_drift_ratio",
                        f"{pair.id}:{d}",
                        "1",
                        drift / (story.elevation - previous),
                    )
            previous = story.elevation
    return tuple(channels), np.asarray(values)
