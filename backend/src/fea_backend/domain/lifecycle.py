"""Private operator backup contracts; no database passwords or filesystem roots."""

from typing import Annotated, Literal, Self

from pydantic import AwareDatetime, Field, model_validator

from fea_backend.domain.artifacts import StorageKey
from fea_backend.domain.compilation import Hash
from fea_backend.domain.jobs import QueuePolicy
from fea_backend.domain.models import Contract


class BackupObject(Contract):
    key: StorageKey
    checksum: Hash
    byte_length: Annotated[int, Field(ge=0, le=1073741824)]


class BackupReferences(Contract):
    version: Literal["fea-backup-references/1"] = "fea-backup-references/1"
    revisions: Annotated[int, Field(ge=0)]
    plans: Annotated[int, Field(ge=0)]
    jobs: Annotated[int, Field(ge=0)]
    results: Annotated[int, Field(ge=0)]
    indexed_results: Annotated[int, Field(ge=0)]
    mesh_plans: Annotated[int, Field(ge=0)]
    export_jobs: Annotated[int, Field(ge=0)]
    export_outputs: Annotated[int, Field(ge=0)]
    checksum: Hash


class BackupManifest(Contract):
    schema_version: Literal["fea-local-backup/1", "fea-local-backup/2"] = "fea-local-backup/2"
    schema_revision: Literal[
        "0010_lifecycle",
        "0011_model_proposals",
        "0012_result_exports",
        "0013_spectrum_tasks",
        "0014_spectrum_publication",
        "0015_spectrum_exports",
        "0016_spectrum_waiting",
        "0017_modal_history",
        "0018_pdelta_tasks",
        "0019_unilateral_tasks",
        "0020_material_static",
        "0021_layered_material",
        "0022_direct_history",
        "0023_direct_diagnostics",
        "0024_task_guard_precedence",
        "0025_pdelta_diagnostics",
        "0026_axial_diagnostics",
        "0027_material_static_diagnostics",
        "0028_analysis_runs",
        "0029_project_tool_checks",
    ] = "0029_project_tool_checks"
    created_at: AwareDatetime
    snapshot_at: AwareDatetime
    app_version: Annotated[str, Field(max_length=32)]
    store_id: Annotated[str, Field(pattern=r"^local:sha256:[a-f0-9]{64}$")]
    dump_checksum: Hash
    dump_bytes: Annotated[int, Field(ge=1, le=17179869184)]
    objects: Annotated[tuple[BackupObject, ...], Field(max_length=10000)]
    # Historical backups remain readable; restored vendor plans are never re-enabled.
    engines: tuple[
        Literal[
            "native-2d",
            "pynite-3d",
            "native-plane-2d",
            "native-3d",
            "native-shell-3d",
            "native-connected-3d",
            "native-modal-3d",
            "native-equal-2d",
            "native-diaphragm-2d",
            "native-body-2d",
        ],
        ...,
    ]
    queue_policy: QueuePolicy
    artifact_max_bytes: Annotated[int, Field(ge=1024, le=1073741824)]
    wall_seconds: Annotated[float, Field(gt=0, le=86400, allow_inf_nan=False)]
    memory_mib: Annotated[float, Field(gt=0, le=1048576, allow_inf_nan=False)]
    max_dofs: Annotated[int, Field(ge=1, le=1000000)]
    references: BackupReferences | None = None

    @model_validator(mode="after")
    def unique_objects(self) -> Self:
        if self.schema_version == "fea-local-backup/2" and self.references is None:
            raise ValueError("Current backups require a verified reference inventory")
        if len({item.key for item in self.objects}) != len(self.objects):
            raise ValueError("Duplicate backup keys")
        if self.dump_bytes + sum(item.byte_length for item in self.objects) > 17179869184:
            raise ValueError("Backup exceeds local bound")
        return self
