"""Bounded synchronous SDK using the actual public contracts, never the solver/DB."""

import hashlib
import json
import math
import os
import re
import tempfile
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from threading import Event
from typing import Any, TypeVar
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from pydantic import TypeAdapter, ValidationError

from fea_backend.api.jobs import EventPage, JobResponse
from fea_backend.domain.artifacts import ArtifactDescriptor
from fea_backend.domain.compilation import CompileSettings, ValidationReport
from fea_backend.domain.connections import ConnectionCheckResult, ConnectionCheckSettings
from fea_backend.domain.contracts import PlanInput, ResultField, ResultManifest
from fea_backend.domain.exports import ExportStatus
from fea_backend.domain.direct_history_task import (
    DirectRequest, DirectReview, DirectSubmission, DirectStatus, DirectMetadata,
    DirectChannelQuery, DirectChannelPage, DirectPeakQuery, DirectPeak, DirectHingeQuery, DirectHingePage, DirectMotionQuery, DirectMotionPage,
)
from fea_backend.domain.material_static_task import (
    MaterialStaticRequest, MaterialStaticReview, MaterialStaticSubmission, MaterialStaticStatus,
    MaterialPathQuery, MaterialPathPage,
    MaterialStateQuery, MaterialHingePage, MaterialDofPage, MaterialIterationPage, MaterialLayerQuery, MaterialLayerPage,
)
from fea_backend.domain.unilateral_task import (
    AxialRequest, AxialReview, AxialSubmission, AxialStatus, AxialQuery,
    AxialStatePage, AxialDofPage, AxialTransitionPage,
)
from fea_backend.domain.pdelta_task import (
    PDeltaRequest, PDeltaReview, PDeltaSubmission, PDeltaStatus,
    PDeltaQuery, PDeltaResponsePage, PDeltaIterationPage,
    PDeltaDeformation, PDeltaDeformationQuery, PDeltaMemberQuery, PDeltaMemberPage,
)
from fea_backend.domain.history_task import (
    HistoryDependencyQuery, HistoryReview, HistorySubmission, HistoryStatus,
    HistorySliceQuery, HistorySlicePage, HistoryMetadata,
)
from fea_backend.domain.jobs import TERMINAL, AnalysisJob
from fea_backend.domain.mesh import MeshBuildResult, MeshCapabilities, MeshSettings, PublishedMesh
from fea_backend.domain.modal import (
    ModalContext,
    ModalContributionPage,
    ModalContributionQuery,
    ModalOverview,
    ModalReferenceQuery,
    ModalShapePage,
    ModalShapeQuery,
)
from fea_backend.domain.modal_geometry import ModalGeometryOverview
from fea_backend.domain.persistence import Project
from fea_backend.domain.publication import CreatedModel, ProjectPage, Publication, SavedDraft
from fea_backend.domain.queries import (
    EnvelopeQuery,
    EnvelopeSlice,
    ExportRequest,
    FrozenPlan,
    JobPage,
    ResultDescriptor,
    ResultOverview,
    ResultQuery,
    ResultSlice,
)
from fea_backend.domain.results import EnvelopeComponent
from fea_backend.domain.spectrum_dependency import SpectrumDependencyQuery, SpectrumDependencyReview
from fea_backend.domain.spectrum_exchange import (
    EXCHANGE_SUFFIX,
    SPECTRUM_EXCHANGE_BYTES,
    SPECTRUM_METADATA_BYTES,
    SpectrumExportMetadata,
)
from fea_backend.domain.spectrum_exports import SpectrumCSVRequest, SpectrumExportStatus
from fea_backend.domain.spectrum_queries import (
    SpectrumPeakPage,
    SpectrumPeakQuery,
    SpectrumStatus,
    SpectrumSubmission,
)
from fea_backend.domain.spectrum_waiting import SpectrumWaitingStatus, SpectrumWaitingSubmission
from fea_backend.sdk.errors import SDKError

T = TypeVar("T")


