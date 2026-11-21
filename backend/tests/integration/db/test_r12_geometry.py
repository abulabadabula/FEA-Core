"""Frozen compiled mapping over real PG/HTTP/SDK, including legacy reads."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import update

from fea_backend.domain.execution import PublishedModalResult
from fea_backend.domain.modal_geometry import ModalGeometryOverview
from fea_backend.infrastructure.db.mappings import CredentialRow
from fea_backend.infrastructure.identity.tokens import token_digest
from fea_backend.sdk import FEAClient
from tests.integration.db.test_http_streams import network as network
from tests.integration.db.test_r11_modal import http as http
from tests.integration.db.test_r11_modal import jobs as jobs
from tests.integration.db.test_r11_modal import modal_store as modal_store
from tests.integration.db.test_r11_modal import pipeline as pipeline
from tests.integration.db.test_r11_modal import registry as registry
from tests.integration.db.test_r11_modal import submit

pytestmark = [pytest.mark.postgres, pytest.mark.windows_process]


def test_compiled_geometry_authorization_and_sdk(http, pipeline, network, admin_engine):
    client, headers, worker, _ = http
    prefix, _, plan, _ = submit(http, pipeline, "rigid-ends")
    value = worker.tick()
    assert isinstance(value, PublishedModalResult), value
    endpoint = prefix + f"/results/{value.result_id}/modal-geometry"
    response = client.get(endpoint, headers=headers[0])
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    packet = ModalGeometryOverview.model_validate(response.json())
    assert packet.geometry.model_dump(mode="json") == plan["execution"]["modal"]["geometry"]
    assert packet.geometry_hash == value.header.geometry_checksum == packet.geometry.checksum()
    assert len(packet.geometry.rigid_links) == 2
    assert sum(n.generated_for_member is not None for n in packet.geometry.nodes) == 2
    assert client.get(endpoint, headers=headers[2]).status_code == 404
    assert (
        client.get(
            endpoint.replace(str(value.project_id), str(pipeline[3][1].project_id)),
            headers=headers[0],
        ).status_code
        == 404
    )
    token = headers[0]["Authorization"].removeprefix("Bearer ")
    with FEAClient(str(network[0].base_url).rstrip("/"), token) as sdk:
        assert sdk.modal_geometry(pipeline[3][0].project_id, value.result_id) == packet
    # Readers do not need access to the plan; they read the stored publication.
    with admin_engine.begin() as conn:
        conn.execute(
            update(CredentialRow)
            .where(CredentialRow.token_hash == token_digest(token))
            .values(scopes=["model:read", "results:read"])
        )
    assert (
        client.get(prefix + f"/analysis-plans/{plan['plan_id']}", headers=headers[0]).status_code
        == 403
    )
    assert client.get(endpoint, headers=headers[0]).json() == response.json()
    with admin_engine.begin() as conn:
        conn.execute(
            update(CredentialRow)
            .where(CredentialRow.token_hash == token_digest(token))
            .values(revoked_at=datetime.now(UTC))
        )
    assert client.get(endpoint, headers=headers[0]).status_code == 401


def test_legacy_publication_without_geometry_reads_without_recompile(http, pipeline, monkeypatch):
    client, headers, worker, _ = http
    prefix, _, _, _ = submit(http, pipeline)
    publish = worker.publisher.publish

    def legacy_publication(token, check, header, *args):
        # Simulate the pre-S2 publisher, retaining the real immutable publication transaction.
        legacy = header.model_copy(
            update={"geometry": None, "geometry_checksum": None, "mass_evidence": None}
        )
        return publish(token, check, legacy, *args)

    monkeypatch.setattr(worker.publisher, "publish", legacy_publication)
    value = worker.tick()
    assert isinstance(value, PublishedModalResult), value
    assert "geometry" not in value.header.model_dump(mode="json")
    response = client.get(prefix + f"/results/{value.result_id}/modal-geometry", headers=headers[0])
    assert response.status_code == 200, response.text
    assert response.json()["geometry"] is None and response.json()["geometry_hash"] is None
    context = client.get(prefix + f"/results/{value.result_id}/modal-context", headers=headers[0])
    assert context.status_code == 200 and context.json()["mass"] is None
    trace = client.post(
        prefix + f"/results/{value.result_id}/modal-contributions", headers=headers[0], json={}
    )
    assert trace.status_code == 422 and trace.json()["code"] == "MODAL_CONTEXT_UNAVAILABLE"
