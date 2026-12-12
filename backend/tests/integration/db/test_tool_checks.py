"""Project check snapshots through HTTP and forced RLS on disposable PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, text

from fea_backend.api.app import create_app
from fea_backend.config import Settings
from fea_backend.domain.security import ACTIONS
from fea_backend.infrastructure.db.mappings import CredentialRow
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from fea_backend.infrastructure.identity.tokens import issue_token, token_digest

pytestmark = pytest.mark.postgres


def test_checks_allocate_once_per_call_and_stay_in_project(
    scopes,
    make_graph,
    admin_engine,
    app_url,
    app_engine,
    tmp_path,
):
    project, other_project, foreign_project = scopes
    for scope in scopes:
        make_graph(scope)

    def credential(scope, actions):
        token = issue_token()
        with admin_engine.begin() as conn:
            conn.execute(
                insert(CredentialRow).values(
                    id=uuid4(),
                    user_id=scope.principal_id,
                    tenant_id=scope.tenant_id,
                    kind="local",
                    token_hash=token_digest(token),
                    scopes=sorted(actions),
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                )
            )
        return {"Authorization": "Bearer " + token}

    owner = credential(project, ACTIONS)
    reader = credential(project, {"model:read"})
    foreign = credential(foreign_project, ACTIONS)
    app = create_app(Settings(database_url=app_url, data_dir=tmp_path))
    path = f"/api/v1/projects/{project.project_id}/tool-checks"
    other_path = f"/api/v1/projects/{other_project.project_id}/tool-checks"
    key = str(uuid4())
    payload = {
        "tool_id": "section-properties",
        "target_kind": "component",
        "target_reference": " B-12 ",
        "input_version": 1,
        "inputs": {"shape": "rectangle", "dimensions": [80, 120], "unit": "mm"},
    }

    with TestClient(app, base_url="http://127.0.0.1") as client:

        def record(request_id=key, body=payload, target=path, auth=owner):
            return client.post(target, json=body, headers={**auth, "Idempotency-Key": request_id})

        first = record()
        assert first.status_code == 201, first.text
        assert first.json()["number"] == 1
        assert first.json()["target_reference"] == "B-12"
        assert first.json()["inputs"] == payload["inputs"]
        assert record().json() == first.json()
        assert record(body={**payload, "inputs": {"shape": "circle"}}).status_code == 409
        assert record(body={**payload, "tool_id": "unregistered"}).status_code == 422
        assert record(body={**payload, "inputs": {"size": "x" * 65536}}).status_code == 413
        assert record(auth=reader).status_code == 403
        assert client.get(path + "/1", headers=foreign).status_code == 404
        assert client.get(other_path + "/1", headers=owner).status_code == 404
        assert record(target=other_path).json()["number"] == 1

        keys = [str(uuid4()) for _ in range(3)]
        with ThreadPoolExecutor(max_workers=4) as executor:
            responses = list(executor.map(record, [*keys, keys[0]]))
        assert all(response.status_code == 201 for response in responses)
        numbers = [response.json()["number"] for response in responses]
        assert sorted(set(numbers)) == [2, 3, 4] and numbers[0] == numbers[3]
        response = client.get(path + "?limit=2", headers=reader)
        assert response.headers["Cache-Control"] == "private, no-store"
        page = response.json()
        assert page["can_create"] is False
        assert [item["number"] for item in page["items"]] == [4, 3]
        assert "inputs" not in page["items"][0]
        older = client.get(path + f"?before={page['next_before']}", headers=owner).json()
        assert [item["number"] for item in older["items"]] == [2, 1]
        assert client.get(path + "/1", headers=reader).json() == first.json()

    with PostgresUnitOfWork(app_engine, other_project) as uow:
        assert (
            uow.agent_connection().scalar(
                text("SELECT count(*) FROM fea.project_tool_checks WHERE project_id=:id"),
                {"id": project.project_id},
            )
            == 0
        )