class FEAClient:
    def submit_waiting_spectrum(
        self,
        project_id: UUID,
        parent_id: UUID,
        body: SpectrumWaitingSubmission,
        key: str,
    ) -> SpectrumWaitingStatus:
        return self._json(
            "POST",
            self._project(project_id) + f"/analysis-jobs/{parent_id}/spectrum-dependencies",
            SpectrumWaitingStatus,
            body=body.model_dump(mode="json"),
            headers={"Idempotency-Key": key},
            retry=True,
        )

    def spectrum_dependency_status(self, project_id: UUID, job_id: UUID) -> SpectrumWaitingStatus:
        return self._json(
            "GET",
            self._project(project_id) + f"/spectrum-dependencies/{job_id}",
            SpectrumWaitingStatus,
            retry=True,
        )

    def submit_spectrum_csv(
        self, project_id: UUID, source_job_id: UUID, request: SpectrumCSVRequest, key: str
    ) -> SpectrumExportStatus:
        return self._json(
            "POST",
            self._project(project_id) + f"/spectrum-jobs/{source_job_id}/exports",
            SpectrumExportStatus,
            body=request.model_dump(mode="json"),
            headers={"Idempotency-Key": key},
            retry=True,
        )

    def spectrum_export_status(self, project_id: UUID, job_id: UUID) -> SpectrumExportStatus:
        return self._json(
            "GET",
            self._project(project_id) + f"/spectrum-exports/{job_id}",
            SpectrumExportStatus,
            retry=True,
        )

    def review_direct_history(self, project_id: UUID, plan_id: UUID, request: DirectRequest) -> DirectReview:
        return self._json("POST", self._project(project_id) + f"/analysis-plans/{plan_id}/direct-history-review",
                          DirectReview, body=request.model_dump(mode="json"), retry=True)

    def submit_direct_history(self, project_id: UUID, plan_id: UUID, body: DirectSubmission, key: str) -> DirectStatus:
        return self._json("POST", self._project(project_id) + f"/analysis-plans/{plan_id}/direct-history-jobs",
            DirectStatus, body=body.model_dump(mode="json"), headers={"Idempotency-Key": key}, retry=True)

    def direct_history_status(self, project_id: UUID, job_id: UUID) -> DirectStatus:
        return self._json("GET", self._project(project_id) + f"/direct-history-jobs/{job_id}", DirectStatus, retry=True)

    def direct_history_metadata(self, project_id: UUID, job_id: UUID) -> DirectMetadata:
        return self._json("GET", self._project(project_id) + f"/direct-history-jobs/{job_id}/metadata", DirectMetadata, retry=True)

    def direct_history_channel(self, project_id: UUID, job_id: UUID, query: DirectChannelQuery) -> DirectChannelPage:
        return self._json("POST", self._project(project_id) + f"/direct-history-jobs/{job_id}/channel",
                          DirectChannelPage, body=query.model_dump(mode="json"), retry=True)

    def direct_history_peak(self, project_id: UUID, job_id: UUID, query: DirectPeakQuery) -> DirectPeak:
        return self._json("POST", self._project(project_id) + f"/direct-history-jobs/{job_id}/peak",
                          DirectPeak, body=query.model_dump(mode="json"), retry=True)

    def direct_history_motion(self, project_id: UUID, job_id: UUID, query: DirectMotionQuery) -> DirectMotionPage:
        return self._json("POST", self._project(project_id) + f"/direct-history-jobs/{job_id}/motion",
                          DirectMotionPage, body=query.model_dump(mode="json"), retry=True)

    def direct_history_hinges(self, project_id: UUID, job_id: UUID, query: DirectHingeQuery) -> DirectHingePage:
        return self._json("POST", self._project(project_id) + f"/direct-history-jobs/{job_id}/hinges",
                          DirectHingePage, body=query.model_dump(mode="json"), retry=True)

    def review_material_static(self, project_id: UUID, plan_id: UUID, request: MaterialStaticRequest) -> MaterialStaticReview:
        return self._json("POST", self._project(project_id) + f"/analysis-plans/{plan_id}/material-static-review",
                          MaterialStaticReview, body=request.model_dump(mode="json"), retry=True)

    def submit_material_static(self, project_id: UUID, plan_id: UUID, body: MaterialStaticSubmission, key: str) -> MaterialStaticStatus:
        return self._json("POST", self._project(project_id) + f"/analysis-plans/{plan_id}/material-static-jobs",
            MaterialStaticStatus, body=body.model_dump(mode="json"), headers={"Idempotency-Key": key}, retry=True)

    def material_static_status(self, project_id: UUID, job_id: UUID) -> MaterialStaticStatus:
        return self._json("GET", self._project(project_id) + f"/material-static-jobs/{job_id}", MaterialStaticStatus, retry=True)

    def material_static_path(self, project_id: UUID, job_id: UUID, query: MaterialPathQuery) -> MaterialPathPage:
        return self._json("POST", self._project(project_id) + f"/material-static-jobs/{job_id}/path",
                          MaterialPathPage, body=query.model_dump(mode="json"), retry=True)

    def material_static_hinges(self, project_id: UUID, job_id: UUID, query: MaterialStateQuery) -> MaterialHingePage:
        return self._json("POST", self._project(project_id) + f"/material-static-jobs/{job_id}/hinges",
                          MaterialHingePage, body=query.model_dump(mode="json"), retry=True)

    def material_static_dofs(self, project_id: UUID, job_id: UUID, query: MaterialStateQuery) -> MaterialDofPage:
        return self._json("POST", self._project(project_id) + f"/material-static-jobs/{job_id}/dofs",
                          MaterialDofPage, body=query.model_dump(mode="json"), retry=True)

    def material_static_iterations(self, project_id: UUID, job_id: UUID, query: MaterialStateQuery) -> MaterialIterationPage:
        return self._json("POST", self._project(project_id) + f"/material-static-jobs/{job_id}/iterations",
                          MaterialIterationPage, body=query.model_dump(mode="json"), retry=True)

    def material_static_layers(self, project_id: UUID, job_id: UUID, query: MaterialLayerQuery) -> MaterialLayerPage:
        return self._json("POST", self._project(project_id) + f"/material-static-jobs/{job_id}/layers",
                          MaterialLayerPage, body=query.model_dump(mode="json"), retry=True)

    def review_axial(self, project_id: UUID, plan_id: UUID, request: AxialRequest) -> AxialReview:
        return self._json("POST", self._project(project_id) + f"/analysis-plans/{plan_id}/axial-review",
                          AxialReview, body=request.model_dump(mode="json"), retry=True)

    def submit_axial(self, project_id: UUID, plan_id: UUID, body: AxialSubmission, key: str) -> AxialStatus:
        return self._json("POST", self._project(project_id) + f"/analysis-plans/{plan_id}/axial-jobs",
            AxialStatus, body=body.model_dump(mode="json"), headers={"Idempotency-Key": key}, retry=True)

    def axial_status(self, project_id: UUID, job_id: UUID) -> AxialStatus:
        return self._json("GET", self._project(project_id) + f"/axial-jobs/{job_id}", AxialStatus, retry=True)

    def axial_states(self, project_id: UUID, job_id: UUID, query: AxialQuery) -> AxialStatePage:
        return self._json("POST", self._project(project_id) + f"/axial-jobs/{job_id}/states",
                          AxialStatePage, body=query.model_dump(mode="json"), retry=True)

    def axial_dofs(self, project_id: UUID, job_id: UUID, query: AxialQuery) -> AxialDofPage:
        return self._json("POST", self._project(project_id) + f"/axial-jobs/{job_id}/dofs",
                          AxialDofPage, body=query.model_dump(mode="json"), retry=True)

    def axial_transitions(self, project_id: UUID, job_id: UUID, query: AxialQuery) -> AxialTransitionPage:
        return self._json("POST", self._project(project_id) + f"/axial-jobs/{job_id}/transitions",
                          AxialTransitionPage, body=query.model_dump(mode="json"), retry=True)

    def review_pdelta(self, project_id: UUID, plan_id: UUID, request: PDeltaRequest) -> PDeltaReview:
        return self._json("POST", self._project(project_id) + f"/analysis-plans/{plan_id}/pdelta-review",
                          PDeltaReview, body=request.model_dump(mode="json"), retry=True)

    def submit_pdelta(self, project_id: UUID, plan_id: UUID, body: PDeltaSubmission, key: str) -> PDeltaStatus:
        return self._json("POST", self._project(project_id) + f"/analysis-plans/{plan_id}/pdelta-jobs",
            PDeltaStatus, body=body.model_dump(mode="json"), headers={"Idempotency-Key": key}, retry=True)

    def pdelta_status(self, project_id: UUID, job_id: UUID) -> PDeltaStatus:
        return self._json("GET", self._project(project_id) + f"/pdelta-jobs/{job_id}", PDeltaStatus, retry=True)

    def pdelta_responses(self, project_id: UUID, job_id: UUID, query: PDeltaQuery) -> PDeltaResponsePage:
        return self._json("POST", self._project(project_id) + f"/pdelta-jobs/{job_id}/responses",
                          PDeltaResponsePage, body=query.model_dump(mode="json"), retry=True)

    def pdelta_iterations(self, project_id: UUID, job_id: UUID, query: PDeltaQuery) -> PDeltaIterationPage:
        return self._json("POST", self._project(project_id) + f"/pdelta-jobs/{job_id}/iterations",
                          PDeltaIterationPage, body=query.model_dump(mode="json"), retry=True)

    def pdelta_deformation(self, project_id: UUID, job_id: UUID, query: PDeltaDeformationQuery) -> PDeltaDeformation:
        return self._json("POST", self._project(project_id) + f"/pdelta-jobs/{job_id}/deformation",
                          PDeltaDeformation, body=query.model_dump(mode="json"), retry=True)

    def pdelta_member(self, project_id: UUID, job_id: UUID, query: PDeltaMemberQuery) -> PDeltaMemberPage:
        return self._json("POST", self._project(project_id) + f"/pdelta-jobs/{job_id}/member",
                          PDeltaMemberPage, body=query.model_dump(mode="json"), retry=True)

    def review_history(self, project_id: UUID, result_id: UUID, query: HistoryDependencyQuery) -> HistoryReview:
        return self._json("POST", self._project(project_id) + f"/results/{result_id}/history-review",
                          HistoryReview, body=query.model_dump(mode="json"), retry=True)

    def submit_history(self, project_id: UUID, result_id: UUID, body: HistorySubmission, key: str) -> HistoryStatus:
        return self._json("POST", self._project(project_id) + f"/results/{result_id}/history-jobs",
            HistoryStatus, body=body.model_dump(mode="json"), headers={"Idempotency-Key": key}, retry=True)

    def history_status(self, project_id: UUID, job_id: UUID) -> HistoryStatus:
        return self._json("GET", self._project(project_id) + f"/history-jobs/{job_id}", HistoryStatus, retry=True)

    def history_metadata(self, project_id: UUID, job_id: UUID) -> HistoryMetadata:
        return self._json("GET", self._project(project_id) + f"/history-jobs/{job_id}/metadata", HistoryMetadata, retry=True)

    def history_samples(self, project_id: UUID, job_id: UUID, query: HistorySliceQuery) -> HistorySlicePage:
        return self._json("POST", self._project(project_id) + f"/history-jobs/{job_id}/samples",
                          HistorySlicePage, body=query.model_dump(mode="json"), retry=True)

    def submit_spectrum(
        self, project_id: UUID, result_id: UUID, body: SpectrumSubmission, key: str
    ) -> SpectrumStatus:
        return self._json(
            "POST",
            self._project(project_id) + f"/results/{result_id}/spectrum-jobs",
            SpectrumStatus,
            body=body.model_dump(mode="json"),
            headers={"Idempotency-Key": key},
            retry=True,
        )

    def spectrum_status(self, project_id: UUID, job_id: UUID) -> SpectrumStatus:
        return self._json(
            "GET",
            self._project(project_id) + f"/spectrum-jobs/{job_id}",
            SpectrumStatus,
            retry=True,
        )

    def spectrum_export_metadata(self, project_id: UUID, job_id: UUID) -> SpectrumExportMetadata:
        return self._json(
            "GET",
            self._project(project_id) + f"/spectrum-jobs/{job_id}/export-metadata",
            SpectrumExportMetadata,
            retry=True,
        )

    def download_spectrum(self, project_id: UUID, job_id: UUID, destination: Path) -> Path:
        expected = self.spectrum_export_metadata(project_id, job_id)
        if expected.source.job.job_id != job_id or expected.source.job.project_id != project_id:
            raise SDKError("SDK_DOWNLOAD_INCOMPLETE")
        destination = Path(destination)
        if destination.exists():
            raise SDKError("SDK_DESTINATION_EXISTS")
        temporary: Path | None = None
        started = time.monotonic()
        try:
            with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as output:
                temporary = Path(output.name)
                count = 0
                with self._client.stream(
                    "GET",
                    self._project(project_id) + f"/spectrum-jobs/{job_id}/exchange",
                    headers=self._headers(),
                    timeout=self.timeout,
                ) as response:
                    if response.status_code != 200:
                        raise SDKError("SDK_DOWNLOAD_REJECTED", response.status_code)
                    for chunk in response.iter_bytes(65_536):
                        count += len(chunk)
                        if count > SPECTRUM_EXCHANGE_BYTES:
                            raise SDKError("SDK_DOWNLOAD_TOO_LARGE")
                        if time.monotonic() - started > 300:
                            raise SDKError("SDK_DOWNLOAD_TIMEOUT")
                        output.write(chunk)
                output.flush()
                os.fsync(output.fileno())
            with temporary.open("rb") as downloaded:
                prefix = downloaded.readline(SPECTRUM_METADATA_BYTES + 1)
                if not prefix.endswith(b"\n") or len(prefix) > SPECTRUM_METADATA_BYTES:
                    raise SDKError("SDK_DOWNLOAD_INCOMPLETE")
                header = json.loads(prefix + b"null}")
                metadata = SpectrumExportMetadata.model_validate(header["metadata"])
                if (
                    header.get("schema_version") != "fea-spectrum-exchange/1"
                    or header.get("receipt") is not None
                    or metadata != expected
                ):
                    raise SDKError("SDK_DOWNLOAD_INCOMPLETE")
                ref = metadata.source.output
                assert ref is not None
                remaining, checksum = ref.artifact.byte_length, hashlib.sha256()
                while remaining:
                    chunk = downloaded.read(min(65_536, remaining))
                    if not chunk:
                        raise SDKError("SDK_DOWNLOAD_INCOMPLETE")
                    checksum.update(chunk)
                    remaining -= len(chunk)
                if (
                    downloaded.read(3) != EXCHANGE_SUFFIX
                    or "sha256:" + checksum.hexdigest() != ref.artifact.checksum
                ):
                    raise SDKError("SDK_DOWNLOAD_INCOMPLETE")
            if self.spectrum_export_metadata(project_id, job_id) != expected:
                raise SDKError("SDK_DOWNLOAD_INCOMPLETE")
            os.link(temporary, destination)
            return destination
        except httpx.TransportError:
            raise SDKError("SDK_DOWNLOAD_INCOMPLETE") from None
        except FileExistsError:
            raise SDKError("SDK_DESTINATION_EXISTS") from None
        except (ValueError, KeyError, TypeError):
            raise SDKError("SDK_DOWNLOAD_INCOMPLETE") from None
        except OSError:
            raise SDKError("SDK_FILESYSTEM_ERROR") from None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def spectrum_peaks(
        self, project_id: UUID, job_id: UUID, query: SpectrumPeakQuery
    ) -> SpectrumPeakPage:
        return self._json(
            "POST",
            self._project(project_id) + f"/spectrum-jobs/{job_id}/peaks",
            SpectrumPeakPage,
            body=query.model_dump(mode="json"),
            retry=True,
        )

    def spectrum_dependency(
        self, project_id: UUID, result_id: UUID, query: SpectrumDependencyQuery
    ) -> SpectrumDependencyReview:
        return self._json(
            "POST",
            self._project(project_id) + f"/results/{result_id}/spectrum-dependency",
            SpectrumDependencyReview,
            body=query.model_dump(mode="json"),
            retry=True,
        )

    def verify_modal_reference(
        self, project_id: UUID, result_id: UUID, query: ModalReferenceQuery
    ) -> ModalContext:
        return self._json(
            "POST",
            self._project(project_id) + f"/results/{result_id}/modal-reference",
            ModalContext,
            body=query.model_dump(mode="json"),
            retry=True,
        )

    def modal_context(self, project_id: UUID, result_id: UUID) -> ModalContext:
        return self._json(
            "GET",
            self._project(project_id) + f"/results/{result_id}/modal-context",
            ModalContext,
            retry=True,
        )

    def modal_contributions(
        self, project_id: UUID, result_id: UUID, query: ModalContributionQuery
    ) -> ModalContributionPage:
        return self._json(
            "POST",
            self._project(project_id) + f"/results/{result_id}/modal-contributions",
            ModalContributionPage,
            body=query.model_dump(mode="json"),
            retry=True,
        )

    def modal_geometry(self, project_id: UUID, result_id: UUID) -> ModalGeometryOverview:
        return self._json(
            "GET",
            self._project(project_id) + f"/results/{result_id}/modal-geometry",
            ModalGeometryOverview,
            retry=True,
        )

    def result_descriptor(self, project_id: UUID, job_id: UUID) -> ResultDescriptor:
        return self._json(
            "GET",
            self._project(project_id) + f"/analysis-jobs/{job_id}/result-descriptor",
            ResultDescriptor,
            retry=True,
        )

    def modal_result(self, project_id: UUID, job_id: UUID) -> ModalOverview:
        return self._json(
            "GET",
            self._project(project_id) + f"/analysis-jobs/{job_id}/modal-result",
            ModalOverview,
            retry=True,
        )

    def modal_summary(self, project_id: UUID, result_id: UUID) -> ModalOverview:
        return self._json(
            "GET",
            self._project(project_id) + f"/results/{result_id}/modal-summary",
            ModalOverview,
            retry=True,
        )

    def modal_shapes(
        self, project_id: UUID, result_id: UUID, query: ModalShapeQuery
    ) -> ModalShapePage:
        return self._json(
            "POST",
            self._project(project_id) + f"/results/{result_id}/modal-shapes",
            ModalShapePage,
            body=query.model_dump(mode="json"),
            retry=True,
        )

    def __init__(
        self,
        base_url: str,
        token: str | Callable[[], str],
        *,
        timeout: float = 15.0,
        retries: int = 2,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        url = urlsplit(base_url)
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
            or url.path not in {"", "/"}
        ):
            raise SDKError("SDK_BASE_URL_INVALID")
        if (
            not math.isfinite(timeout)
            or not 0 < timeout <= 120
            or type(retries) is not int
            or not 0 <= retries <= 3
        ):
            raise SDKError("SDK_LIMIT_INVALID")
        self._token = token if callable(token) else lambda: token
        self.timeout, self.retries = timeout, retries
        self._client = httpx.Client(
            base_url=base_url, transport=transport, follow_redirects=False, trust_env=False
        )

    def close(self) -> None:
        self._client.close()

    def __enter__(self) -> "FEAClient":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def _headers(self) -> dict[str, str]:
        token = self._token()
        if not token or len(token) > 16384 or any(c.isspace() for c in token):
            raise SDKError("SDK_CREDENTIAL_INVALID")
        return {"Authorization": "Bearer " + token, "Accept": "application/json"}

    @staticmethod
    def _pause(seconds: float, cancel: Event | None) -> None:
        if cancel is not None:
            if cancel.wait(seconds):
                raise SDKError("SDK_WAIT_CANCELLED")
        else:
            time.sleep(seconds)

    def _json(
        self,
        method: str,
        path: str,
        result_type: type[T],
        *,
        body: object = None,
        headers: dict[str, str] | None = None,
        params: dict[str, Any] | None = None,
        retry: bool = False,
        deadline: float | None = None,
        cancel: Event | None = None,
    ) -> T:
        if not path.startswith("/api/v1/") or "?" in path or "#" in path:
            raise SDKError("SDK_PATH_INVALID")
        for attempt in range(self.retries + 1 if retry else 1):
            if cancel is not None and cancel.is_set():
                raise SDKError("SDK_WAIT_CANCELLED")
            remaining = (
                self.timeout if deadline is None else min(self.timeout, deadline - time.monotonic())
            )
            if remaining <= 0:
                raise SDKError("SDK_WAIT_TIMEOUT")
            try:
                with self._client.stream(
                    method,
                    path,
                    json=body,
                    headers={**self._headers(), **(headers or {})},
                    params=params,
                    timeout=remaining,
                ) as response:
                    data = bytearray()
                    for chunk in response.iter_bytes(65536):
                        if deadline is not None and time.monotonic() >= deadline:
                            raise SDKError("SDK_WAIT_TIMEOUT")
                        if cancel is not None and cancel.is_set():
                            raise SDKError("SDK_WAIT_CANCELLED")
                        if len(data) + len(chunk) > 16_777_216:
                            raise SDKError("SDK_RESPONSE_TOO_LARGE")
                        data.extend(chunk)
                    status, trace = response.status_code, response.headers.get("X-Request-ID")
                    retry_after = response.headers.get("Retry-After", "0")
                if status in {429, 502, 503, 504} and retry and attempt < self.retries:
                    try:
                        delay = min(2.0, max(0.2 * 2**attempt, float(retry_after)))
                    except ValueError:
                        delay = 0.2 * 2**attempt
                    if deadline is not None:
                        delay = min(delay, max(0, deadline - time.monotonic()))
                    self._pause(delay, cancel)
                    continue
                if not 200 <= status < 300:
                    try:
                        error = json.loads(data)
                        code = error.get("code", "SDK_HTTP_ERROR")
                        if (
                            not isinstance(code, str)
                            or re.fullmatch(r"[A-Z][A-Z0-9_]{0,127}", code) is None
                        ):
                            code = "SDK_HTTP_ERROR"
                    except (ValueError, AttributeError):
                        code = "SDK_HTTP_ERROR"
                    raise SDKError(code, status, trace)
                try:
                    return TypeAdapter(result_type).validate_json(data)
                except ValidationError:
                    raise SDKError("SDK_PROTOCOL_ERROR", status, trace) from None
            except httpx.TransportError:
                if not retry or attempt == self.retries:
                    raise SDKError("SDK_TRANSPORT_ERROR") from None
                delay = 0.2 * 2**attempt
                if deadline is not None:
                    delay = min(delay, max(0, deadline - time.monotonic()))
                self._pause(delay, cancel)
        raise SDKError("SDK_RETRY_EXHAUSTED")

    @staticmethod
    def _project(project_id: UUID) -> str:
        return f"/api/v1/projects/{UUID(str(project_id))}"

    def create_project(self, tenant_id: UUID, name: str) -> Project:
        return self._json(
            "POST", "/api/v1/projects", Project, body={"tenant_id": str(tenant_id), "name": name}
        )

    def projects(self, tenant_id: UUID) -> Iterator[Project]:
        offset: int | None = 0
        while offset is not None:
            page = self._json(
                "GET",
                "/api/v1/projects",
                ProjectPage,
                params={"tenant_id": str(tenant_id), "offset": offset, "limit": 100},
                retry=True,
            )
            yield from page.items
            if page.next_offset is not None and page.next_offset <= offset:
                raise SDKError("SDK_CURSOR_STALLED")
            offset = page.next_offset

    def create_model(self, project_id: UUID, name: str, dimension: int) -> CreatedModel:
        return self._json(
            "POST",
            self._project(project_id) + "/models",
            CreatedModel,
            body={"name": name, "dimension": dimension},
        )

    def save_revision(
        self,
        project_id: UUID,
        branch_id: UUID,
        source_document: str,
        source_profile: str,
        *,
        branch_etag: str,
        base_revision_id: UUID | None = None,
        draft_id: UUID | None = None,
        draft_etag: str | None = None,
        on_draft: Callable[[SavedDraft], None] | None = None,
    ) -> Publication:
        if (draft_id is None) != (draft_etag is None):
            raise SDKError("SDK_DRAFT_PRECONDITION_REQUIRED")
        path = self._project(project_id) + f"/branches/{branch_id}"
        body = {
            "source_document": source_document,
            "source_profile": source_profile,
            "base_revision_id": str(base_revision_id) if base_revision_id else None,
        }
        draft = self._json(
            "PUT" if draft_id else "POST",
            path + f"/drafts/{draft_id}" if draft_id else path + "/drafts",
            SavedDraft,
            body=body,
            headers={"If-Match": draft_etag} if draft_etag else None,
        )
        if on_draft is not None:
            on_draft(draft)  # Caller can persist ID/ETag before the publication request.
        return self._json(
            "POST",
            path + "/revisions",
            Publication,
            body={**body, "draft_id": str(draft.draft.draft_id), "draft_etag": draft.etag},
            headers={"If-Match": branch_etag},
        )

    def validate(
        self, project_id: UUID, revision_id: UUID, settings: CompileSettings | None = None
    ) -> ValidationReport:
        return self._json(
            "POST",
            self._project(project_id) + f"/revisions/{revision_id}/validation",
            ValidationReport,
            body=(settings or CompileSettings()).model_dump(mode="json"),
        )

    def check_connections(
        self, project_id: UUID, revision_id: UUID, settings: ConnectionCheckSettings | None = None
    ) -> ConnectionCheckResult:
        result = self._json(
            "POST",
            self._project(project_id) + f"/revisions/{revision_id}/connection-check",
            ConnectionCheckResult,
            body=(settings or ConnectionCheckSettings()).model_dump(mode="json"),
            retry=True,
        )
        body = result.model_dump(mode="json", exclude={"report_hash"})
        expected = (
            "sha256:"
            + hashlib.sha256(
                json.dumps(
                    body, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
                ).encode()
            ).hexdigest()
        )
        if result.revision_id != revision_id or result.report_hash != expected:
            raise SDKError("SDK_RESPONSE_INVALID")
        return result

    def mesh_capabilities(self, project_id: UUID, revision_id: UUID) -> MeshCapabilities:
        return self._json(
            "GET",
            self._project(project_id) + f"/revisions/{revision_id}/mesh-capabilities",
            MeshCapabilities,
            retry=True,
        )

    def validate_mesh(
        self, project_id: UUID, revision_id: UUID, settings: MeshSettings | None = None
    ) -> MeshBuildResult:
        return self._json(
            "POST",
            self._project(project_id) + f"/revisions/{revision_id}/mesh-validation",
            MeshBuildResult,
            body=(settings or MeshSettings()).model_dump(mode="json"),
            retry=True,
        )

    def publish_mesh(
        self, project_id: UUID, revision_id: UUID, settings: MeshSettings | None = None
    ) -> PublishedMesh:
        return self._json(
            "POST",
            self._project(project_id) + f"/revisions/{revision_id}/meshes",
            PublishedMesh,
            body=(settings or MeshSettings()).model_dump(mode="json"),
        )

    def create_plan(self, project_id: UUID, revision_id: UUID, request: PlanInput) -> FrozenPlan:
        return self._json(
            "POST",
            self._project(project_id) + "/analysis-plans",
            FrozenPlan,
            body={"revision_id": str(revision_id), "request": request.model_dump(mode="json")},
        )

    def submit(self, project_id: UUID, plan: FrozenPlan, *, idempotency_key: str) -> JobResponse:
        if not 8 <= len(idempotency_key) <= 128:
            raise SDKError("SDK_IDEMPOTENCY_KEY_INVALID")
        return self._json(
            "POST",
            self._project(project_id) + "/analysis-jobs",
            JobResponse,
            body={"plan_id": str(plan.plan.plan_id), "expected_plan_hash": plan.plan.plan_hash},
            headers={"Idempotency-Key": idempotency_key},
            retry=True,
        )

    def job(self, project_id: UUID, job_id: UUID) -> JobResponse:
        return self._json(
            "GET", self._project(project_id) + f"/analysis-jobs/{job_id}", JobResponse, retry=True
        )

    def export_results(
        self, project_id: UUID, result_id: UUID, request: ExportRequest, *, idempotency_key: str
    ) -> ExportStatus:
        if re.fullmatch(r"[A-Za-z0-9._:-]{8,128}", idempotency_key) is None:
            raise SDKError("SDK_IDEMPOTENCY_KEY_INVALID")
        return self._json(
            "POST",
            self._project(project_id) + f"/results/{result_id}/exports",
            ExportStatus,
            body=request.model_dump(mode="json"),
            headers={"Idempotency-Key": idempotency_key},
            retry=True,
        )

    def export_status(self, project_id: UUID, job_id: UUID) -> ExportStatus:
        return self._json(
            "GET", self._project(project_id) + f"/export-jobs/{job_id}", ExportStatus, retry=True
        )

    def jobs(self, project_id: UUID) -> Iterator[AnalysisJob]:
        cursor = None
        while True:
            page = self._json(
                "GET",
                self._project(project_id) + "/analysis-jobs",
                JobPage,
                params={"limit": 100, **({"cursor": cursor} if cursor else {})},
                retry=True,
            )
            yield from page.items
            if page.next_cursor is None:
                return
            if cursor == page.next_cursor:
                raise SDKError("SDK_CURSOR_STALLED")
            cursor = page.next_cursor

    def events(self, project_id: UUID, job_id: UUID, *, after: int = 0) -> EventPage:
        return self._json(
            "GET",
            self._project(project_id) + f"/analysis-jobs/{job_id}/event-history",
            EventPage,
            params={"after": after, "limit": 100},
            retry=True,
        )

    def wait(
        self,
        project_id: UUID,
        job_id: UUID,
        *,
        timeout: float = 300,
        cancel_event: Event | None = None,
        poll_seconds: float = 1,
    ) -> JobResponse:
        if not math.isfinite(timeout) or timeout <= 0 or not 0.05 <= poll_seconds <= 30:
            raise SDKError("SDK_LIMIT_INVALID")
        deadline = time.monotonic() + timeout
        while True:
            value = self._json(
                "GET",
                self._project(project_id) + f"/analysis-jobs/{job_id}",
                JobResponse,
                retry=True,
                deadline=deadline,
                cancel=cancel_event,
            )
            if value.state in TERMINAL:
                if value.state != "succeeded":
                    raise SDKError("JOB_" + value.state.upper())
                return value
            self._pause(min(poll_seconds, max(0, deadline - time.monotonic())), cancel_event)

    def cancel(self, project_id: UUID, job_id: UUID) -> JobResponse:
        return self._json(
            "POST",
            self._project(project_id) + f"/analysis-jobs/{job_id}/cancel",
            JobResponse,
            body={},
            retry=True,
        )

    def summary(self, project_id: UUID, *, job_id: UUID) -> ResultOverview:
        return self._json(
            "GET",
            self._project(project_id) + f"/analysis-jobs/{job_id}/result",
            ResultOverview,
            retry=True,
        )

    def manifest(self, project_id: UUID, result_id: UUID) -> ResultManifest:
        return self._json(
            "GET",
            self._project(project_id) + f"/results/{result_id}/manifest",
            ResultManifest,
            retry=True,
        )

    def query_results(
        self, project_id: UUID, result_id: UUID, query: ResultQuery
    ) -> Iterator[ResultField]:
        cursor = query.cursor
        while True:
            body = query.model_copy(update={"cursor": cursor}).model_dump(mode="json")
            page = self._json(
                "POST",
                self._project(project_id) + f"/results/{result_id}/queries",
                ResultSlice,
                body=body,
                retry=True,
            )
            yield from page.rows
            if page.next_cursor is None:
                return
            if page.next_cursor == cursor:
                raise SDKError("SDK_CURSOR_STALLED")
            cursor = page.next_cursor

    def query_envelopes(
        self, project_id: UUID, result_id: UUID, query: EnvelopeQuery
    ) -> Iterator[EnvelopeComponent]:
        cursor = query.cursor
        while True:
            page = self._json(
                "POST",
                self._project(project_id) + f"/results/{result_id}/envelope-queries",
                EnvelopeSlice,
                body=query.model_copy(update={"cursor": cursor}).model_dump(mode="json"),
                retry=True,
            )
            yield from page.rows
            if page.next_cursor is None:
                return
            if page.next_cursor == cursor:
                raise SDKError("SDK_CURSOR_STALLED")
            cursor = page.next_cursor

    def download_artifact(
        self,
        project_id: UUID,
        artifact_id: UUID,
        destination: Path,
        *,
        max_bytes: int = 268_435_456,
    ) -> Path:
        path = self._project(project_id) + f"/artifacts/{artifact_id}"
        descriptor = self._json("GET", path, ArtifactDescriptor, retry=True)
        if (
            descriptor.byte_length is None
            or descriptor.byte_length > max_bytes
            or descriptor.checksum is None
        ):
            raise SDKError("SDK_DOWNLOAD_TOO_LARGE")
        destination = Path(destination)
        if type(max_bytes) is not int or max_bytes <= 0:
            raise SDKError("SDK_LIMIT_INVALID")
        if destination.exists():
            raise SDKError("SDK_DESTINATION_EXISTS")
        temporary: Path | None = None
        started = time.monotonic()
        try:
            with tempfile.NamedTemporaryFile(dir=destination.parent, delete=False) as output:
                temporary = Path(output.name)
                checksum, count = hashlib.sha256(), 0
                with self._client.stream(
                    "GET", path + "/download", headers=self._headers(), timeout=self.timeout
                ) as response:
                    if response.status_code != 200:
                        raise SDKError(
                            "SDK_DOWNLOAD_REJECTED",
                            response.status_code,
                            response.headers.get("X-Request-ID"),
                        )
                    for chunk in response.iter_bytes(65536):
                        if time.monotonic() - started > 300:
                            raise SDKError("SDK_DOWNLOAD_TIMEOUT")
                        count += len(chunk)
                        if count > descriptor.byte_length or count > max_bytes:
                            raise SDKError("SDK_DOWNLOAD_TOO_LARGE")
                        checksum.update(chunk)
                        output.write(chunk)
                if (
                    count != descriptor.byte_length
                    or "sha256:" + checksum.hexdigest() != descriptor.checksum
                ):
                    raise SDKError("SDK_DOWNLOAD_INCOMPLETE")
                output.flush()
                os.fsync(output.fileno())
            # Exclusive destination creation; never replace an existing user file.
            os.link(temporary, destination)
            return destination
        except httpx.TransportError:
            raise SDKError("SDK_DOWNLOAD_INCOMPLETE") from None
        except FileExistsError:
            raise SDKError("SDK_DESTINATION_EXISTS") from None
        except OSError:
            raise SDKError("SDK_FILESYSTEM_ERROR") from None
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
