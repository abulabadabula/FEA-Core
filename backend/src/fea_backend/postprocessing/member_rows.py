"""Shared member rows and polynomial control stations for all verified static adapters."""

from collections.abc import Callable
from typing import Any

import numpy as np

from fea_backend.postprocessing.recovery import MemberView, recover, stations


def append_member_rows(
    views: tuple[MemberView, ...], requested: set[str], append: Callable[..., Any]
) -> None:
    grids: dict[str, set[float]] = {}
    for member in views:
        grids.setdefault(member.child_id, set()).update(stations(member))
    if {"member_force", "member_displacement"} & requested:
        for member in views:
            for x in sorted(grids[member.child_id]):
                value = recover(member, x)
                force_mask = (True, member.beam, not member.planar)
                moment_mask = (not member.planar, not member.planar, member.beam)
                rotation_mask = (
                    not member.planar
                    and not ("RX" in member.release_i and "RX" in member.release_j),
                    not member.planar,
                    member.beam,
                )
                specs = []
                if "member_force" in requested:
                    specs += [
                        ("member_force", "N", ("N", "Vy", "Vz"), value.force, force_mask),
                        ("member_moment", "N*m", ("T", "My", "Mz"), value.moment, moment_mask),
                        (
                            "member_axial_stress",
                            "Pa",
                            ("sigma_x_axial",),
                            np.array([value.force[0] / member.area]),
                            (True,),
                        ),
                    ]
                if "member_displacement" in requested:
                    specs += [
                        (
                            "member_displacement",
                            "m",
                            ("dx", "dy", "dz"),
                            value.translation,
                            (True, True, not member.planar),
                        ),
                        (
                            "member_rotation",
                            "rad",
                            ("rx", "ry", "rz"),
                            value.rotation,
                            rotation_mask,
                        ),
                    ]
                for name, unit, names, values, mask in specs:
                    append(
                        field=name,
                        unit=unit,
                        location="member_station",
                        coordinate_system="local",
                        entity_id=member.entity_id,
                        analysis_entity_id=member.analysis_id,
                        subelement_id=member.child_id,
                        case_id=member.case_id,
                        component_names=names,
                        components=tuple(
                            float(v) if ok else None for v, ok in zip(values, mask, strict=True)
                        ),
                        station=member.start + x,
                        side="right" if x == 0 else "left" if x == member.length else "interior",
                        coordinates=tuple(
                            np.asarray(member.origin) + x * np.asarray(member.axes[0])
                        ),
                        local_axes=member.axes,
                    )
