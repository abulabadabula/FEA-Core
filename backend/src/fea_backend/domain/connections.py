"""Read-only source connectivity; never a solver capability or stability certificate."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field

from fea_backend.domain.compilation import CompileSettings, Hash, ValidationReport
from fea_backend.domain.models import CanonicalModel, Contract, Dof, Identifier, Scalar


class ConnectionProfile(Contract):
    profile_id: str
    dimension: Literal[2, 3]
    families: tuple[str, ...]
    shared_dofs: tuple[Dof, ...] | None
    rotation_relation: str
    candidate_rule_ids: tuple[str, ...] = ()
    production_compiler_policy: str | None = None
    analysis_enabled_by_profile: Literal[False] = False
    whole_model_rule_required: Literal[True] = True


class ConnectionCapabilities(Contract):
    version: Literal["source-connections/1"] = "source-connections/1"
    implementation_hash: Hash
    profiles: tuple[ConnectionProfile, ...]
    solver_selection_performed: Literal[False] = False
    production_enabled_by_report: Literal[False] = False
    implicit_node_merge: Literal[False] = False
    implicit_member_split: Literal[False] = False


class ConnectionAttachment(Contract):
    element_id: Identifier
    element_kind: str
    formulation: str
    family: str
    active_dofs: tuple[Dof, ...] | None
    released_local_dofs: tuple[Dof, ...] = ()
    release_coordinate_system: Literal["element_local"] = "element_local"


class SharedNodeConnection(Contract):
    node_id: Identifier
    profile_id: str
    attachments: Annotated[tuple[ConnectionAttachment, ...], Field(min_length=2)]
    active_dofs: tuple[Dof, ...] | None
    known_active_dofs: tuple[Dof, ...]
    shared_dofs: tuple[Dof, ...] | None
    declared_fixed_dofs: tuple[Dof, ...]
    constraint_ids: tuple[Identifier, ...]
    releases_remove_global_dofs: Literal[False] = False


class CoincidentConnectionPair(Contract):
    node_ids: tuple[Identifier, Identifier]
    distance: Annotated[Scalar, Field(ge=0)]
    common_element_ids: tuple[Identifier, ...]
    declared_constraint_ids: tuple[Identifier, ...]
    automatically_merged: Literal[False] = False


class DeclaredMPCConnection(Contract):
    constraint_id: Identifier
    kind: Literal["Equal", "Diaphragm", "Body"]
    profile_id: str
    node_ids: tuple[Identifier, ...]
    declared_dofs: tuple[Dof, ...]
    reference_node_id: Identifier | None
    required_reference_dofs: tuple[Dof, ...] | None
    active_reference_dofs: tuple[Dof, ...] | None
    source_policy: str
    reference_inferred: Literal[False] = False


class ConnectionCheckSettings(Contract):
    compiler: CompileSettings = CompileSettings()
    maximum_items: Annotated[int, Field(ge=1, le=50000, strict=True)] = 10000
    maximum_work: Annotated[int, Field(ge=1, le=1000000, strict=True)] = 200000


class ConnectionCheckRequest(Contract):
    model: CanonicalModel
    settings: ConnectionCheckSettings = ConnectionCheckSettings()
    revision_id: UUID | None = None


class ConnectionCheckResult(Contract):
    schema_version: Literal["fea-connections/1.0"] = "fea-connections/1.0"
    revision_id: UUID | None
    revision_hash: Hash
    source_dimension: Literal[2, 3]
    node_count: Annotated[int, Field(ge=0)]
    element_count: Annotated[int, Field(ge=0)]
    settings_hash: Hash
    report_hash: Hash
    catalog: ConnectionCapabilities
    validation: ValidationReport
    complete: bool
    coincidence_checked: bool
    work_used: Annotated[int, Field(ge=0)]
    node_connections: Annotated[tuple[SharedNodeConnection, ...], Field(max_length=50000)]
    coincident_pairs: Annotated[tuple[CoincidentConnectionPair, ...], Field(max_length=50000)]
    mpc_connections: Annotated[tuple[DeclaredMPCConnection, ...], Field(max_length=50000)]
    analysis_ready: Literal[False] = False
    stability_checked: Literal[False] = False
    solver_selection_performed: Literal[False] = False
