"""Test FastAPI app instance."""

from pathlib import Path
from unittest.mock import patch

import pytest
from dotenv import load_dotenv
from fastapi import APIRouter
from fastapi.testclient import TestClient

import hub_adapter.server as server
from hub_adapter import managers
from hub_adapter.auth import require_steward_role, verify_idp_token
from hub_adapter.conf import Settings, UserSettings
from tests.constants import (
    FAKE_USER,
    TEST_MOCK_NODE_CLIENT_ID,
    TEST_URL,
)


class IsolatedTestSettings(UserSettings):
    """UserSettings that ignores the developer's .env so tests always start from the model defaults."""

    model_config = {**UserSettings.model_config, "env_file": None}


@pytest.fixture(scope="session", autouse=True)
def isolate_test_settings(tmp_path_factory):
    """Keep the tests from reading my settings."""
    json_path = tmp_path_factory.mktemp("settings") / "userSettings.json"
    with (
        patch("hub_adapter.user_settings.UserSettings", IsolatedTestSettings),
        patch("hub_adapter.user_settings.get_node_database", return_value=None),
        patch("hub_adapter.user_settings.SETTINGS_PATH", json_path),
        # The app lifespan would otherwise send a real status report to the Hub with the fake test credentials
        patch.object(managers.node_status_reporter, "start"),
    ):
        yield


@pytest.fixture(scope="session")
def test_client():
    """Test API client."""

    with TestClient(server.app) as test_client:
        yield test_client


@pytest.fixture(scope="session")
def authorized_test_client():
    """Test API client."""

    def mock_verify_token():
        return FAKE_USER

    async def mock_require_steward_role():
        pass

    server.app.dependency_overrides[verify_idp_token] = mock_verify_token
    server.app.dependency_overrides[require_steward_role] = mock_require_steward_role

    with TestClient(server.app) as authorized_client:
        yield authorized_client

    server.app.dependency_overrides = {}  # Best to remove it


@pytest.fixture(scope="session", autouse=True)
def test_settings() -> Settings:
    """Create fake settings for testing."""
    env_test_path = Path(__file__).parent.joinpath(".env.test")
    if env_test_path.exists():
        load_dotenv(env_test_path)
        return Settings()

    else:
        return Settings(
            idp_url=TEST_URL,
            api_root_path="",
            podorc_service_url="http://localhost:8000",
            storage_service_url="http://localhost:8005",
            kong_admin_service_url="http://localhost:8001",
            kong_proxy_service_url="http://localhost:8002",
            hub_auth_service_url="https://auth.privateaim.dev",
            hub_service_url="https://core.privateaim.dev",
            hub_node_client_id=TEST_MOCK_NODE_CLIENT_ID,  # fake uuid
            hub_node_client_secret="foobar",
            http_proxy="http://squid.proxy:3128",
            https_proxy="http://squid.proxy:3128",
            # Pinned so a developer's local .env cannot switch the optional services on
            victoria_logs_url=None,
            message_broker_url=None,
            s3_url=None,
            fhir_url=None,
            node_ui_url=None,
        )


def check_routes(router: APIRouter, expected_routes: tuple, test_client):
    """Go through observed routes and compare them against what is expected."""
    for route in router.routes:
        observed_route = {
            "path": route.path,
            "name": route.name,
            "methods": route.methods,
            "status_code": route.status_code,
            "response_model": route.response_model,
        }
        assert observed_route in expected_routes
