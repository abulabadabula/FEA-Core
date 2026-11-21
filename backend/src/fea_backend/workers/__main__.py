"""M14 local entry point. M17 will integrate this with the main fea CLI profile."""

from fea_backend.workers.runner.direct_history_task import DirectRunner
from fea_backend.infrastructure.db.direct_history import PostgresDirectPublisher

import argparse
import json
import os
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from threading import Event

from pydantic import ValidationError

from fea_backend.application.analysis_plans.service import AnalysisPlanService
from fea_backend.application.artifacts.service import ArtifactService
from fea_backend.application.jobs.results import ResultService
from fea_backend.application.jobs.service import JobService
from fea_backend.application.result_queries.modal import ModalQueries
from fea_backend.application.result_queries.service import ResultQueries
from fea_backend.application.result_queries.spectra import SpectrumService
from fea_backend.application.security.service import AuthorizationService
from fea_backend.config import Settings
from fea_backend.domain.contracts import ProjectScope
from fea_backend.domain.planning import ResourceLimits
from fea_backend.errors import BackendError
from fea_backend.infrastructure.artifacts.factory import artifact_store
from fea_backend.infrastructure.db.engine import make_engine
from fea_backend.infrastructure.db.exports import PostgresExportPublisher
from fea_backend.infrastructure.db.queue import PostgresWorkerQueue
from fea_backend.infrastructure.db.results import PostgresResultPublisher
from fea_backend.infrastructure.db.spectrum import PostgresSpectrumPublisher
from fea_backend.infrastructure.db.uow import PostgresUnitOfWork
from fea_backend.infrastructure.identity.store import PostgresIdentityStore
from fea_backend.runtime.services import ServiceLease
from fea_backend.solvers.registry import production_registry
from fea_backend.workers.runner.exports import ExportRunner
from fea_backend.workers.runner.spectrum_csv_task import SpectrumCSVRunner
from fea_backend.workers.runner.spectrum_task import SpectrumRunner
from fea_backend.workers.runner.history_task import HistoryRunner
from fea_backend.infrastructure.db.history import PostgresHistoryPublisher
from fea_backend.workers.runner.pdelta_task import PDeltaRunner
from fea_backend.infrastructure.db.pdelta import PostgresPDeltaPublisher
from fea_backend.workers.runner.unilateral_task import AxialRunner
from fea_backend.workers.runner.material_static_task import MaterialStaticRunner
from fea_backend.infrastructure.db.unilateral import PostgresAxialPublisher
from fea_backend.infrastructure.db.material_static import PostgresMaterialStaticPublisher
from fea_backend.workers.runner.worker import Worker


