"""Spectrum eligibility review; never an execution plan or authorization token."""

from uuid import UUID

from fea_backend.domain.advanced3d import SpectrumSettings
from fea_backend.domain.compilation import Hash
from fea_backend.domain.modal import ModalContext, ModalReferenceQuery
from fea_backend.domain.models import Contract


class SpectrumDependencyQuery(Contract):
    modal: ModalReferenceQuery
    settings: SpectrumSettings


class SpectrumDependencyReview(Contract):
    context: ModalContext
    settings: SpectrumSettings
    raw_artifact_id: UUID
    raw_checksum: Hash
    review_hash: Hash
    warnings: tuple[str, ...]
