from unittest.mock import AsyncMock, patch

import httpx2
import pytest
from fastapi.exceptions import ResponseValidationError
from starlette import status

from hub_adapter.dependencies import get_settings
from hub_adapter.routers.storage import storage_router
from tests.conftest import check_routes
from tests.constants import TEST_JWT, TEST_MOCK_PROJECT_ID
from tests.pseudo_auth import BearerAuth
from tests.router_tests.routes import EXPECTED_STORAGE_ROUTE_CONFIG

HUB_JWT_HEADER = {"Authorization": "Bearer hub-jwt"}
PROJECT_METADATA = {"total_size": 2048, "files_count": 3}


@pytest.fixture
def storage_local_url():
    return f"{get_settings().storage_service_url}/local"


@pytest.fixture
def mock_hub_token():
    with patch("hub_adapter.core.fetch_hub_token_header", new=AsyncMock(return_value=HUB_JWT_HEADER)) as mock:
        yield mock


class TestStorage:
    """Storage service endpoint configuration tests."""

    def test_route_configs(self, test_client):
        """Test end point configurations for the storage service routes."""
        check_routes(storage_router, EXPECTED_STORAGE_ROUTE_CONFIG, test_client)


@pytest.mark.usefixtures("mock_hub_token")
class TestGetProjectMetadata:
    """GET /local forwards to the storage service."""

    def test_forwards_request_and_returns_metadata(self, authorized_test_client, httpx2_mock, storage_local_url):
        downstream = httpx2_mock.get(storage_local_url).respond(status_code=200, json=PROJECT_METADATA)

        resp = authorized_test_client.get(
            "/local", params={"project_id": TEST_MOCK_PROJECT_ID}, auth=BearerAuth(TEST_JWT)
        )

        assert resp.status_code == status.HTTP_200_OK
        assert resp.json() == PROJECT_METADATA
        assert downstream.call_count == 1
        sent = downstream.calls.last.request
        assert sent.url.params["project_id"] == TEST_MOCK_PROJECT_ID

    def test_replaces_user_token_with_hub_jwt(self, authorized_test_client, httpx2_mock, storage_local_url):
        """The user's IDP token must not reach the storage service; only the Hub JWT, prefixed once."""
        downstream = httpx2_mock.get(storage_local_url).respond(status_code=200, json=PROJECT_METADATA)

        authorized_test_client.get("/local", params={"project_id": TEST_MOCK_PROJECT_ID}, auth=BearerAuth(TEST_JWT))

        sent_headers = downstream.calls.last.request.headers
        assert sent_headers.get_list("authorization") == [HUB_JWT_HEADER["Authorization"]]

    @pytest.mark.parametrize(
        "downstream_status",
        [status.HTTP_400_BAD_REQUEST, status.HTTP_403_FORBIDDEN, status.HTTP_404_NOT_FOUND],
    )
    def test_propagates_downstream_error_status(
        self, authorized_test_client, httpx2_mock, storage_local_url, downstream_status
    ):
        httpx2_mock.get(storage_local_url).respond(status_code=downstream_status, json={"detail": "nope"})

        resp = authorized_test_client.get(
            "/local", params={"project_id": TEST_MOCK_PROJECT_ID}, auth=BearerAuth(TEST_JWT)
        )

        assert resp.status_code == downstream_status

    def test_unreachable_storage_returns_503(self, authorized_test_client, httpx2_mock, storage_local_url):
        httpx2_mock.get(storage_local_url).mock(side_effect=httpx2.ConnectError("refused"))

        resp = authorized_test_client.get(
            "/local", params={"project_id": TEST_MOCK_PROJECT_ID}, auth=BearerAuth(TEST_JWT)
        )

        assert resp.status_code == status.HTTP_503_SERVICE_UNAVAILABLE

    def test_rejects_invalid_downstream_metadata(self, authorized_test_client, httpx2_mock, storage_local_url):
        httpx2_mock.get(storage_local_url).respond(status_code=200, json={"total_size": -1, "files_count": 3})

        with pytest.raises(ResponseValidationError):
            authorized_test_client.get("/local", params={"project_id": TEST_MOCK_PROJECT_ID}, auth=BearerAuth(TEST_JWT))

    @pytest.mark.httpx2(assert_all_called=False)
    def test_missing_project_id_is_rejected(self, authorized_test_client, httpx2_mock, storage_local_url):
        downstream = httpx2_mock.get(storage_local_url).respond(status_code=200, json=PROJECT_METADATA)

        resp = authorized_test_client.get("/local", auth=BearerAuth(TEST_JWT))

        assert resp.status_code == status.HTTP_422_UNPROCESSABLE_CONTENT
        assert not downstream.called
