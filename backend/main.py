"""Vercel FastAPI entry point; never starts worker or scheduler loops."""

import sys
from pathlib import Path

# Vercel installs locked dependencies but does not install this src-layout project.
# Resolve relative to the deployed entry point, independently of the working directory.
sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from fea_backend.api.app import create_app  # noqa: E402

app = create_app()
