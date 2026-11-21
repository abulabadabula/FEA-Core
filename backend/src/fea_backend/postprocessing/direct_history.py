"""Streaming committed-state replay; shares constitutive helpers, not an independent scientific oracle."""

from typing import Any

import numpy as np

from fea_backend.domain.direct_history import DirectHistoryRaw, DirectHistorySample, DirectHistoryQuality
from fea_backend.domain.serialization import contract_hash
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import check_cancel, dependency
from fea_backend.solvers.native.advanced3d.inelastic_model import InelasticAssembly
from fea_backend.solvers.native.advanced3d.mass import assemble_mass
from fea_backend.solvers.native.advanced3d.nonlinear import acceleration, reaction_record


class DirectHistoryReplay:
    def __init__(self, model, settings, cancelled: Any = None):
        self.model, self.settings, self.cancelled = model, settings, cancelled
        self.system = InelasticAssembly(model, settings.constitutive)
        self.mass = assemble_mass(model, settings.mass).matrix
        self.M = np.asarray(self.system.T.T @ self.mass @ self.system.T)
        self.influence = np.array([[float(e.dof == d) for d in ("UX", "UY", "UZ")]
                                   for e in model.dof_map.entries])
        self.B = np.asarray(self.system.T.T @ self.mass @ self.influence)
        self.times, self.ground = acceleration(settings.grid)
        self.committed = self.system.initial
        self.previous = None
        self.count, self.maximum = 0, 0.0
        self.sample_hashes, self.iterations = [], []
        self.extrema = {}

    def refuse(self, message):
        raise BackendError("DIRECT_HISTORY_QUALITY_FAILED", message)

    def __call__(self, step, q, velocity, acceleration_value, observations, reported_error, iterations):
        check_cancel(self.cancelled)
        if step != self.count or step > self.settings.grid.steps:
            self.refuse("Committed internal time steps differ")
        q, velocity, a = (np.asarray(v) for v in (q, velocity, acceleration_value))
        if any(v.shape != (self.system.size,) or not np.isfinite(v).all() for v in (q, velocity, a)):
            self.refuse("Committed augmented state is invalid")
        force, tangent, trial, wanted = self.system.trial(q, self.committed)
        if len(observations) != len(wanted):
            self.refuse("Committed hinge observation count differs")
        for actual, expected in zip(observations, wanted, strict=True):
            if actual.keys() != expected.keys():
                self.refuse("Committed hinge observation fields differ")
            for key, value in expected.items():
                if isinstance(value, (int, float)):
                    if not np.isclose(actual[key], value, rtol=1e-12, atol=1e-14):
                        self.refuse("Committed hinge constitutive replay differs")
                elif actual[key] != value:
                    self.refuse("Committed hinge identity differs")
        applied = -self.B @ self.ground[step]
        inertia = self.M @ a
        damping = self.settings.damping_mass_per_s * (self.M @ velocity)
        residual = float(np.linalg.norm(applied - force - inertia - damping)
            / max(np.linalg.norm(applied), np.linalg.norm(force), np.linalg.norm(inertia), 1.0))
        if not np.isfinite(residual) or residual > self.settings.newton.force_tolerance:
            self.refuse("Committed dynamic equilibrium failed")
        if self.previous is None:
            if np.any(q) or np.any(velocity) or iterations != 0:
                self.refuse("Initial displacement/velocity/material policy differs")
            values, vectors = np.linalg.eigh(self.M)
            active = values > max(float(values[-1]), 1e-300) * len(values) * 32 * np.finfo(float).eps
            null = vectors[:, ~active]
            compatibility = null.T @ tangent @ a
            scale = max(float(np.linalg.norm(tangent @ a)), 1.0)
            if np.linalg.norm(compatibility) > self.settings.newton.force_tolerance * scale:
                self.refuse("Initial massless acceleration compatibility failed")
        else:
            old_q, old_v, old_a = self.previous
            dt = self.settings.grid.dt
            for left, right, state_scale in (
                (q - old_q, dt * old_v + dt * dt / 4 * (old_a + a),
                 max(float(np.linalg.norm(q)), float(np.linalg.norm(old_q)))),
                (velocity - old_v, dt / 2 * (old_a + a),
                 max(float(np.linalg.norm(velocity)), float(np.linalg.norm(old_v)))),
            ):
                allowance = 128 * np.finfo(float).eps * max(float(np.linalg.norm(left)), float(np.linalg.norm(right)),
                    state_scale, 1e-12)
                if np.linalg.norm(left - right) > allowance:
                    self.refuse("Committed state violates fixed-step Newmark kinematics")
            if not 1 <= iterations <= self.settings.newton.max_iterations or not np.isfinite(reported_error) or reported_error > self.settings.newton.force_tolerance:
                self.refuse("Committed Newton diagnostics differ")
            self.iterations.append(iterations)
            self.maximum = max(self.maximum, residual)
        fields = dict(displacements=self.system.T @ q, velocities=self.system.T @ velocity,
            relative_accelerations=self.system.T @ a)
        fields["absolute_accelerations"] = fields["relative_accelerations"] + self.influence @ self.ground[step]
        for name, values in fields.items():
            if name not in self.extrema:
                self.extrema[name] = dict(minima=values.copy(), maxima=values.copy(),
                    minimum_internal_steps=np.full(len(values), step, dtype=int),
                    maximum_internal_steps=np.full(len(values), step, dtype=int))
            else:
                limits = self.extrema[name]
                limits["minimum_internal_steps"][values < limits["minima"]] = step
                limits["maximum_internal_steps"][values > limits["maxima"]] = step
                np.minimum(limits["minima"], values, out=limits["minima"])
                np.maximum(limits["maxima"], values, out=limits["maxima"])
        if step % self.settings.grid.output_stride == 0 or step == self.settings.grid.steps:
            reactions = reaction_record(self.model, self.system.physical_force(q, wanted)
                + self.mass @ fields["absolute_accelerations"]
                + self.settings.damping_mass_per_s * self.mass @ fields["velocities"])
            sample = DirectHistorySample(step=step, time=float(self.times[step]), constitutive=observations,
                **{k: v.tolist() for k, v in fields.items()}, **reactions)
            self.sample_hashes.append(contract_hash(sample))
        self.committed = trial
        self.previous = tuple(v.copy() for v in (q, velocity, a))
        self.count += 1

    def finish(self, raw: DirectHistoryRaw) -> DirectHistoryQuality:
        check_cancel(self.cancelled)
        if (self.count != self.settings.grid.steps + 1 or raw.settings != self.settings
                or raw.dependency_hash != dependency(self.model, self.settings)
                or self.iterations != list(raw.step_iterations)
                or not np.isclose(raw.max_residual, self.maximum, rtol=1e-8, atol=1e-14)
                or self.sample_hashes != [contract_hash(s) for s in raw.samples]):
            self.refuse("Direct history receipt differs from observed committed states")
        for name, expected in self.extrema.items():
            actual = raw.displacement_extrema if name == "displacements" else getattr(raw.internal_step_extrema, name)
            for key, values in expected.items():
                if not np.array_equal(np.asarray(getattr(actual, key)), values):
                    self.refuse("Full internal-step extrema differ from committed states")
            for key in ("minimum", "maximum"):
                if not np.array_equal(np.asarray(getattr(actual, key + "_internal_times")),
                    self.times[expected[key + "_internal_steps"]]):
                    self.refuse("Exact peak internal time differs")
        return DirectHistoryQuality(committed_steps=self.count, maximum_dynamic_residual=self.maximum)
