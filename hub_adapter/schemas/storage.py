"""Models for the storage service endpoints."""

from typing import Annotated

from pydantic import BaseModel, Field


class ProjectMetadata(BaseModel):
    total_size: Annotated[int, Field(ge=0)]
    files_count: Annotated[int, Field(ge=0)]
