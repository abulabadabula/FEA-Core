from fastapi import FastAPI
from fastapi.testclient import TestClient

from fea_backend.api.error_mapping import install_errors
from fea_backend.domain.models import Issue
from fea_backend.errors import BackendError


def test_blocking_section_error_precedes_warnings_before_response_limit():
    app = FastAPI()
    install_errors(app)

    @app.get("/diagnostic-test")
    def fail():
        raise BackendError(
            "REVISION_INPUT_INVALID",
            "Draft retained",
            issues=tuple(
                Issue(
                    code="UNUSED_LIBRARY_SECTION_RETAINED",
                    message="Retained",
                    pointer=f"/library/sections/{i}",
                    severity="warning",
                    stage="input",
                )
                for i in range(40)
            )
            + (
                Issue(
                    code="SECTION_PROPERTY_MISSING",
                    message="Missing J",
                    pointer="/library/sections/40/J",
                    severity="error",
                    stage="input",
                ),
            ),
        )

    with TestClient(app) as client:
        response = client.get("/diagnostic-test")
    assert response.status_code == 422
    issues = response.json()["issues"]
    assert len(issues) == 32
    assert issues[0]["code"] == "SECTION_PROPERTY_MISSING"
    assert issues[0]["severity"] == "error"
    assert issues[1]["severity"] == "warning"
