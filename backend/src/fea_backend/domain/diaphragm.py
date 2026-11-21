"""Sparse XY diaphragm kinematics, preserving original physical DOFs and supports."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from fea_backend.domain.models import Contract, Identifier, Positive, Scalar, Vector


class AffineTerm(Contract):
    column: Annotated[int, Field(ge=0, strict=True)]
    coefficient: Scalar


class DiaphragmNode(Contract):
    node_id: Identifier
    ux_index: Annotated[int, Field(ge=0, strict=True)]
    uy_index: Annotated[int, Field(ge=0, strict=True)]
    delta_xy: tuple[Scalar, Scalar]


class DiaphragmGroup(Contract):
    constraint_id: Identifier
    plane: Literal["XY"] = "XY"
    reference_node_id: Identifier
    reference_coordinates: Vector
    reference_indices: tuple[int, int, int]
    nodes: tuple[DiaphragmNode, ...]
    support_indices: tuple[int, ...]
    length_scale: Positive
    slave_rotations: Literal["independent_original_dofs"] = "independent_original_dofs"


class DiaphragmEquation(Contract):
    constraint_id: Identifier
    dof: Literal["UX", "UY"]
    slave_index: Annotated[int, Field(ge=0, strict=True)]
    reference_index: Annotated[int, Field(ge=0, strict=True)]
    rotation_index: Annotated[int, Field(ge=0, strict=True)]
    rotation_coefficient: Scalar
    convention: Literal["u_slave-u_reference-arm*theta_reference=0"] = (
        "u_slave-u_reference-arm*theta_reference=0"
    )


class DiaphragmReduction(Contract):
    version: Literal["xy-diaphragm-reduction/1"] = "xy-diaphragm-reduction/1"
    application: Literal["offline_native_transform_once", "native_transform_once"] = (
        "offline_native_transform_once"
    )
    rows: Annotated[tuple[tuple[AffineTerm, ...], ...], Field(min_length=1, max_length=50_000)]
    offsets: tuple[Scalar, ...]
    representatives: tuple[int, ...]
    equations: Annotated[tuple[DiaphragmEquation, ...], Field(min_length=2, max_length=50_000)]
    groups: Annotated[tuple[DiaphragmGroup, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def dimensions(self) -> Self:
        n, q = len(self.rows), len(self.representatives)
        if (
            len(self.offsets) != n
            or len(set(self.representatives)) != q
            or any(not 0 <= i < n for i in self.representatives)
            or any(
                len(row) > 3
                or len({t.column for t in row}) != len(row)
                or any(not 0 <= t.column < q or t.coefficient == 0 for t in row)
                for row in self.rows
            )
            or any(
                self.offsets[i] != 0 or self.rows[i] != (AffineTerm(column=j, coefficient=1.0),)
                for j, i in enumerate(self.representatives)
            )
        ):
            raise ValueError("Invalid diaphragm affine dimensions/basis")
        slave_indices = [e.slave_index for e in self.equations]
        if (
            len(set(slave_indices)) != len(slave_indices)
            or any(
                not 0 <= i < n
                for e in self.equations
                for i in (e.slave_index, e.reference_index, e.rotation_index)
            )
            or any(
                len({e.slave_index, e.reference_index, e.rotation_index}) != 3
                for e in self.equations
            )
        ):
            raise ValueError("Invalid or overlapping diaphragm equations")
        ids = [g.constraint_id for g in self.groups]
        if len(set(ids)) != len(ids) or set(ids) != {e.constraint_id for e in self.equations}:
            raise ValueError("Diaphragm group/equation coverage differs")
        original: set[int] = set()
        for g in self.groups:
            indices = {i for v in g.nodes for i in (v.ux_index, v.uy_index)} | set(
                g.reference_indices
            )
            if (
                any(not 0 <= i < n for i in indices)
                or original & indices
                or len(g.reference_indices) != len(set(g.reference_indices))
                or len(g.nodes) < 2
                or len({v.node_id for v in g.nodes}) != len(g.nodes)
                or g.reference_node_id not in {v.node_id for v in g.nodes}
                or len(set(g.support_indices)) != len(g.support_indices)
                or not set(g.support_indices) <= indices
                or len(g.support_indices) > 3
            ):
                raise ValueError("Invalid diaphragm group/support coverage")
            original.update(indices)
        return self


class DiaphragmCapabilities(Contract):
    version: Literal["offline-xy-diaphragm-2d/1"] = "offline-xy-diaphragm-2d/1"
    dimension: Literal[2] = 2
    elements: tuple[Literal["frame2d", "truss2d"], ...] = ("frame2d", "truss2d")
    constrained_dofs: tuple[Literal["UX", "UY"], ...] = ("UX", "UY")
    reference_dofs: tuple[Literal["UX", "UY", "RZ"], ...] = ("UX", "UY", "RZ")
    explicit_reference_required: Literal[True] = True
    nonzero_supported_displacements: Literal[True] = True
    mass_congruence_interface: Literal[True] = True
    slave_rotations: Literal["independent_original_dofs"] = "independent_original_dofs"
    production_enabled: Literal[False] = False
    pynite_enabled: Literal[False] = False
    mixed_constraint_kinds_enabled: Literal[False] = False
    body_enabled: Literal[False] = False
    publication_ready: Literal[False] = False
    maximum_dofs: Literal[50000] = 50000
    maximum_cases: Literal[32] = 32
    maximum_member_samples: Literal[100000] = 100000
    maximum_quality_work: Literal[1000000] = 1000000
    maximum_raw_bytes: Literal[67108864] = 67108864
