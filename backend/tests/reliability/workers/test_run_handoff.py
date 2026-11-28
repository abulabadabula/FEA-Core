"""No hosted calls. Cloud handoff must follow confirmed Sandbox resource release."""

from contextlib import contextmanager
from types import SimpleNamespace
from uuid import uuid4

import pytest

from fea_backend.errors import BackendError
from fea_backend.workers.cloud import runtime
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
    executor.cleanup_confirmed = cleaned
    worker = SimpleNamespace(
        jobs=SimpleNamespace(check_execution=lambda *args: None),
        numerical_executor=executor, worker_id=uuid4(),
        run_claimed=lambda lease, **_: events.append("run"),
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
    queue = SimpleNamespace(completed_run=lambda job: (run, object(), project),
                            pause_run=lambda *args: paused.append(args))
    assert runtime.continue_run(SimpleNamespace(jobs=object()), queue, object(), uuid4())
    assert paused == [(run, "AUTH_INVALID")]
