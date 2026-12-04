"""No hosted calls. Cloud handoff must follow confirmed Sandbox resource release."""

from contextlib import contextmanager
from datetime import UTC, datetime
from types import SimpleNamespace
from uuid import uuid4

import pytest

from fea_backend.errors import BackendError
from fea_backend.workers.cloud import runtime
from fea_backend.workers.cloud.messages import QueueDelivery
from fea_backend.workers.cloud.sandbox import SandboxExecutor


@pytest.mark.parametrize("cleaned", [False, True])
def test_cloud_continuation_waits_for_confirmed_cleanup(monkeypatch, cleaned):
    events = []
    released = False
    job, run, project = uuid4(), uuid4(), uuid4()
    identity = object()

    class Queue:
        def completed_run(self, _job):
            return (run, identity, project) if released else None

        def reap(self, **kwargs): pass
        def admit_consumer(self, *args): return True
        def claim_notified(self, *args): return object()

        def release_sandbox(self, lease):
            nonlocal released
            events.append("release")
            released = True

    executor = object.__new__(SandboxExecutor)

    def execute(lease, **_):
        events.append("run")
        executor.cleanup_confirmed = cleaned

    worker = SimpleNamespace(
        jobs=SimpleNamespace(check_execution=lambda *args: None),
        numerical_executor=executor, worker_id=uuid4(),
        run_claimed=execute,
    )

    @contextmanager
    def parent(settings):
        yield worker, Queue()

    class Runs:
        def __init__(self, jobs): pass
        def advance(self, who, where, which):
            assert (who, where, which) == (identity, project, run)
            events.append("advance")
            return None

    monkeypatch.setattr(runtime, "parent_worker", parent)
    monkeypatch.setattr("fea_backend.application.jobs.runs.RunService", Runs)
    runtime.consume(SimpleNamespace(cloud_snapshot_id="snapshot"), job, 1)
    assert events == (["run", "release", "advance"] if cleaned else ["run"])


def test_revoked_continuation_is_durably_paused(monkeypatch):
    run, project = uuid4(), uuid4()
    paused = []

    class Runs:
        def __init__(self, jobs): pass
        def advance(self, *args):
            raise BackendError("AUTH_INVALID", "Expired identity")

    monkeypatch.setattr("fea_backend.application.jobs.runs.RunService", Runs)
    queue = SimpleNamespace(pause_run=lambda *args: paused.append(args))
    assert runtime.next_run_task(SimpleNamespace(jobs=object()), queue, run, object(), project) is None
    assert paused == [(run, "AUTH_INVALID")]


@pytest.mark.parametrize("path", ["inline", "deadline", "redelivery", "retry_wait"])
def test_run_consumes_only_its_durable_successor(monkeypatch, path):
    anchor, second, third, run, project = (uuid4() for _ in range(5))
    principal = object()
    jobs = [anchor, second, third]
    completed = [anchor] if path == "redelivery" else []
    claims, timings, notifications, recovered = [], [], [], []
    tick = 0.0

    class Queue:
        def completed_run(self, job):
            return (run, principal, project) if job in completed else None

        def reap(self, **kwargs): pass
        def recover_run_tail(self, job): recovered.append(job)
        def admit_consumer(self, job, generation, snapshot):
            assert (generation, snapshot) == (1, "snapshot")
            claims.append(job)
            return True

        def claim_notified(self, worker_id, check, job, generation):
            return job

        def release_sandbox(self, job):
            nonlocal tick
            completed.append(job)
            tick += runtime.INLINE_START_WINDOW_SECONDS if path == "deadline" else 20

    executor = object.__new__(SandboxExecutor)

    def execute(job, *, queue_timing, handoff_ms):
        assert executor.cleanup_confirmed
        timings.append((queue_timing, handoff_ms))

    worker = SimpleNamespace(
        worker_id=uuid4(), jobs=SimpleNamespace(check_execution=lambda *args: None),
        numerical_executor=executor, run_claimed=execute,
    )

    @contextmanager
    def parent(settings):
        yield worker, Queue()

    def advance(worker, queue, current_run, identity, project_id):
        nonlocal tick
        assert (current_run, identity, project_id) == (run, principal, project)
        tick += 0.2
        if len(completed) == len(jobs):
            return None
        return SimpleNamespace(
            job_id=jobs[len(completed)],
            state="retry_wait" if path == "retry_wait" else "queued",
        )

    monkeypatch.setattr(runtime, "parent_worker", parent)
    monkeypatch.setattr(runtime, "next_run_task", advance)
    monkeypatch.setattr(runtime, "perf_counter", lambda: tick)
    monkeypatch.setattr("fea_backend.workers.cloud.messages.perf_counter", lambda: tick)
    monkeypatch.setattr(
        "fea_backend.workers.cloud.dispatch.deliver",
        lambda service, identity, job, settings, *, require_send: notifications.append(
            (job.job_id, require_send)
        ),
    )
    now = datetime.now(UTC)
    runtime.consume(
        SimpleNamespace(cloud_snapshot_id="snapshot"), anchor, 1,
        QueueDelivery(now, now, 0, 2 if path == "redelivery" else 1),
    )
    if path == "redelivery":
        assert recovered == [anchor]
        assert claims == [second, third]
        assert timings[0] == (None, None)
    else:
        assert recovered == []
        assert timings[0][0].delivery_count == 1
        assert timings[0][1] is None
    if path in {"deadline", "retry_wait"}:
        assert claims == [anchor]
        assert notifications == [(second, True)]
    else:
        assert completed == jobs
        assert notifications == []
        assert timings[-1][0] is None
        assert timings[-1][1] == pytest.approx(200)
