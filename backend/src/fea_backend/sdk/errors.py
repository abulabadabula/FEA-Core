class SDKError(Exception):
    """Stable safe error: never includes response input, credentials or request URLs."""

    def __init__(self, code: str, status: int | None = None, trace_id: str | None = None) -> None:
        self.code, self.status, self.trace_id = code, status, trace_id
        super().__init__(code)
