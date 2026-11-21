"""Product CLI wiring, bounded polling and orderly operator shutdown."""

import json
import os
import signal
import threading
from argparse import Namespace
from pathlib import Path
from types import FrameType

from pydantic import ValidationError

from fea_backend.config import Settings
from fea_backend.errors import BackendError
from fea_backend.telemetry import configure_logging


def _watch_stop(path: Path | None, stop: threading.Event) -> threading.Thread | None:
    if path is None:
        return None
    path = path.absolute()
    if path.exists():
        raise BackendError("STOP_FILE_EXISTS", "Choose a new absent operator stop marker")
    if not path.parent.is_dir() or any(
        part.is_symlink() or part.is_junction() for part in (*path.parents, path)
    ):
        raise BackendError("STOP_FILE_INVALID", "Stop marker requires a regular existing parent")

    def watch() -> None:
        while not stop.wait(0.1):
            if path.exists():
                stop.set()

    thread = threading.Thread(target=watch, daemon=True)
    thread.start()
    return thread


def dispatch(args: Namespace) -> int:
    try:
        if args.command == "init":
            from fea_backend.runtime.bootstrap import initialize

            url = os.environ.get(args.database_url_env)
            if args.directory is None or not url:
                raise BackendError(
                    "INIT_ARGUMENTS_REQUIRED",
                    "New directory and explicit operator database environment variable required",
                )
            print(
                json.dumps(
                    initialize(
                        args.directory, url, tuple(args.solver or ("native-2d",)), port=args.port
                    )
                )
            )
            return 0
        if args.env_file is not None and not Path(args.env_file).is_file():
            raise BackendError(
                "CONFIG_ENV_FILE_INVALID", "Explicit runtime configuration file is missing"
            )
        settings = Settings(_env_file=args.env_file)
        if args.command == "doctor":
            from fea_backend.runtime.health import diagnostics

            value = diagnostics(settings, check_services=args.check_services)
            print(json.dumps(value))
            return 0 if value["status"] == "ok" else 2
        if not settings.database_url:
            raise BackendError("CONFIG_DATABASE", "Application database configuration required")
        configure_logging()
        stop = threading.Event()
        watcher = _watch_stop(args.stop_file, stop)
        previous: dict[signal.Signals, object] = {}

        def terminate(number: int, frame: FrameType | None) -> None:
            stop.set()

        try:
            if args.command == "serve":
                import uvicorn

                from fea_backend.api.app import create_app

                server = uvicorn.Server(
                    uvicorn.Config(
                        create_app(settings),
                        host=settings.host,
                        port=settings.port,
                        access_log=False,
                        log_config=None,
                        timeout_graceful_shutdown=10,
                        forwarded_allow_ips="127.0.0.1,::1",
                    )
                )

                def stop_server() -> None:
                    stop.wait()
                    server.should_exit = True

                observer = threading.Thread(target=stop_server, daemon=True)
                observer.start()
                try:
                    server.run()
                finally:
                    stop.set()
                    observer.join(timeout=2)
                return 0 if server.started else 2
            for kind in (signal.SIGINT, signal.SIGTERM):
                previous[kind] = signal.signal(kind, terminate)
            if args.command == "worker":
                from fea_backend.workers.__main__ import run

                run(settings, once=args.once, stop=stop)
            else:
                run_scheduler(settings, stop, once=args.once, poll_seconds=args.poll_seconds)
            return 0
        finally:
            stop.set()
            for kind, handler in previous.items():
                signal.signal(kind, handler)  # type: ignore[arg-type]
            if watcher:
                watcher.join(timeout=2)
    except BackendError as exc:
        print(json.dumps({"code": exc.code}))
    except ValidationError:
        print(json.dumps({"code": "CONFIG_INVALID"}))
    except KeyboardInterrupt:
        return 130
    except Exception:
        # Operational failure diagnostics never serialize DSNs, DDL passwords or JWTs.
        print(json.dumps({"code": "RUNTIME_OPERATION_FAILED"}))
    return 2


def run_scheduler(
    settings: Settings, stop: threading.Event, *, once: bool, poll_seconds: float
) -> None:
    from fea_backend.infrastructure.artifacts.factory import artifact_store
    from fea_backend.infrastructure.db.engine import make_engine
    from fea_backend.infrastructure.db.queue import PostgresWorkerQueue
    from fea_backend.runtime.services import ServiceLease
    from fea_backend.solvers.registry import production_registry

    if not 0.1 <= poll_seconds <= 30:
        raise BackendError(
            "CONFIG_SCHEDULER_INTERVAL", "Poll interval must be between 0.1 and 30 seconds"
        )
    if settings.execution_mode != "windows_worker":
        raise BackendError("RUNTIME_MODE_UNAVAILABLE", "This mode does not run a scheduler loop")
    if not settings.worker_database_url:
        raise BackendError("CONFIG_DATABASE", "Dedicated worker database configuration required")
    engine = make_engine(
        settings.worker_database_url.get_secret_value(), pool_size=2, max_overflow=0
    )
    try:
        queue = PostgresWorkerQueue(engine, settings.queue_policy)
        if once:
            print(json.dumps({"status": "reaped", "recovered": len(queue.reap(limit=100))}))
            return
        registry = production_registry(settings.solver_allowlist)
        store = artifact_store(settings)
        with ServiceLease(engine, "scheduler", store.store_id, registry) as lease:
            while not stop.is_set():
                lease.require_live()
                queue.reap(limit=100)
                stop.wait(poll_seconds)
    finally:
        engine.dispose()
