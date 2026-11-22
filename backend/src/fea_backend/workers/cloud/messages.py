"""Credential-free queue signal; the database remains the source of truth."""

from typing import Annotated
from uuid import UUID

from pydantic import Field

from fea_backend.domain.models import Contract

TOPIC = "fea-core-native-free-v1"


class Notification(Contract):
    job_id: UUID
    generation: Annotated[int, Field(strict=True, ge=1, le=3)]
