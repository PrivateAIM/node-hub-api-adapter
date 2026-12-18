"""EPs for Storage service."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Security
from starlette import status
from starlette.requests import Request
from starlette.responses import Response

from hub_adapter.auth import jwtbearer, require_steward_role, verify_idp_token
from hub_adapter.constants import ServiceTag
from hub_adapter.core import route
from hub_adapter.dependencies import get_settings
from hub_adapter.schemas.storage import ProjectMetadata

storage_router = APIRouter(
    dependencies=[Security(verify_idp_token), Security(jwtbearer)],
    tags=[ServiceTag.STORAGE],
    responses={404: {"description": "Not found"}},
)


@route(
    request_method=storage_router.delete,
    path="/local",
    status_code=status.HTTP_200_OK,
    service_url=get_settings().storage_service_url,
    query_params=["project_id"],
    dependencies=[Depends(require_steward_role)],
    name="storage.local.delete",
)
async def delete_local_results(
    project_id: Annotated[uuid.UUID | str, Query(description="UUID of the associated project.")],
    request: Request,
    response: Response,
):
    """Delete all objects in S3 and all Postgres database entries related to the specified project.

    Returns a 200 on success, a 400 if the project is still available on the Hub and a 403 if it is not the
    Hub Adapter client that sends the request. In both error cases nothing is deleted at all.
    """
    pass


@route(
    request_method=storage_router.get,
    path="/local",
    status_code=status.HTTP_200_OK,
    service_url=get_settings().storage_service_url,
    query_params=["project_id"],
    name="storage.local.get",
    response_model=ProjectMetadata,
)
async def get_project_metadata(
    project_id: Annotated[uuid.UUID | str, Query(description="UUID of the associated project.")],
    request: Request,
    response: Response,
):
    """Returns metadata for the specified project like the total size or count of all files related to that project."""
    pass
