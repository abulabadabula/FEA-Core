"""Frozen exact spatial constraint equations, affine map and separated actions."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from fea_backend.domain.diaphragm import AffineTerm
from fea_backend.domain.models import Contract, Dof, FrameEndGeometry, Identifier, Scalar, Vector


class RigidFrameGeometry(Contract):
    physical_node_ids: tuple[Identifier, Identifier]
    physical_coordinates: tuple[Vector, Vector]
    face_node_ids: tuple[Identifier, Identifier]
    centroid_coordinates: tuple[Vector, Vector]
    face_coordinates: tuple[Vector, Vector]
    definition: FrameEndGeometry


class SpatialConstraintTerm(Contract):
    index: Annotated[int, Field(ge=0, strict=True)]
    coefficient: Scalar


class SpatialConstraintEquation(Contract):
    constraint_id: str
    kind: Literal["support", "Equal", "Diaphragm", "Body", "rigid_arm"]
    node_id: Identifier
    dof: Dof
    terms: Annotated[tuple[SpatialConstraintTerm, ...], Field(min_length=1, max_length=4)]
    value: Scalar = 0.0


class SpatialReduction(Contract):
    version: Literal["spatial-rigid-reduction/1"] = "spatial-rigid-reduction/1"
    application: Literal["native_transform_once"] = "native_transform_once"
    rows: Annotated[tuple[tuple[AffineTerm, ...], ...], Field(min_length=1, max_length=6000)]
    offsets: tuple[Scalar, ...]
    representatives: tuple[int, ...]
    pivots: tuple[int, ...]
    equations: tuple[SpatialConstraintEquation, ...]
    support_count: Annotated[int, Field(ge=0, strict=True)]
    rotation_length_scale: Annotated[float, Field(ge=1, allow_inf_nan=False)]

    @model_validator(mode="after")
    def dimensions(self) -> Self:
        n, q, m = len(self.rows), len(self.representatives), len(self.equations)
        if (
            len(self.offsets) != n
            or len(self.pivots) != m
            or q + m != n
            or set(self.pivots) & set(self.representatives)
            or set(self.pivots) | set(self.representatives) != set(range(n))
            or len(set(self.pivots)) != m
            or len(set(self.representatives)) != q
            or not 0 <= self.support_count <= m
            or any(
                (e.kind == "support") != (i < self.support_count)
                for i, e in enumerate(self.equations)
            )
        ):
            raise ValueError("Invalid spatial reduction coverage")
        for row in self.rows:
            if len({t.column for t in row}) != len(row) or any(
                not 0 <= t.column < q or t.coefficient == 0 for t in row
            ):
                raise ValueError("Invalid spatial affine row")
        for j, i in enumerate(self.representatives):
            if self.offsets[i] != 0 or self.rows[i] != (AffineTerm(column=j, coefficient=1.0),):
                raise ValueError("Spatial free basis is not identifiable")
        if any(
            len({t.index for t in e.terms}) != len(e.terms)
            or any(t.index >= n or t.coefficient == 0 for t in e.terms)
            or e.kind != "support"
            and e.value != 0
            for e in self.equations
        ):
            raise ValueError("Invalid source spatial equations")
        return self


class SpatialConstraintCase(Contract):
    case_id: Identifier
    support_reactions: tuple[Scalar, ...]
    constraint_actions: tuple[Scalar, ...]
    multipliers: tuple[Scalar, ...]
