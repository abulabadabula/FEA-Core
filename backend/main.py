"""Vercel FastAPI entry point; never starts worker or scheduler loops."""

from fea_backend.api.app import create_app

app = create_app()
