"""Vercel FastAPI entry point; never starts worker or scheduler loops."""

import sys
from pathlib import Path

from pydantic import ValidationError

# Vercel installs locked dependencies but does not install this src-layout project.
# Resolve relative to the deployed entry point, independently of the working directory.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from fea_backend.api.app import create_app  # noqa: E402
from fea_backend.errors import BackendError  # noqa: E402


def configured_app():
    try:
        return create_app()
    except (ValidationError, BackendError):
        # Pydantic's normal exception repr can include raw environment input values.
        raise RuntimeError("CONFIG_INVALID: verify backend environment settings") from None


app = configured_app()

from cloud_acceptance import install

install(app)
