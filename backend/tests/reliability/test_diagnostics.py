"""GIL-held diagnostics omit private state while real threads churn Python frames."""

from concurrent.futures import ThreadPoolExecutor
from io import StringIO

from scripts.pytest_diagnostics import snapshot


def test_diagnostic_snapshots_are_bounded_and_omit_locals_and_absolute_paths():
    private = "PRIVATE_DIAGNOSTIC_TOKEN_DO_NOT_EMIT"

    def churn():
        for _ in range(250):
            namespace = {}
            exec("def f(n):\n return f(n-1) if n else 1", namespace)
            assert namespace["f"](20) == 1

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(churn) for _ in range(3)]
        stream = StringIO()
        for _ in range(20):
            snapshot(stream)
        for future in futures:
            future.result(timeout=10)
    output = stream.getvalue()
    assert "test_diagnostics.py:" in output
    assert private not in output and "C:\\Users\\" not in output and "/home/" not in output
    assert 0 < len(output) < 262144
