"""Original-coordinate linear rigid Body maps; no production solver authorization."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from fea_backend.domain.diaphragm import AffineTerm
from fea_backend.domain.models import Contract, Dof, Identifier, Positive, Scalar, Vector


class BodyTerm(Contract):
    index: Annotated[int, Field(ge=0, strict=True)]
    coefficient: Scalar


class BodyNode(Contract):
    node_id: Identifier
    indices: tuple[int, ...]
    delta_xyz: Vector


class BodyGroup(Contract):
    constraint_id: Identifier
    reference_node_id: Identifier
    reference_coordinates: Vector
    reference_indices: tuple[int, ...]
    nodes: tuple[BodyNode, ...]
    support_indices: tuple[int, ...]
    length_scale: Positive
    kinematics: Literal["linearized_rigid_body"] = "linearized_rigid_body"
    rotations: Literal["same_as_reference"] = "same_as_reference"


class BodyEquation(Contract):
    constraint_id: Identifier
    dof: Dof
    slave_index: Annotated[int, Field(ge=0, strict=True)]
    reference_terms: Annotated[tuple[BodyTerm, ...], Field(min_length=1, max_length=3)]
    convention: Literal["u_slave-sum(reference_terms)=0"] = "u_slave-sum(reference_terms)=0"


class BodyReduction(Contract):
    version: Literal["rigid-body-reduction/1"] = "rigid-body-reduction/1"
    application: Literal["offline_transform_once", "native_transform_once"] = (
        "offline_transform_once"
    )
    dimension: Literal[2, 3]
    rows: Annotated[tuple[tuple[AffineTerm, ...], ...], Field(min_length=1, max_length=50000)]
    offsets: tuple[Scalar, ...]
    representatives: tuple[int, ...]
    equations: Annotated[tuple[BodyEquation, ...], Field(min_length=3, max_length=50000)]
    groups: Annotated[tuple[BodyGroup, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def dimensions(self) -> Self:
        if self.application == "native_transform_once" and self.dimension != 2:
            raise ValueError("Body production mapping is planar only")
        n, q, w = len(self.rows), len(self.representatives), 3 if self.dimension == 2 else 6
        if (
            len(self.offsets) != n
            or len(set(self.representatives)) != q
            or any(not 0 <= i < n for i in self.representatives)
            or any(
                len(row) > w
                or len({t.column for t in row}) != len(row)
                or any(not 0 <= t.column < q or t.coefficient == 0 for t in row)
                for row in self.rows
            )
            or any(
                self.offsets[i] != 0 or self.rows[i] != (AffineTerm(column=j, coefficient=1.0),)
                for j, i in enumerate(self.representatives)
            )
        ):
            raise ValueError("Invalid Body affine dimensions/basis")
        ids = [g.constraint_id for g in self.groups]
        if len(set(ids)) != len(ids) or set(ids) != {e.constraint_id for e in self.equations}:
            raise ValueError("Body group/equation coverage differs")
        by_group: dict[str, list[BodyEquation]] = {key: [] for key in ids}
        for equation in self.equations:
            by_group[equation.constraint_id].append(equation)
        occupied: set[int] = set()
        expected_slaves: set[int] = set()
        for g in self.groups:
            indices = {i for node in g.nodes for i in node.indices}
            reference = next((v for v in g.nodes if v.node_id == g.reference_node_id), None)
            if (
                reference is None
                or reference.indices != g.reference_indices
                or len(g.nodes) < 2
                or len({v.node_id for v in g.nodes}) != len(g.nodes)
                or any(len(v.indices) != w for v in g.nodes)
                or len(indices) != w * len(g.nodes)
                or any(not 0 <= i < n for i in indices)
                or occupied & indices
                or len(set(g.support_indices)) != len(g.support_indices)
                or not set(g.support_indices) <= indices
                or len(g.support_indices) > w
            ):
                raise ValueError("Invalid Body group/support coverage")
            occupied.update(indices)
            slaves = indices - set(g.reference_indices)
            expected_slaves.update(slaves)
            for e in by_group[g.constraint_id]:
                if (
                    e.slave_index not in slaves
                    or len({t.index for t in e.reference_terms}) != len(e.reference_terms)
                    or any(
                        t.index not in g.reference_indices or t.coefficient == 0
                        for t in e.reference_terms
                    )
                ):
                    raise ValueError("Invalid Body source equation")
        actual = [e.slave_index for e in self.equations]
        if len(set(actual)) != len(actual) or set(actual) != expected_slaves:
            raise ValueError("Incomplete or overlapping Body equations")
        return self


class BodyCapabilities(Contract):
    version: Literal["offline-rigid-body/1"] = "offline-rigid-body/1"
    compilation_dimensions: tuple[Literal[2, 3], ...] = (2, 3)
    solve_dimensions: tuple[Literal[2], ...] = (2,)
    group_elements: tuple[Literal["frame2d", "frame3d"], ...] = ("frame2d", "frame3d")
    explicit_reference_required: Literal[True] = True
    small_rotation_only: Literal[True] = True
    slave_rotations: Literal["same_as_reference"] = "same_as_reference"
    nonzero_supported_displacements: Literal[True] = True
    mass_congruence_interface: Literal[True] = True
    production_enabled: Literal[False] = False
    pynite_enabled: Literal[False] = False
    spatial_solve_enabled: Literal[False] = False
    mixed_constraint_kinds_enabled: Literal[False] = False
    publication_ready: Literal[False] = False
    maximum_dofs: Literal[50000] = 50000
    maximum_cases: Literal[32] = 32
    maximum_member_samples: Literal[100000] = 100000
    maximum_quality_work: Literal[1000000] = 1000000
    maximum_raw_bytes: Literal[67108864] = 67108864
