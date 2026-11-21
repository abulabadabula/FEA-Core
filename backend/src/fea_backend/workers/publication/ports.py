from typing import Protocol

from fea_backend.application.jobs.ports import ExecutionCheck
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.execution import AnyPublishedResult, AnyResultHeader, ProcessMeasurements
from fea_backend.domain.jobs import LeaseToken


class ResultPublisher(Protocol):
    def publish(
        self,
        token: LeaseToken,
        check: ExecutionCheck,
        header: AnyResultHeader,
        measurements: ProcessMeasurements,
        manifest: ArtifactDescriptor,
        fields: ArtifactDescriptor,
        raw: ArtifactDescriptor,
    ) -> AnyPublishedResult: ...
