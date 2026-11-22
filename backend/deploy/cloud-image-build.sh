#!/usr/bin/env bash
# Deployment dependency installation only. Never import FEA or run tests here.
set -euo pipefail
cd /vercel/sandbox
export UV_PYTHON_INSTALL_DIR=/vercel/sandbox/python
export UV_CACHE_DIR=/vercel/sandbox/build-cache
export UV_NO_PROGRESS=1
sha256sum -c wheel.sha256
uv python install 3.12.10 --no-bin
uv venv /vercel/sandbox/backend/.venv --python 3.12.10 --managed-python
uv pip install --python /vercel/sandbox/backend/.venv/bin/python --require-hashes --only-binary=:all: --no-cache -r requirements.lock
uv pip install --python /vercel/sandbox/backend/.venv/bin/python --no-deps --no-cache fea_backend-0.1.0-py3-none-any.whl
UV_PROJECT_ENVIRONMENT=/vercel/sandbox/backend/.venv /vercel/sandbox/backend/.venv/bin/python vercel_build.py
uv cache clean
printf 'FEA_DEPENDENCY_IMAGE_INSTALLED\n'
