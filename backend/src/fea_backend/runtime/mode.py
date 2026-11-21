"""Resolve server execution independently from authentication profiles."""

import os
from collections.abc import Mapping
from typing import Literal

RuntimeMode = Literal["auto", "windows_worker", "vercel", "modeling_only"]
ExecutionMode = Literal["windows_worker", "vercel", "modeling_only"]


def resolve_mode(
    mode: RuntimeMode = "auto",
    *,
    environment: Mapping[str, str] | None = None,
    platform: str | None = None,
) -> ExecutionMode:
    env = os.environ if environment is None else environment
    host = os.name if platform is None else platform
    if mode != "auto":
        if mode == "windows_worker" and host != "nt":
            raise ValueError("CONFIG_RUNTIME_MODE: Windows worker requires native Windows")
        return mode
    if env.get("VERCEL") == "1" and env.get("VERCEL_ENV") in {"preview", "production"}:
        return "vercel"
    # Incomplete Vercel/dev environments must not accidentally start local workers.
    if env.get("VERCEL") == "1":
        return "modeling_only"
    return "windows_worker" if host == "nt" else "modeling_only"
