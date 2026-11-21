"""Small, explicit canonical examples for effective elastic/Timoshenko acceptance."""

from typing import Any

from fea_backend.solvers.native.connected3d.verification import (
    floor_benchmark,
    rigid_benchmark,
    wall_benchmark,
)
from fea_backend.solvers.native.frame3d.verification import benchmark_model
from fea_backend.solvers.native.shell.verification import surface_benchmark


def benchmark(mode: str) -> dict[str, Any]:
    if mode == "floor":
        v = floor_benchmark()
    elif mode == "wall":
        v = wall_benchmark()
        v["elements"][0]["stiffness_modifiers"] = dict(
            basis="explicit cracked wall assumption",
            membrane_x=0.5,
            membrane_y=0.7,
            membrane_xy=0.4,
            bending_x=0.6,
            bending_y=0.8,
            bending_xy=0.5,
            shear_xz=0.8,
            shear_yz=0.9,
        )
    elif mode in {"Membrane", "Plate-Thin", "Shell-Thin", "Shell-Thick"}:
        v = surface_benchmark(mode)
        v["load_patterns"][0]["id"] = "pattern:1"
        v["load_cases"][0].update(id="case:1", patterns=[dict(pattern_id="pattern:1", factor=1)])
        for load in v["loads"]:
            load["pattern_id"] = "pattern:1"
        m: dict[str, Any] = dict(basis="explicit half stiffness analytical benchmark")
        if mode != "Plate-Thin":
            m.update(membrane_x=0.5, membrane_y=0.5, membrane_xy=0.5)
        if mode != "Membrane":
            m.update(bending_x=0.5, bending_y=0.5, bending_xy=0.5)
        if mode == "Shell-Thick":
            m.update(shear_xz=0.5, shear_yz=0.5)
        v["elements"][0]["stiffness_modifiers"] = m
    else:
        v = (
            rigid_benchmark(distributed=mode == "rigid-uniform")
            if mode.startswith("rigid")
            else benchmark_model()
        )
        if mode == "uniform":
            v["loads"] = [
                dict(
                    id="q",
                    kind="uniform_frame",
                    pattern_id="pattern:1",
                    target_id="member:1",
                    coordinate_system="global",
                    value=[0, -1000, 0],
                )
            ]
    for section in v["sections"]:
        if section["kind"] == "frame3d":
            section.update(Ay=2e-5, Az=3e-5, shear_area_basis="effective_includes_shear_correction")
    for element in v["elements"]:
        if element["kind"] == "frame3d":
            element["formulation"] = "timoshenko"
            if mode == "modified":
                element["stiffness_modifiers"] = dict(
                    basis="explicit cracked beam assumption",
                    axial=0.7,
                    torsion=0.2,
                    bending_y=0.4,
                    bending_z=0.35,
                    shear_y=0.5,
                    shear_z=0.6,
                )
    return v
