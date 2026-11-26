"""Positive translational lumps; exact rigid-segment kinetic energy before MPC."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy.sparse import coo_matrix

from fea_backend.domain.advanced3d import MassContribution, MassDefinition
from fea_backend.domain.compilation import CompiledElement
from fea_backend.domain.contracts import AnalysisModel
from fea_backend.domain.models import Frame2DSection, Frame3DSection, SurfaceSection, Truss2DSection
from fea_backend.errors import BackendError
from fea_backend.preprocessing.shell_geometry import surface_geometry
from fea_backend.solvers.native.advanced3d.common import dependency
from fea_backend.solvers.native.elements import Array
from fea_backend.solvers.native.modal.matrices import is_planar
from fea_backend.solvers.native.shell.isoparametric import quadrature, shape


@dataclass(frozen=True)
class MassAssembly:
    matrix: Any
    contributions: tuple[MassContribution, ...]
    input_hash: str


def assemble_mass(model: AnalysisModel, definition: MassDefinition) -> MassAssembly:
    return _assemble_mass(model, definition)


def _assemble_mass(
    model: AnalysisModel,
    definition: MassDefinition,
    *,
    root: Callable[[list[int], Array], None] | None = None,
    recorded: Callable[[MassContribution], None] | None = None,
) -> MassAssembly:
    entries = model.dof_map.entries
    nodes = {n.analysis_id: n for n in model.nodes}
    source_nodes = {n.source_id: n for n in model.nodes}
    elements = {e.analysis_id: e for e in model.elements}
    materials = {m.id: m for m in model.materials}
    rows: list[int] = []
    cols: list[int] = []
    data: list[float] = []
    reports: list[MassContribution] = []

    def add(indices: list[int], block: Array) -> None:
        rows.extend(np.repeat(indices, len(indices)).tolist())
        cols.extend(np.tile(indices, len(indices)).tolist())
        data.extend(block.ravel().tolist())

    def lump(node_id: str, mass: float) -> None:
        node = nodes[node_id]
        active = [i for i in node.dof_indices if entries[i].dof.startswith("U")]
        if not active:
            raise BackendError("MASS_NODE_UNSUPPORTED", "Mass requires physical translation DOFs")
        add(active, mass * np.eye(len(active)))
        if root is not None:
            root(active, np.sqrt(mass) * np.eye(len(active)))

    def record(source: str, target: str, origin: Any, mass: float, distribution: Any) -> None:
        reports.append(
            MassContribution(
                source_id=source,
                target_id=target,
                origin=origin,
                mass_kg=mass,
                distribution=distribution,
            )
        )
        if recorded is not None:
            recorded(reports[-1])

    def line(e: CompiledElement, density: float, source: str, origin: Any) -> None:
        mass = density * e.measure
        for ni in e.node_indices:
            lump(model.nodes[ni].analysis_id, mass / 2)
        record(source, e.source_id, origin, mass, "elastic_end_lumps")
        geometry = e.rigid_ends
        if geometry is None:
            return
        for side in (0, 1):
            a, b = (
                np.asarray(geometry.centroid_coordinates[side]),
                np.asarray(geometry.face_coordinates[side]),
            )
            length = float(np.linalg.norm(b - a))
            if length == 0:
                continue
            node = source_nodes[geometry.physical_node_ids[side]]
            if tuple(entries[i].dof for i in node.dof_indices) != (
                "UX",
                "UY",
                "UZ",
                "RX",
                "RY",
                "RZ",
            ):
                raise BackendError(
                    "MASS_RIGID_NODE_UNSUPPORTED", "Rigid line requires six physical DOFs"
                )
            matrix = np.zeros((6, 6))
            # Two-point Gauss exactly integrates B(r).T B(r), including offsets.
            for xi in (-1 / np.sqrt(3), 1 / np.sqrt(3)):
                r = (a + b) / 2 + xi * (b - a) / 2 - np.asarray(node.coordinates)
                x, y, z = r
                skew = np.array([[0, -z, y], [z, 0, -x], [-y, x, 0]])
                B = np.column_stack((np.eye(3), -skew))
                matrix += density * length / 2 * B.T @ B
                if root is not None:
                    root(list(node.dof_indices), np.sqrt(density * length / 2) * B.T)
            add(list(node.dof_indices), matrix)
            record(source, node.source_id, origin, density * length, "rigid_line")

    def surface(e: CompiledElement, density: float, source: str, origin: Any) -> None:
        points = tuple(model.nodes[i].coordinates for i in e.node_indices)
        if is_planar(model):
            xy = tuple(p[:2] for p in points)
        else:
            _, _, xy = surface_geometry(points, e.formulation, model.settings.shell_policy)
        local = np.asarray(xy)
        masses = np.zeros(len(points))
        for x, y, w in quadrature(len(points)):
            N, D = shape(len(points), x, y)
            masses += density * N * np.linalg.det(D.T @ local) * w
        if np.any(masses < 0) or not np.isfinite(masses).all():
            raise BackendError("MASS_INVALID", "Nonpositive surface mass integration")
        for ni, value in zip(e.node_indices, masses, strict=True):
            lump(model.nodes[ni].analysis_id, float(value))
        record(source, e.source_id, origin, float(sum(masses)), "surface_shape_lumps")

    if definition.element_self_mass:
        for e in model.elements:
            section = e.section
            material = materials[section.material_id]
            if material.mass_density is None:
                raise BackendError(
                    "MASS_DENSITY_REQUIRED", "Explicit density required", e.source_id
                )
            if isinstance(section, (Frame2DSection, Truss2DSection, Frame3DSection)):
                line(e, material.mass_density * section.A, e.source_id, "density")
            elif isinstance(section, SurfaceSection):
                surface(e, material.mass_density * section.thickness, e.source_id, "density")
            else:
                raise BackendError("MASS_ELEMENT_UNSUPPORTED", "Unsupported mass element")
    for item in definition.nodal:
        node = source_nodes.get(item.node_id)
        if node is None or node.generated_for_member is not None:
            raise BackendError(
                "MASS_NODE_UNKNOWN", "Mass must target an existing physical node", item.node_id
            )
        lump(node.analysis_id, item.mass_kg)
        record(item.node_id, item.node_id, "nodal", item.mass_kg, "nodal_translation")
    patterns = {p.id: p for p in model.patterns}
    for selection in definition.load_patterns:
        pattern = patterns.get(selection.pattern_id)
        if pattern is None:
            raise BackendError("MASS_PATTERN_UNKNOWN", "Unknown mass source pattern")
        if definition.element_self_mass and pattern.self_weight_multiplier != 0:
            raise BackendError(
                "MASS_DOUBLE_SELF_WEIGHT", "Density and selected self-weight duplicate mass"
            )
        assert definition.projection is not None and definition.gravity_m_s2 is not None
        direction = np.asarray(definition.projection)
        for load in model.loads:
            if load.pattern_id != selection.pattern_id or load.rigid_zone_parent is not None:
                continue
            if load.kind == "nodal":
                force = np.zeros(3)
                for index, value in load.nodal_values:
                    dof = entries[index].dof
                    if dof.startswith("R") and value != 0:
                        raise BackendError(
                            "MASS_MOMENT_UNSUPPORTED", "Nodal moments cannot define a point mass"
                        )
                    if dof.startswith("U"):
                        force[("UX", "UY", "UZ").index(dof)] = value
            else:
                e = elements[load.target_analysis_id]
                force = np.asarray(load.values)
                if load.coordinate_system == "local":
                    force = np.asarray(e.local_axes).T @ force
            density = float(force @ direction) * selection.factor / definition.gravity_m_s2
            if density < -1e-12 * max(
                float(np.linalg.norm(force)) * selection.factor / definition.gravity_m_s2, 1e-300
            ):
                raise BackendError(
                    "MASS_NEGATIVE_PROJECTION",
                    "Load projects against the declared mass direction",
                    load.source_id,
                )
            density = max(0.0, density)
            if load.kind == "nodal":
                lump(load.target_analysis_id, density)
                record(
                    load.source_id,
                    nodes[load.target_analysis_id].source_id,
                    "load",
                    density,
                    "nodal_translation",
                )
            elif load.kind == "uniform_frame":
                line(e, density, load.source_id, "load")
            elif load.kind == "surface_traction":
                surface(e, density, load.source_id, "load")
            elif load.kind == "body_force" and is_planar(model):
                if not isinstance(e.section, SurfaceSection):
                    raise BackendError(
                        "MASS_ELEMENT_UNSUPPORTED", "Body mass requires a plane area"
                    )
                surface(e, density * e.section.thickness, load.source_id, "load")
            else:
                raise BackendError("MASS_LOAD_UNSUPPORTED", "Unverified mass load type")
    M = coo_matrix((data, (rows, cols)), shape=(len(entries), len(entries))).tocsr()
    M.sum_duplicates()
    M.eliminate_zeros()
    M.sort_indices()
    if not np.isfinite(M.data).all() or M.nnz == 0:
        raise BackendError("MASS_EMPTY_OR_NONFINITE", "No positive represented mass")
    return MassAssembly(M, tuple(reports), dependency(model, definition))
