"""Explicit small-strain axial-only model. No member loads, inferred supports or mass."""

from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from fea_backend.domain.models import Contract, Identifier, Positive, Vector


class AxialNode(Contract):
    id: Identifier
    coordinates_m: Vector
    restrained: tuple[bool, bool, bool]


class AxialMember(Contract):
    id: Identifier
    node_i: Identifier
    node_j: Identifier
    axial_rigidity_n: Positive
    behavior: Literal["bilateral", "tension_only", "compression_only"]


class AxialLoad(Contract):
    node_id: Identifier
    force_n: Vector


class AxialCase(Contract):
    id: Identifier
    loads: Annotated[tuple[AxialLoad, ...], Field(max_length=1000)] = ()


class UnilateralInput(Contract):
    schema_version: Literal["fea-unilateral-axial/1"] = "fea-unilateral-axial/1"
    nodes: Annotated[tuple[AxialNode, ...], Field(min_length=2, max_length=200)]
    members: Annotated[tuple[AxialMember, ...], Field(min_length=1, max_length=1000)]
    cases: Annotated[tuple[AxialCase, ...], Field(min_length=1, max_length=32)]
    max_iterations: Annotated[int, Field(strict=True, ge=2, le=100)] = 40
    force_tolerance_n: Positive = 1e-7
    extension_tolerance_m: Positive = 1e-12

    @model_validator(mode="after")
    def references(self) -> Self:
        node_ids = {n.id for n in self.nodes}
        if (
            len(node_ids) != len(self.nodes)
            or len({m.id for m in self.members}) != len(self.members)
            or len({c.id for c in self.cases}) != len(self.cases)
            or any(m.node_i not in node_ids or m.node_j not in node_ids
                   or m.node_i == m.node_j for m in self.members)
            or any(load.node_id not in node_ids for c in self.cases for load in c.loads)
        ):
            raise ValueError("UNILATERAL_DUPLICATE_OR_REFERENCE_INVALID")
        return self


class AxialAssignment(Contract):
    element_id: Identifier
    behavior: Literal["bilateral", "tension_only", "compression_only"]


class CanonicalAxialSettings(Contract):
    id: Identifier
    idealization: Literal["axial_only_from_eb_geometry/1"]
    assignments: Annotated[tuple[AxialAssignment, ...], Field(min_length=1, max_length=1000)]
    case_ids: Annotated[tuple[Identifier, ...], Field(min_length=1, max_length=32)]
    max_iterations: Annotated[int, Field(strict=True, ge=2, le=100)] = 40
    force_tolerance_n: Positive = 1e-7
    extension_tolerance_m: Positive = 1e-12
    member_load_policy: Literal["reject_member_loads_and_active_self_weight"]
    mass_policy: Literal["not_used_in_static_axial_analysis"]
    geometric_policy: Literal["fixed_geometry_no_pdelta"]

    @model_validator(mode="after")
    def distinct_references(self) -> Self:
        if (len({a.element_id for a in self.assignments}) != len(self.assignments)
                or len(set(self.case_ids)) != len(self.case_ids)):
            raise ValueError("UNILATERAL_ASSIGNMENT_OR_CASE_DUPLICATE")
        return self
