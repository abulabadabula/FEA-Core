"""User coverage policy and frozen mass trace; no assembly or eigensolver here."""

from fea_backend.domain.modal import (
    FrozenModalInput,
    ModalCoverageAssessment,
    ModalMassEvidence,
    ModalRawResult,
)
from fea_backend.errors import BackendError
from fea_backend.postprocessing.modal_inputs import contract_hash


def modal_mass_evidence(frozen: FrozenModalInput, raw: ModalRawResult) -> ModalMassEvidence:
    if (
        raw.input_hash != contract_hash(frozen)
        or raw.result.mass_hash != frozen.mass_hash
        or raw.result.mass_contributions != frozen.mass_contributions
        or raw.result.mass_definition != frozen.analysis.mass
        or raw.result.settings != frozen.analysis.settings
        or (
            frozen.modal_dependency_hash is not None
            and raw.result.dependency_hash != frozen.modal_dependency_hash
        )
        or tuple(d.direction for d in raw.result.direction_mass) != ("UX", "UY", "UZ")
    ):
        raise BackendError(
            "RESULT_INTEGRITY_INVALID", "Modal mass trace differs from frozen inputs"
        )
    policy = frozen.analysis.coverage
    coverage = ModalCoverageAssessment.assess(policy, raw.result.direction_mass) if policy else None
    if coverage and coverage.status == "insufficient" and coverage.policy.insufficient == "reject":
        raise BackendError(
            "MODAL_COVERAGE_INSUFFICIENT",
            "Selected directions do not meet the declared accessible mass threshold",
            "/settings/modal/coverage",
        )
    return ModalMassEvidence(
        input=frozen.analysis,
        input_hash=contract_hash(frozen),
        mass_hash=raw.result.mass_hash,
        dependency_hash=raw.result.dependency_hash,
        contributions=raw.result.mass_contributions,
        coverage=coverage,
    )
