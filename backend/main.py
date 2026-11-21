"""Protected Preview-only, fixed synthetic native-2d Sandbox SDK acceptance."""

import hmac
import os
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)


@app.post("/probe-queue")
async def queue_probe(authorization: str = Header(default="")) -> dict[str, object]:
    token = os.environ.get("FEA_CLOUD_PROBE_TOKEN", "")
    if not token or not hmac.compare_digest(authorization, "Bearer " + token):
        raise HTTPException(401)
    import anyio
    from vercel.queue import send
    from queues.acceptance import Probe, topic

    nonce = uuid4()
    try:
        with anyio.fail_after(5):
            await send(topic, Probe(nonce=nonce), idempotency_key=str(nonce), retention=300)
        return {"status": "sent", "nonce": str(nonce)}
    except Exception as exc:
        return {
            "status": "failed", "code": type(exc).__name__,
            "deployment_id_present": bool(os.environ.get("VERCEL_DEPLOYMENT_ID")),
            "region_present": bool(os.environ.get("VERCEL_REGION")),
        }


@app.post("/probe-sdk-info")
def sdk_info(authorization: str = Header(default="")) -> dict[str, object]:
    token = os.environ.get("FEA_CLOUD_PROBE_TOKEN", "")
    if not token or not hmac.compare_digest(authorization, "Bearer " + token):
        raise HTTPException(401)
    import urllib.request
    import urllib.error
    from vercel.oidc.credentials import get_credentials

    try:
        credentials = get_credentials()
    except Exception:
        return {"status": "failed", "code": "OIDC_UNAVAILABLE"}
    result = {
        "project_matches": credentials.project_id == "prj_LIuwmpxX68D4XqOmMJgHZMa5gvxk",
        "team_matches": credentials.team_id == "team_4NhRaHsPlYDeSze39lzv2AyB",
    }
    if not all(result.values()):
        return result
    from fea_backend.solvers.native.adapter import NativeAdapter
    from fea_backend.solvers.native.verification import verification_report
    from fea_backend.postprocessing.version import implementation_hash
    from fea_backend.solvers.registry import production_registry
    result["native_report"] = verification_report(NativeAdapter())
    result["native_receipt"] = production_registry(("native-2d",)).available()[0].verification.model_dump()
    result["postprocessing_hash"] = implementation_hash()
    for origin in ("https://vercel.com/api", "https://api.vercel.com"):
        request = urllib.request.Request(
            origin + "/v2/sandboxes?projectId=" + credentials.project_id
            + "&teamId=" + credentials.team_id,
            headers={"Authorization": "Bearer " + credentials.token},
        )
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                result[origin] = response.status
        except urllib.error.HTTPError as exc:
            result[origin] = exc.code
            exc.close()
        except Exception:
            result[origin] = "unavailable"
    return result


@app.post("/probe-sandbox")
def probe(authorization: str = Header(default="")) -> dict[str, object]:
    token = os.environ.get("FEA_CLOUD_PROBE_TOKEN", "")
    if not token or not hmac.compare_digest(authorization, "Bearer " + token):
        raise HTTPException(401)
    from fea_backend.application.analysis_plans.planner import Planner
    from fea_backend.application.result_queries.codec import read_file_rows
    from fea_backend.domain.contracts import PlanInput
    from fea_backend.domain.execution import ProcessLimits, SolveContext
    from fea_backend.domain.models import CanonicalModel
    from fea_backend.domain.planning import ResourceLimits
    from fea_backend.domain.serialization import content_hash
    from fea_backend.errors import BackendError
    from fea_backend.solvers.native.verification import benchmark_model
    from fea_backend.solvers.registry import production_registry
    from fea_backend.workers.cloud.sandbox import SandboxExecutor

    started = time.monotonic()
    registry = production_registry(("native-2d",))
    model = CanonicalModel.model_validate(benchmark_model())
    request = PlanInput.model_validate(
        {
            "analysis": {
                "kind": "linear_static",
                "case_ids": ["case:1"],
                "output_fields": ["nodal_translation", "support_force", "member_force"],
                "wall_time_seconds": 30.0,
                "memory_mib": 512.0,
            },
            "solver": {"mode": "auto", "allowed_engines": ["native-2d"]},
            "settings": {"postprocessing": {}},
        }
    )
    preview = Planner(registry).preview(model, uuid4(), content_hash(model), request, ResourceLimits())
    if preview.plan is None:
        return {"status": "failed", "code": "PLAN_UNAVAILABLE"}
    context = SolveContext(
        model=model,
        plan=preview.plan,
        attempt_id=uuid4(),
        result_id=uuid4(),
        limits=ProcessLimits(
            wall_seconds=30, cpu_seconds=25, memory_mib=512, output_bytes=1048576
        ),
    )
    try:
        with tempfile.TemporaryDirectory(prefix="fea-sdk-probe-") as temporary:
            directory = Path(temporary) / "attempt"
            header, measured = SandboxExecutor("snap_UBTu9HnkDcL37UHcU6QuyJvEwj3B")(
                context, directory
            )
            rows = list(
                read_file_rows(
                    directory / "output/fields.bin", header.fields_index, header.field_rows
                )
            )
            tip = next(
                r for r in rows if r.field == "nodal_translation" and r.entity_id == "node:j"
            )
            return {
                "status": "passed",
                "quality": header.quality,
                "tip_uy_m": tip.components[1],
                "measurements": measured.model_dump(mode="json"),
                "elapsed_ms": int((time.monotonic() - started) * 1000),
                "verification": preview.plan.execution.verification.model_dump(mode="json"),
            }
    except BackendError as exc:
        return {"status": "failed", "code": exc.code}
    except Exception:
        return {"status": "failed", "code": "SDK_PROBE_FAILED"}