def run(settings: Settings, *, once: bool, stop: Event | None = None) -> None:
    stop = stop or Event()
    if os.name != "nt":
        raise BackendError("PROCESS_ISOLATION_UNAVAILABLE", "Linux worker acceptance is pending")
    if settings.execution_mode != "windows_worker":
        raise BackendError("RUNTIME_MODE_UNAVAILABLE", "This mode does not run a Windows worker")
    if not settings.database_url or not settings.worker_database_url:
        raise BackendError("CONFIG_DATABASE", "Both application and dedicated worker URLs required")
    if settings.worker_processes * settings.blas_threads > (os.cpu_count() or 1):
        raise BackendError("CONFIG_WORKER_THREADS", "Worker/BLAS product exceeds available CPUs")
    app = make_engine(
        settings.database_url.get_secret_value(),
        pool_size=max(5, settings.worker_processes * 2),
        max_overflow=0,
    )
    queue_engine = make_engine(
        settings.worker_database_url.get_secret_value(),
        pool_size=max(5, settings.worker_processes * 2),
        max_overflow=0,
    )
    try:

        def work(scope: ProjectScope) -> PostgresUnitOfWork:
            return PostgresUnitOfWork(app, scope)

        auth = AuthorizationService(PostgresIdentityStore(app))
        registry = production_registry(settings.solver_allowlist)
        plans = AnalysisPlanService(
            auth,
            work,
            registry,
            lambda _: ResourceLimits(
                wall_time_seconds=settings.analysis_wall_time_seconds,
                memory_mib=settings.analysis_memory_mib,
                max_dofs=settings.analysis_max_dofs,
            ),
        )
        jobs = JobService(auth, work, plans, settings.queue_policy)
        queue = PostgresWorkerQueue(queue_engine, settings.queue_policy)
        store = artifact_store(settings)
        artifacts = ArtifactService(
            auth, work, lambda: store, max_bytes=settings.artifact_max_bytes
        )
        from fea_backend.application.analysis_plans.mesh_inputs import MeshInputs

        plans.mesh_inputs = MeshInputs(artifacts)
        worker = Worker(
            queue,
            jobs,
            artifacts,
            PostgresResultPublisher(queue),
            settings.data_dir / "work",
            blas_threads=settings.blas_threads,
            shutdown=stop,
            axial_runner=AxialRunner(queue, jobs, artifacts, PostgresAxialPublisher(queue),
                settings.data_dir / "work", stop),
            direct_runner=DirectRunner(queue, jobs, artifacts, PostgresDirectPublisher(queue),
                settings.data_dir / "work", stop),
            material_static_runner=MaterialStaticRunner(queue, jobs, artifacts, PostgresMaterialStaticPublisher(queue),
                settings.data_dir / "work", stop),
            pdelta_runner=PDeltaRunner(queue, jobs, artifacts, PostgresPDeltaPublisher(queue),
                settings.data_dir / "work", stop),
            history_runner=HistoryRunner(
                queue, jobs, artifacts, ModalQueries(ResultService(auth, work), artifacts),
                PostgresHistoryPublisher(queue), settings.data_dir / "work", stop,
            ),
            spectrum_runner=SpectrumRunner(
                queue,
                jobs,
                artifacts,
                ModalQueries(ResultService(auth, work), artifacts),
                PostgresSpectrumPublisher(queue),
                settings.data_dir / "work",
                stop,
            ),
            spectrum_export_runner=SpectrumCSVRunner(
                queue,
                jobs,
                artifacts,
                SpectrumService(jobs, ModalQueries(ResultService(auth, work), artifacts)),
                PostgresExportPublisher(queue),
                settings.data_dir / "work",
                stop,
            ),
            export_runner=ExportRunner(
                queue,
                jobs,
                artifacts,
                ResultQueries(ResultService(auth, work), artifacts),
                PostgresExportPublisher(queue),
                settings.data_dir / "work",
                stop,
            ),
        )
        if once:
            result = worker.tick()
            print(
                json.dumps(
                    {
                        "status": "idle" if result is None else "processed",
                        "job_id": str(result.job_id) if result else None,
                    }
                )
            )
            return
        with ServiceLease(queue_engine, "worker", store.store_id, registry) as lease:
            with ThreadPoolExecutor(max_workers=settings.worker_processes) as pool:
                pending = {pool.submit(worker.tick) for _ in range(settings.worker_processes)}
                try:
                    while not stop.is_set():
                        lease.require_live()
                        completed, pending = wait(
                            pending, timeout=0.25, return_when=FIRST_COMPLETED
                        )
                        for future in completed:
                            future.result()
                        if not stop.wait(0.25):
                            pending.update(pool.submit(worker.tick) for _ in completed)
                finally:
                    stop.set()  # stop claims and cancel/retry active children before joining
                for future in pending:
                    future.result()
    finally:
        queue_engine.dispose()
        app.dispose()


def main() -> int:
    from fea_backend.telemetry import configure_logging

    configure_logging()
    parser = argparse.ArgumentParser(
        description="Run isolated FEA worker (Windows local acceptance)"
    )
    parser.add_argument("--env-file")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    try:
        run(Settings(_env_file=args.env_file), once=args.once)
        return 0
    except BackendError as exc:
        print(json.dumps(exc.as_dict()))
    except ValidationError:
        print(json.dumps({"code": "CONFIG_INVALID", "message": "Worker configuration is invalid"}))
    except KeyboardInterrupt:
        return 130
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
