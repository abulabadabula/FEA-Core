"""Replay committed material states and check augmented equilibrium/recovery without Newton iteration."""

from typing import Any

import numpy as np

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.material_static import MaterialStaticRaw, MaterialStaticQuality
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import check_cancel, dependency
from fea_backend.solvers.native.advanced3d.inelastic_model import InelasticAssembly
from fea_backend.solvers.native.advanced3d.nonlinear import reaction_record


def verify_material_static(model: AnalysisModel, raw: MaterialStaticRaw,
                           *, cancelled: Any = None) -> MaterialStaticQuality:
    raw = MaterialStaticRaw.model_validate(raw.model_dump(mode="json"))
    settings = raw.settings
    def refuse(message: str) -> None:
        raise BackendError("MATERIAL_STATIC_QUALITY_FAILED", message)
    if raw.dependency_hash != dependency(model, settings):
        refuse("Material path dependency differs")
    system = InelasticAssembly(model, settings.constitutive)
    assert model.spatial_reduction is not None
    P, physical_P = system.load(settings.case_id), system.physical_load(settings.case_id)
    gravity = system.load(settings.preload_case_id) if settings.preload_case_id else np.zeros(system.size)
    physical_gravity = system.physical_load(settings.preload_case_id) if settings.preload_case_id else np.zeros(system.nphysical)
    control_index = next((e.index for e in model.dof_map.entries
        if e.node_id == settings.control_node and e.dof == settings.control_dof), None)
    if settings.control == "displacement" and control_index is None:
        refuse("Missing displacement-control source DOF")
    committed = system.initial
    errors, cursor = [], 0
    for sample in raw.samples:
        check_cancel(cancelled)
        physical = np.asarray(sample.displacements)
        if physical.shape != (system.nphysical,):
            refuse("Physical displacement shape differs")
        q = np.r_[physical[list(model.spatial_reduction.representatives)], sample.internal_coordinates]
        if q.shape != (system.size,) or not np.allclose(system.T @ q, physical, rtol=0,
            atol=settings.newton.displacement_tolerance * max(float(np.max(np.abs(physical))), 1e-12)):
            refuse("Displacement violates frozen constraints")
        force, _, trial, observations = system.trial(q, committed)
        for previous, current, observation in zip(committed.layers, trial.layers,
                (o for o in observations if o["kind"] == "layer"), strict=True):
            plastic_increment = np.asarray(current.plastic_strain) - np.asarray(previous.plastic_strain)
            sx, sy, txy = observation["stress"]
            stress = np.array([sx, sy, 0.0, txy, 0.0, 0.0])
            work = float(stress @ plastic_increment)
            roundoff = 64 * np.finfo(float).eps * max(float(np.linalg.norm(stress) * np.linalg.norm(plastic_increment)), 1.0)
            if current.equivalent_plastic_strain < previous.equivalent_plastic_strain or work < -roundoff:
                refuse("Committed J2 layer has decreasing accumulation or negative plastic work")
        fixed = sample.target * gravity if sample.phase == "preload" else gravity
        external = fixed + sample.load_factor * P
        residual = float(np.linalg.norm(external - force) / max(np.linalg.norm(external), np.linalg.norm(force), 1.0))
        if not np.isfinite(residual) or residual > settings.newton.force_tolerance or sample.residual > settings.newton.force_tolerance:
            refuse("Augmented equilibrium failed")
        if ((sample.phase == "preload" and sample.load_factor != 0)
                or (sample.phase == "path" and settings.control == "load" and sample.load_factor != sample.target)):
            refuse("Applied load factor differs from path schedule")
        measured = float(physical[control_index]) if control_index is not None else None
        if ((measured is None) != (sample.control_displacement is None)
                or (measured is not None and not np.isclose(sample.control_displacement, measured,
                    rtol=0, atol=settings.newton.displacement_tolerance * max(abs(measured), 1e-12)))):
            refuse("Recorded control displacement differs")
        if settings.control == "displacement" and sample.phase == "path" and abs(measured - sample.target) > settings.newton.displacement_tolerance * max(abs(sample.target), 1.0):
            refuse("Displacement-control target failed")
        actual_observations = [o.model_dump(mode="json") for o in sample.constitutive]
        if len(actual_observations) != len(observations):
            refuse("Material observation count differs")
        for actual, expected in zip(actual_observations, observations, strict=True):
            if set(actual) != set(expected):
                refuse("Material observation fields differ")
            for key, wanted in expected.items():
                value = actual[key]
                if isinstance(wanted, (int, float, list, tuple)):
                    if not np.allclose(np.asarray(value), np.asarray(wanted),
                        rtol=min(settings.newton.force_tolerance, 1e-9), atol=1e-12):
                        refuse(f"Committed material {key} differs")
                elif value != wanted:
                    refuse("Material identity/basis differs")
        expected_reactions = reaction_record(model, system.physical_force(q, observations)
            - (sample.target * physical_gravity if sample.phase == "preload" else physical_gravity)
            - sample.load_factor * physical_P)
        for key, wanted in expected_reactions.items():
            if not np.allclose(np.asarray(getattr(sample, key)), np.asarray(wanted),
                rtol=min(settings.newton.force_tolerance, 1e-9), atol=1e-10):
                refuse("Source support/MPC/base action recovery differs")
        group = []
        while cursor < len(raw.iterations) and raw.iterations[cursor].step == sample.step:
            group.append(raw.iterations[cursor]); cursor += 1
        if (not group or len(group) > settings.newton.max_iterations
                or any(r.iteration != i for i, r in enumerate(group))
                or group[-1].displacement_change is None
                or group[-1].displacement_change > settings.newton.displacement_tolerance
                or group[-1].residual > settings.newton.force_tolerance
                or group[-1].accepted_fraction is not None
                or any(r.accepted_fraction is None or r.accepted_fraction not in {
                    0.5 ** k for k in range(settings.line_search_reductions)} for r in group[:-1])):
            refuse("Load step lacks committed dual convergence/line-search history")
        if sample.phase == "path" and settings.control == "displacement" and abs(group[-1].control_error) > settings.newton.displacement_tolerance * max(abs(sample.target), 1.0):
            refuse("Final recorded control residual failed")
        committed = trial
        errors.append(residual)
    if cursor != len(raw.iterations):
        refuse("Unexpected iteration history steps")
    check_cancel(cancelled)
    return MaterialStaticQuality(sample_residuals=tuple(errors))
