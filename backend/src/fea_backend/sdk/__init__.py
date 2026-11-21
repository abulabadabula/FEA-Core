"""Authenticated HTTP client; install fea-backend[sdk] to use it."""

from fea_backend.sdk.client import FEAClient
from fea_backend.sdk.errors import SDKError

__all__ = ["FEAClient", "SDKError"]
