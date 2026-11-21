"""MPC-reduced elastic assembly with series end hinges and integrated J2 shell layers."""

from dataclasses import dataclass
from typing import Any

import numpy as np

from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.inelastic3d import InelasticModel
from fea_backend.errors import BackendError
from fea_backend.solvers.native.advanced3d.common import projection
from fea_backend.solvers.native.advanced3d.materials import (
    HingeState,
    J2State,
    hinge_trial,
    plane_stress_trial,
)
from fea_backend.solvers.native.elements import Array
from fea_backend.solvers.native.shell import formulations
from fea_backend.solvers.native.shell.kernel import assemble


@dataclass(frozen=True)
class TrialState:
    hinges: tuple[HingeState, ...]
    layers: tuple[J2State, ...]


class InelasticAssembly:
    def __init__(self, model: AnalysisModel, definition: InelasticModel) -> None:
        self.model, self.definition = model, definition
        T = projection(model, definition.max_dofs).toarray()
        self.nphysical, self.nfree = T.shape
        self.size = self.nfree + len(definition.hinges)
        if self.size > definition.max_dofs:
            raise BackendError("INELASTIC_RESOURCE_LIMIT", "Augmented DOF budget exceeded")
        self.T = np.pad(T, ((0, 0), (0, len(definition.hinges))))
        assert model.spatial_reduction is not None
        length = model.spatial_reduction.rotation_length_scale
        self.coordinate_scale = np.array(
            [
                length if model.dof_map.entries[i].dof.startswith("R") else 1.0
                for i in model.spatial_reduction.representatives
            ]
            + [length] * len(definition.hinges)
        )
        K, _, _, shells, beams = assemble(model, None, False)
        self.physical_elastic = K
        self.elastic = np.zeros((self.size, self.size))
        self.elastic[: self.nfree, : self.nfree] = T.T @ K @ T
        self.hinges: list[Any] = []
        self.beams = beams
        self.layer_items: list[Any] = []
        self.point_physical: list[Any] = []
        self.point_locations: list[dict[str, Any]] = []
        self.replaced_beams: dict[str, Any] = {}
        for hinge in definition.hinges:
            if not any(b.segment.parent.source_id == hinge.element_id for b in beams):
                raise BackendError(
                    "HINGE_ELEMENT_UNKNOWN", "Hinge requires an existing frame", hinge.element_id
                )
            if sum(b.segment.parent.source_id == hinge.element_id for b in beams) != 1:
                raise BackendError(
                    "HINGE_SEGMENTATION_UNSUPPORTED",
                    "A series hinge currently requires one unsegmented source member",
                    hinge.element_id,
                )
        for beam in beams:
            e = beam.segment.parent
            assigned = [
                (i, h) for i, h in enumerate(definition.hinges) if h.element_id == e.source_id
            ]
            if not assigned:
                continue
            if (e.formulation != "euler_bernoulli" or e.releases_i or e.releases_j
                    or e.rigid_ends is not None or e.stiffness_modifiers is not None):
                raise BackendError(
                    "HINGE_FORMULATION_UNSUPPORTED", "Series hinges require unreleased EB frames without end regions/modifiers"
                )
            original = beam.transform @ self.T[list(beam.indices)]
            modified = original.copy()
            for i, h in assigned:
                slot = (0 if h.end == "I" else 6) + (4 if h.axis == "RY" else 5)
                internal = self.nfree + i
                modified[slot] = 0
                modified[slot, internal] = 1
                relative = original[slot].copy()
                relative[internal] -= 1
                self.hinges.append((i, h, relative))
            ke = beam.condensation.original
            self.elastic += modified.T @ ke @ modified - original.T @ ke @ original
            self.replaced_beams[e.analysis_id] = original, modified
        self.points: list[Any] = []
        expected_points = 4 * sum(
            layer.points for assignment in definition.shells for layer in assignment.layers
        )
        if expected_points > 6000:
            raise BackendError(
                "INELASTIC_RESOURCE_LIMIT", "Layer integration-point budget exceeded"
            )
        for assignment in definition.shells:
            matches = [s for s in shells if s.element.source_id == assignment.element_id]
            if len(matches) > 1:
                raise BackendError("LAYERED_SHELL_SEGMENTATION_UNSUPPORTED",
                    "Layer assignment requires one original unsegmented Q4 shell", assignment.element_id)
            item = matches[0] if matches else None
            if item is None:
                raise BackendError(
                    "LAYERED_SHELL_UNKNOWN", "Layered section requires existing shell"
                )
            e, data = item.element, item.constitutive
            if (
                e.formulation != "Shell-Thick"
                or len(e.node_indices) != 4
                or e.stiffness_modifiers is not None
            ):
                raise BackendError(
                    "LAYERED_SHELL_UNSUPPORTED", "Only unmodified Q4 MITC4 shell sections verified"
                )
            thickness = sum(layer.thickness for layer in assignment.layers)
            if not np.isclose(thickness, data.thickness, rtol=1e-10, atol=0):
                raise BackendError(
                    "LAYER_THICKNESS_MISMATCH",
                    "Layer thickness must equal physical shell thickness",
                )
            Bglobal = item.transform @ self.T[list(e.dof_indices)]
            self.elastic -= Bglobal.T @ data.stiffness @ Bglobal
            shear = sum(
                5 / 6 * layer.E / (2 * (1 + layer.nu)) * layer.thickness
                for layer in assignment.layers
            ) * np.eye(2)
            self.layer_items.append((item, shear))
            for gp, (x, y, w) in enumerate(formulations.samples(data)):
                _, Bm, Bb, Bs = formulations.operators(data, x, y)
                measure = formulations.integration_measure(data, x, y, w)
                self.elastic += (Bs @ Bglobal).T @ shear @ (Bs @ Bglobal) * measure
                bottom = -thickness / 2
                for layer_index, layer in enumerate(assignment.layers):
                    xi, weights = np.polynomial.legendre.leggauss(layer.points)
                    for through, (a, weight) in enumerate(zip(xi, weights, strict=True)):
                        z = bottom + layer.thickness * (a + 1) / 2
                        B = (Bm + z * Bb) @ Bglobal
                        self.points.append(
                            (
                                f"{e.source_id}:g{gp}:l{layer_index}:z{through}",
                                layer,
                                B,
                                measure * layer.thickness / 2 * weight,
                                z,
                            )
                        )
                        self.point_physical.append((e.dof_indices, item.transform, Bm + z * Bb))
                        self.point_locations.append(dict(
                            element_id=e.source_id, in_plane_point=gp, layer_index=layer_index,
                            thickness_point=through, natural_coordinates=[x, y],
                        ))
                    bottom += layer.thickness
        if len(self.points) > 6000:
            raise BackendError(
                "INELASTIC_RESOURCE_LIMIT", "Layer integration-point budget exceeded"
            )
        self.initial = TrialState(
            tuple(HingeState() for _ in definition.hinges), tuple(J2State() for _ in self.points)
        )

    def load(self, case: str) -> Array:
        if case not in {c.id for c in self.model.cases}:
            raise BackendError("INELASTIC_CASE_UNKNOWN", "Unknown frozen static load case", case)
        _, f, _, _, beams = assemble(self.model, (case,), False)
        reduced = np.asarray(self.T.T @ f[:, 0])
        for beam in beams:
            key = beam.segment.parent.analysis_id
            if key in self.replaced_beams:
                original, modified = self.replaced_beams[key]
                reduced += (modified - original).T @ beam.load[:, 0]
        return reduced

    def trial(
        self, q: Array, committed: TrialState
    ) -> tuple[Array, Array, TrialState, list[dict[str, Any]]]:
        force, tangent = self.elastic @ q, self.elastic.copy()
        hinges = list(committed.hinges)
        layers = []
        observations = []
        for i, h, b in self.hinges:
            rotation = float(b @ q)
            moment, k, state = hinge_trial(rotation, h, committed.hinges[i])
            hinges[i] = state
            force += b * moment
            tangent += k * np.outer(b, b)
            observations.append(
                dict(
                    id=h.id,
                    kind="hinge",
                    element_id=h.element_id,
                    end=h.end,
                    axis=h.axis,
                    constitutive="bilinear_kinematic_hardening/1",
                    rotation=rotation,
                    moment=moment,
                    plastic_rotation=state.plastic_rotation,
                    backstress=state.backstress,
                    accumulated_rotation=state.accumulated_rotation,
                )
            )
        for i, (name, material, B, weight, z) in enumerate(self.points):
            strain = B @ q
            stress, C, layer_state = plane_stress_trial(strain, material, committed.layers[i])
            layers.append(layer_state)
            force += B.T @ stress * weight
            tangent += B.T @ C @ B * weight
            observations.append(
                dict(
                    id=name,
                    kind="layer",
                    constitutive="plane_stress_j2_isotropic_hardening/1",
                    **self.point_locations[i],
                    stress_basis="shell_local_membrane_x_y_xy",
                    transverse_shear="elastic",
                    z=z,
                    strain=strain.tolist(),
                    stress=stress.tolist(),
                    plastic_strain=list(layer_state.plastic_strain),
                    plastic_strain_basis="xx_yy_zz_engineering_xy_yz_xz",
                    strain_zz=layer_state.strain_zz,
                    equivalent_plastic_strain=layer_state.equivalent_plastic_strain,
                )
            )
        return (
            force,
            (tangent + tangent.T) / 2,
            TrialState(tuple(hinges), tuple(layers)),
            observations,
        )

    def physical_load(self, case: str) -> Array:
        _, f, _, _, beams = assemble(self.model, (case,), False)
        result = f[:, 0].copy()
        for beam in beams:
            assigned = [
                h for h in self.definition.hinges if h.element_id == beam.segment.parent.source_id
            ]
            if assigned:
                local = beam.load[:, 0].copy()
                for h in assigned:
                    slot = (0 if h.end == "I" else 6) + (4 if h.axis == "RY" else 5)
                    local[slot] = 0
                result[list(beam.indices)] += beam.transform.T @ (local - beam.load[:, 0])
        return result

    def physical_force(self, q: Array, observations: list[dict[str, Any]]) -> Array:
        u = self.T @ q
        result = np.asarray(self.physical_elastic @ u)
        for beam in self.beams:
            assigned = [
                (i, h)
                for i, h in enumerate(self.definition.hinges)
                if h.element_id == beam.segment.parent.source_id
            ]
            if not assigned:
                continue
            local = beam.transform @ u[list(beam.indices)]
            original = beam.condensation.original @ local
            for i, h in assigned:
                slot = (0 if h.end == "I" else 6) + (4 if h.axis == "RY" else 5)
                local[slot] = q[self.nfree + i]
            changed = beam.condensation.original @ local
            for _, h in assigned:
                slot = (0 if h.end == "I" else 6) + (4 if h.axis == "RY" else 5)
                changed[slot] = next(p["moment"] for p in observations if p["id"] == h.id)
            result[list(beam.indices)] += beam.transform.T @ (changed - original)
        for item, shear in self.layer_items:
            e, data = item.element, item.constitutive
            d = item.transform @ u[list(e.dof_indices)]
            force = -data.stiffness @ d
            for x, y, w in formulations.samples(data):
                Bs = formulations.operators(data, x, y)[3]
                force += Bs.T @ shear @ Bs @ d * formulations.integration_measure(data, x, y, w)
            result[list(e.dof_indices)] += item.transform.T @ force
        layer_observations = [p for p in observations if p["kind"] == "layer"]
        for (_, _, _, weight, _), (indices, T, B), point in zip(
            self.points, self.point_physical, layer_observations, strict=True
        ):
            result[list(indices)] += T.T @ B.T @ np.asarray(point["stress"]) * weight
        return result
