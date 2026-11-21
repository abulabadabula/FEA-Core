"""Small offline CLI; no database, solver, or network calls at import time."""

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import ValidationError

from fea_backend import __version__
from fea_backend.domain.compilation import CompileRequest, CompileSettings
from fea_backend.domain.migrations import load_canonical
from fea_backend.domain.models import Issue
from fea_backend.domain.serialization import content_hash
from fea_backend.errors import BackendError
from fea_backend.preprocessing.compiler import compile_model
from fea_backend.preprocessing.importers import import_document
from fea_backend.preprocessing.importers.frontend import PROFILES, parse_source_document
from fea_backend.preprocessing.validation import ModelValidator
from fea_backend.solvers.registry import production_registry


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="fea")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    doctor = sub.add_parser("doctor", help="Validate configuration without contacting services")
    doctor.add_argument("--env-file", default=None)
    doctor.add_argument(
        "--check-services",
        action="store_true",
        help="Probe DB/schema/storage and actual service leases",
    )
    importer = sub.add_parser("import-model", help="Normalize frontend JSON offline; no solve")
    importer.add_argument("source", type=Path)
    importer.add_argument("--profile", choices=sorted(PROFILES), required=True)
    spectrum_csv = sub.add_parser(
        "spectrum-csv", help="Convert a saved spectrum JSON exchange in a bounded local child"
    )
    spectrum_csv.add_argument("source", type=Path)
    spectrum_csv.add_argument("--output", type=Path, required=True)
    for name in ("validate-model", "compile-model"):
        command_parser = sub.add_parser(name, help="Check canonical SI input offline; no solve")
        command_parser.add_argument("source", type=Path)
        command_parser.add_argument("--settings", type=Path)
        if name == "compile-model":
            command_parser.add_argument("--revision-id", type=UUID, required=True)
    native = sub.add_parser("solve-model", help="Offline raw solve; no job/publication")
    native.add_argument(
        "--engine",
        choices=(
            "native-2d",
            "native-3d",
            "native-shell-3d",
            "native-connected-3d",
            "native-plane-2d",
            "native-equal-2d",
            "native-diaphragm-2d",
            "native-body-2d",
        ),
        default="native-2d",
    )
    native.add_argument(
        "--normalize", action="store_true", help="Run frozen shared static quality checks"
    )
    native.add_argument("source", type=Path)
    native.add_argument("--request", type=Path, required=True)
    native.add_argument("--revision-id", type=UUID, required=True)
    native.add_argument("--attempt-id", type=UUID)
    sub.add_parser(
        "connection-capabilities", help="Source connection semantics; does not enable a solver"
    )
    connection = sub.add_parser(
        "connection-check", help="Read-only bounded source connectivity and MPC inspection"
    )
    connection.add_argument("request", type=Path)
    mesh = sub.add_parser("mesh-check", help="M21 offline explicit planar mesh quality and mapping")
    mesh.add_argument("request", type=Path, help="MeshRequest JSON")
    sub.add_parser(
        "equal-capabilities", help="M22 offline interface scope; production uses native-equal-2d"
    )
    equal_solve = sub.add_parser(
        "equal-solve", help="M22 offline Equal 2D raw solve; no job/publication"
    )
    equal_solve.add_argument("request", type=Path, help="EqualSolveRequest JSON; SI")
    equal_check = sub.add_parser("equal-check", help="Independent offline Equal quality checks")
    equal_check.add_argument("request", type=Path)
    equal_check.add_argument("--result", type=Path, required=True)
    equal_check.add_argument("--policy", type=Path)
    sub.add_parser("diaphragm-capabilities", help="M22 verified offline XY diaphragm scope")
    sub.add_parser(
        "body-capabilities", help="Bounded offline Body scope; spatial solve remains closed"
    )
    body_solve = sub.add_parser("body-solve", help="Offline 2D rigid Body raw solve; SI")
    body_solve.add_argument("request", type=Path)
    body_check = sub.add_parser("body-check", help="Independent rigid Body checks")
    body_check.add_argument("request", type=Path)
    body_check.add_argument("--result", type=Path, required=True)
    body_check.add_argument("--policy", type=Path)
    diaphragm_solve = sub.add_parser("diaphragm-solve", help="Offline XY diaphragm raw solve; SI")
    diaphragm_solve.add_argument("request", type=Path)
    diaphragm_check = sub.add_parser("diaphragm-check", help="Independent XY diaphragm checks")
    diaphragm_check.add_argument("request", type=Path)
    diaphragm_check.add_argument("--result", type=Path, required=True)
    diaphragm_check.add_argument("--policy", type=Path)
    plane = sub.add_parser("plane-solve", help="M20 offline CST/Q4 raw solve; no job/publication")
    plane.add_argument(
        "request", type=Path, help="PlaneSolveRequest JSON; all model quantities in SI"
    )
    plane_check = sub.add_parser(
        "plane-check", help="Independently check portable pure CST/Q4 data offline"
    )
    plane_check.add_argument("request", type=Path)
    plane_check.add_argument("--result", type=Path, required=True)
    plane_check.add_argument("--settings", type=Path)
    initializer = sub.add_parser("init", help="Initialize a new empty local PostgreSQL database")
    initializer.add_argument("--directory", type=Path)
    initializer.add_argument("--database-url-env", default="FEA_INIT_DATABASE_URL")
    initializer.add_argument(
        "--solver",
        action="append",
        choices=(
            "native-modal-3d",
            "native-2d",
            "native-3d",
            "native-shell-3d",
            "native-connected-3d",
            "native-plane-2d",
            "native-equal-2d",
            "native-diaphragm-2d",
            "native-body-2d",
        ),
    )
    initializer.add_argument("--port", type=int, default=8000)
    for command in ("serve", "worker", "scheduler"):
        command_parser = sub.add_parser(command, help="Run the configured service")
        command_parser.add_argument("--env-file")
        command_parser.add_argument(
            "--stop-file", type=Path, help="Operator-owned stop marker; never an API parameter"
        )
        if command != "serve":
            command_parser.add_argument("--once", action="store_true")
        if command == "scheduler":
            command_parser.add_argument("--poll-seconds", type=float, default=1.0)
    for name in ("backup", "restore", "gc", "inspect-backup"):
        lifecycle = sub.add_parser(name, help="Explicit operator-only local lifecycle operation")
        if name in {"restore", "inspect-backup"}:
            lifecycle.add_argument("--source", type=Path, required=True)
        if name in {"backup", "restore"}:
            lifecycle.add_argument("--destination", type=Path, required=True)
            lifecycle.add_argument("--pg-bin", type=Path)
        if name != "inspect-backup":
            lifecycle.add_argument("--operator-url-env", default="FEA_MAINTENANCE_DATABASE_URL")
        if name in {"backup", "gc"}:
            lifecycle.add_argument("--env-file")
        if name == "restore":
            lifecycle.add_argument("--credential-id", type=UUID, required=True)
            lifecycle.add_argument("--port", type=int, default=8000)
        if name == "gc":
            lifecycle.add_argument("--tenant-id", type=UUID, required=True)
            lifecycle.add_argument("--project-id", type=UUID, required=True)
            lifecycle.add_argument("--apply", action="store_true", help="Default is dry-run")
            lifecycle.add_argument("--older-hours", type=int, default=24)
            lifecycle.add_argument("--limit", type=int, default=100)
    args = parser.parse_args(argv)
    if args.command == "spectrum-csv":
        from fea_backend.workers.runner.spectrum_export import convert_spectrum_csv

        try:
            receipt, measurements = convert_spectrum_csv(args.source, args.output)
            print(
                json.dumps(
                    {
                        "status": "converted",
                        "analysis": "response_spectrum",
                        "format": "csv",
                        "output": str(args.output),
                        "receipt": receipt.model_dump(mode="json"),
                        "measurements": measurements.model_dump(mode="json"),
                    }
                )
            )
            return 0
        except BackendError as exc:
            print(json.dumps(exc.as_dict()))
            return 2
    if args.command == "connection-capabilities":
        from fea_backend.preprocessing.connections import connection_capabilities

        print(connection_capabilities().model_dump_json())
        return 0
    if args.command == "connection-check":
        try:
            from fea_backend.domain.connections import ConnectionCheckRequest
            from fea_backend.preprocessing.connections import inspect_connections

            with args.request.open("rb") as stream:
                connection_request = ConnectionCheckRequest.model_validate(
                    parse_source_document(stream.read(10_485_761))
                )
            connection_result = inspect_connections(connection_request)
            print(connection_result.model_dump_json())
            return (
                0
                if connection_result.complete and connection_result.validation.compilation_ready
                else 2
            )
        except BackendError as exc:
            print(json.dumps(exc.as_dict()))
        except ValidationError as exc:
            print(
                json.dumps(
                    dict(code="INPUT_SCHEMA_INVALID", message=f"{exc.error_count()} invalid fields")
                )
            )
        except OSError:
            print(json.dumps(dict(code="SOURCE_READ_FAILED")))
        return 2
    if args.command == "body-capabilities":
        from fea_backend.domain.body import BodyCapabilities

        print(BodyCapabilities().model_dump_json())
        return 0
    if args.command in {"body-solve", "body-check"}:
        try:
            from fea_backend.domain.body_results import (
                BodySolveRequest,
                BodySolveResult,
            )
            from fea_backend.domain.results import QualityPolicy

            with args.request.open("rb") as stream:
                body_request = BodySolveRequest.model_validate(
                    parse_source_document(stream.read(10_485_761))
                )
            if args.command == "body-solve":
                from fea_backend.solvers.native.body import solve_body

                print(solve_body(body_request).model_dump_json())
                return 0
            from fea_backend.postprocessing.body import check_body

            with args.result.open("rb") as stream:
                body_result = BodySolveResult.model_validate(
                    parse_source_document(stream.read(67_108_865), max_bytes=67_108_864)
                )
            body_policy = QualityPolicy()
            if args.policy is not None:
                with args.policy.open("rb") as stream:
                    body_policy = QualityPolicy.model_validate(
                        parse_source_document(stream.read(1_048_577), max_bytes=1_048_576)
                    )
            checked_body = check_body(body_request, body_result, body_policy)
            print(checked_body.model_dump_json())
            return 2 if checked_body.quality.status == "failed" else 0
        except BackendError as exc:
            print(json.dumps(exc.as_dict()))
        except ValidationError as exc:
            print(
                json.dumps(
                    dict(code="INPUT_SCHEMA_INVALID", message=f"{exc.error_count()} invalid fields")
                )
            )
        except OSError:
            print(json.dumps(dict(code="SOURCE_READ_FAILED")))
        return 2
    if args.command == "diaphragm-capabilities":
        from fea_backend.domain.diaphragm import DiaphragmCapabilities

        print(DiaphragmCapabilities().model_dump_json())
        return 0
    if args.command in {"diaphragm-solve", "diaphragm-check"}:
        try:
            from fea_backend.domain.diaphragm_results import (
                DiaphragmSolveRequest,
                DiaphragmSolveResult,
            )
            from fea_backend.domain.results import QualityPolicy

            with args.request.open("rb") as stream:
                diaphragm_request = DiaphragmSolveRequest.model_validate(
                    parse_source_document(stream.read(10_485_761))
                )
            if args.command == "diaphragm-solve":
                from fea_backend.solvers.native.diaphragm import solve_diaphragm

                print(solve_diaphragm(diaphragm_request).model_dump_json())
                return 0
            from fea_backend.postprocessing.diaphragm import check_diaphragm

            with args.result.open("rb") as stream:
                diaphragm_result = DiaphragmSolveResult.model_validate(
                    parse_source_document(stream.read(67_108_865), max_bytes=67_108_864)
                )
            diaphragm_policy = QualityPolicy()
            if args.policy is not None:
                with args.policy.open("rb") as stream:
                    diaphragm_policy = QualityPolicy.model_validate(
                        parse_source_document(stream.read(1_048_577), max_bytes=1_048_576)
                    )
            checked_diaphragm = check_diaphragm(
                diaphragm_request, diaphragm_result, diaphragm_policy
            )
            print(checked_diaphragm.model_dump_json())
            return 2 if checked_diaphragm.quality.status == "failed" else 0
        except BackendError as exc:
            print(json.dumps(exc.as_dict()))
        except ValidationError as exc:
            print(
                json.dumps(
                    dict(code="INPUT_SCHEMA_INVALID", message=f"{exc.error_count()} invalid fields")
                )
            )
        except OSError:
            print(json.dumps(dict(code="SOURCE_READ_FAILED")))
        return 2
    if args.command == "equal-capabilities":
        from fea_backend.domain.equal import EqualCapabilities

        print(EqualCapabilities().model_dump_json())
        return 0
    if args.command in {"equal-solve", "equal-check"}:
        try:
            from fea_backend.domain.equal_results import EqualSolveRequest, EqualSolveResult
            from fea_backend.domain.results import QualityPolicy

            with args.request.open("rb") as stream:
                equal_request = EqualSolveRequest.model_validate(
                    parse_source_document(stream.read(10_485_761))
                )
            if args.command == "equal-solve":
                from fea_backend.solvers.native.equal import solve_equal

                print(solve_equal(equal_request).model_dump_json())
                return 0
            from fea_backend.postprocessing.equal import check_equal

            with args.result.open("rb") as stream:
                equal_result = EqualSolveResult.model_validate(
                    parse_source_document(stream.read(67_108_865), max_bytes=67_108_864)
                )
            policy = QualityPolicy()
            if args.policy is not None:
                with args.policy.open("rb") as stream:
                    policy = QualityPolicy.model_validate(
                        parse_source_document(stream.read(1_048_577), max_bytes=1_048_576)
                    )
            checked_equal = check_equal(equal_request, equal_result, policy)
            print(checked_equal.model_dump_json())
            return 2 if checked_equal.quality.status == "failed" else 0
        except BackendError as exc:
            print(json.dumps(exc.as_dict()))
        except ValidationError as exc:
            print(
                json.dumps(
                    dict(code="INPUT_SCHEMA_INVALID", message=f"{exc.error_count()} invalid fields")
                )
            )
        except OSError:
            print(json.dumps(dict(code="SOURCE_READ_FAILED")))
        return 2
    if args.command == "mesh-check":
        from fea_backend.domain.mesh import MeshRequest
        from fea_backend.preprocessing.meshing import build_mesh

        try:
            with args.request.open("rb") as stream:
                mesh_request = MeshRequest.model_validate(
                    parse_source_document(stream.read(10_485_761))
                )
            mesh_result = build_mesh(mesh_request)
            print(mesh_result.model_dump_json())
            return 0 if mesh_result.mesh is not None else 2
        except (OSError, ValidationError, BackendError) as exc:
            print(
                json.dumps(
                    dict(code=exc.code if isinstance(exc, BackendError) else "INPUT_INVALID")
                ),
                file=sys.stderr,
            )
            return 2
    if args.command in {"plane-solve", "plane-check"}:
        try:
            from fea_backend.domain.plane import (
                PlaneCheckSettings,
                PlaneSolveRequest,
                PlaneSolveResult,
            )

            with args.request.open("rb") as stream:
                plane_request = PlaneSolveRequest.model_validate(
                    parse_source_document(stream.read(10_485_761))
                )
            if args.command == "plane-solve":
                from fea_backend.solvers.native.plane import solve_plane

                print(solve_plane(plane_request).model_dump_json())
                return 0
            from fea_backend.postprocessing.plane import check_plane

            with args.result.open("rb") as stream:
                plane_raw = PlaneSolveResult.model_validate(
                    parse_source_document(stream.read(67_108_865), max_bytes=67_108_864)
                )
            plane_settings = PlaneCheckSettings()
            if args.settings is not None:
                with args.settings.open("rb") as stream:
                    plane_settings = PlaneCheckSettings.model_validate(
                        parse_source_document(stream.read(1_048_577), max_bytes=1_048_576)
                    )
            checked_plane = check_plane(plane_request, plane_raw, plane_settings)
            print(checked_plane.model_dump_json())
            return 2 if checked_plane.quality.status == "failed" else 0
        except BackendError as exc:
            print(json.dumps(exc.as_dict()))
        except ValidationError as exc:
            print(
                json.dumps(
                    {
                        "code": "INPUT_SCHEMA_INVALID",
                        "message": str(exc.error_count()) + " invalid fields",
                    }
                )
            )
        except OSError:
            print(json.dumps({"code": "SOURCE_READ_FAILED"}))
        return 2
    if args.command in {"backup", "restore", "gc", "inspect-backup"}:
        from fea_backend.runtime.lifecycle import dispatch as lifecycle_dispatch

        return lifecycle_dispatch(args)
    if args.command in {"doctor", "init", "serve", "worker", "scheduler"}:
        from fea_backend.runtime.control import dispatch

        return dispatch(args)
    if args.command == "solve-model":
        try:
            from fea_backend.application.analysis_plans.planner import (
                Planner,
                require_frozen_adapter,
            )
            from fea_backend.domain.contracts import PlanInput
            from fea_backend.domain.planning import ResourceLimits

            with args.source.open("rb") as stream:
                model = load_canonical(parse_source_document(stream.read(10_485_761)))
            with args.request.open("rb") as stream:
                request = PlanInput.model_validate(
                    parse_source_document(stream.read(1_048_577), max_bytes=1_048_576)
                )
            if args.normalize and request.settings.postprocessing is None:
                from fea_backend.domain.results import PostprocessSettings

                request = request.model_copy(
                    update={
                        "settings": request.settings.model_copy(
                            update={"postprocessing": PostprocessSettings()}
                        )
                    }
                )
            registry = production_registry((args.engine,))
            preview = Planner(registry).preview(
                model, args.revision_id, content_hash(model), request, ResourceLimits()
            )
            if preview.plan is None:
                print(preview.model_dump_json())
                return 2
            assert preview.plan.execution is not None
            compiled = compile_model(
                model,
                CompileRequest(
                    revision_id=args.revision_id,
                    revision_hash=content_hash(model),
                    settings=preview.plan.execution.settings.compiler,
                ),
            )
            assert compiled.model is not None
            adapter = require_frozen_adapter(preview.plan, compiled.model, registry).adapter
            raw = adapter.solve(
                adapter.prepare(compiled.model, preview.plan), args.attempt_id or uuid4()
            )
            if args.normalize:
                from fea_backend.domain.contracts import ResultManifest

                manifest = ResultManifest(
                    result_id=uuid4(),
                    revision_id=args.revision_id,
                    plan_id=preview.plan.plan_id,
                    attempt_id=raw.attempt_id,
                    engine=preview.plan.solver.engine,
                    engine_version=preview.plan.solver.engine_version,
                    adapter_version=preview.plan.solver.adapter_version,
                    artifacts=(),
                )
                normalized_result = adapter.normalize_results(
                    raw, manifest, model=compiled.model, plan=preview.plan
                )
                print(normalized_result.model_dump_json())
                return 2 if normalized_result.quality == "failed" else 0
            print(raw.model_dump_json())
            return 0
        except BackendError as exc:
            print(json.dumps(exc.as_dict()))
        except ValidationError:
            print(
                json.dumps(
                    {"code": "INPUT_SCHEMA_INVALID", "message": "Invalid model or solve request"}
                )
            )
        except OSError:
            print(json.dumps({"code": "SOURCE_READ_FAILED"}))
        return 2
    if args.command in {"validate-model", "compile-model"}:
        try:
            with args.source.open("rb") as stream:
                model = load_canonical(parse_source_document(stream.read(10_485_761)))
            config = CompileSettings()
            if args.settings:
                with args.settings.open("rb") as stream:
                    config = CompileSettings.model_validate(
                        parse_source_document(stream.read(1_048_577), max_bytes=1_048_576)
                    )
            if args.command == "validate-model":
                report = ModelValidator().report(model, config)
                print(report.model_dump_json())
                return 0 if report.compilation_ready else 2
            compiled_result = compile_model(
                model,
                CompileRequest(
                    revision_id=args.revision_id, revision_hash=content_hash(model), settings=config
                ),
            )
            print(compiled_result.model_dump_json())
            return 0 if compiled_result.model is not None else 2
        except OSError:
            print(json.dumps({"code": "SOURCE_READ_FAILED"}))
        except BackendError as exc:
            print(json.dumps(exc.as_dict()))
        except ValidationError as exc:
            issues = [
                Issue(
                    code="INPUT_SCHEMA_INVALID",
                    message=error["msg"],
                    stage="input",
                    pointer="/"
                    + "/".join(str(p).replace("~", "~0").replace("/", "~1") for p in error["loc"]),
                )
                for error in exc.errors(include_input=False, include_url=False)
            ]
            print(
                json.dumps(
                    {
                        "code": "INPUT_SCHEMA_INVALID",
                        "issues": [i.model_dump(mode="json") for i in issues],
                    }
                )
            )
        return 2
    if args.command == "import-model":
        try:
            with args.source.open("rb") as stream:
                source = stream.read(10_485_761)
        except OSError:
            print(json.dumps({"code": "SOURCE_READ_FAILED"}))
            return 2
        result = import_document(source, args.profile)
        print(
            json.dumps(
                {
                    "source_hash": result.source_hash,
                    "profile_version": result.profile_version,
                    "model": result.canonical_model.model_dump(mode="json")
                    if result.canonical_model is not None
                    else None,
                    "issues": [issue.model_dump(mode="json") for issue in result.issues],
                    "status": "normalized" if result.canonical_model is not None else "incomplete",
                },
                ensure_ascii=False,
                allow_nan=False,
            )
        )
        return 0 if result.canonical_model is not None else 2
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
