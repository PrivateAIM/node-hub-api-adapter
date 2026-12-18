"""Collection of unit tests for reporting the node's component status to the Hub."""

import asyncio
from contextlib import suppress
from unittest.mock import AsyncMock, MagicMock, patch

import httpx2
import pytest
from flame_hub import HubAPIError
from flame_hub.models import NodeComponentReport, NodeComponentsReport
from pydantic import ValidationError

from hub_adapter.conf import NodeStatusSettings, Settings, UserSettings
from hub_adapter.node_status import (
    NodeStatusReporter,
    build_info_targets,
    build_report,
    fetch_service_info,
)
from hub_adapter.schemas.health import ServiceCheckStatus
from hub_adapter.service_health import build_probe_targets
from tests.constants import TEST_MOCK_NODE_ID


def _json_response(body, status_code: int = 200):
    resp = MagicMock(spec=httpx2.Response)
    resp.status_code = status_code
    resp.json.return_value = body
    resp.text = str(body)
    return resp


def _client(response=None, side_effect=None):
    client = MagicMock(spec=httpx2.AsyncClient)
    client.get = AsyncMock(return_value=response, side_effect=side_effect)
    return client


def _probe(status=ServiceCheckStatus.OK, latency_ms=12.5, message=None, status_code=200):
    return {"status": status, "status_code": status_code, "message": message, "latency_ms": latency_ms, "url": "x"}


def _by_name(report: NodeComponentsReport) -> dict[str, NodeComponentReport]:
    return {component.name: component for component in report.components}


class TestInfoTargets:
    """Where each service publishes its version."""

    def test_version_endpoints(self, test_settings: Settings):
        settings = test_settings.model_copy(
            update={"message_broker_url": "http://broker:8090/", "node_ui_url": "http://ui:3000"}
        )
        targets = build_info_targets(settings)

        assert targets["po"] == ("http://localhost:8000/po/healthz", ("version",))
        assert targets["storage"] == ("http://localhost:8005/", ("version",))
        assert targets["kong"] == ("http://localhost:8001/", ("version",))
        assert targets["message_broker"] == ("http://broker:8090/", ("version",))
        assert targets["node_ui"] == ("http://ui:3000/healthz", ("service", "version"))

    def test_unconfigured_services_are_left_out(self, test_settings: Settings):
        targets = build_info_targets(test_settings)

        assert "message_broker" not in targets
        assert "node_ui" not in targets


class TestFetchServiceInfo:
    """Reading the version and uptime out of a service's response."""

    @pytest.mark.asyncio
    async def test_reads_nested_version_and_rounds_uptime(self):
        client = _client(_json_response({"service": {"version": "1.2.1"}, "uptime": 123.6}))

        info = await fetch_service_info(client, "http://ui/healthz", ("service", "version"))

        assert info == {"version": "1.2.1", "uptime": 124}

    @pytest.mark.asyncio
    async def test_missing_fields_are_none(self):
        client = _client(_json_response({"status": "ok"}))

        assert await fetch_service_info(client, "http://x/", ("version",)) == {"version": None, "uptime": None}

    @pytest.mark.asyncio
    async def test_connection_error_is_none(self):
        client = _client(side_effect=httpx2.ConnectError("boom"))

        assert await fetch_service_info(client, "http://x/", ("version",)) == {"version": None, "uptime": None}

    @pytest.mark.asyncio
    async def test_non_json_body_is_none(self):
        resp = _json_response(None)
        resp.json.side_effect = ValueError("not json")

        info = await fetch_service_info(_client(resp), "http://x/", ("version",))

        assert info == {"version": None, "uptime": None}

    @pytest.mark.asyncio
    async def test_error_status_is_none(self):
        client = _client(_json_response({"version": "1.0.0"}, status_code=500))

        assert await fetch_service_info(client, "http://x/", ("version",)) == {"version": None, "uptime": None}

    @pytest.mark.asyncio
    async def test_values_the_hub_would_reject_are_dropped(self):
        """One bad value must not get the whole report refused with a 400."""
        client = _client(_json_response({"version": "v" * 65, "uptime": -5}))

        assert await fetch_service_info(client, "http://x/", ("version",)) == {"version": None, "uptime": None}


class TestBuildReport:
    """Assembling the snapshot sent with report_node_status."""

    def _report(self, settings: Settings, probes=None, infos=None, checks=None):
        return build_report(
            settings,
            probes=probes or {},
            infos=infos or {},
            checks=checks or {},
            adapter_version="1.3.1",
            adapter_uptime=42,
        )

    def test_components_use_the_hub_names(self, test_settings: Settings):
        settings = test_settings.model_copy(
            update={
                "victoria_logs_url": "http://logs",
                "message_broker_url": "http://broker",
                "node_ui_url": "http://ui",
            }
        )
        services = ("po", "storage", "kong", "idp", "victoria_logs", "message_broker", "node_ui")

        names = set(_by_name(self._report(settings, probes={service: _probe() for service in services})))

        assert names == {"api", "podOrchestrator", "storage", "kong", "idp", "victoriaLogs", "messenger", "ui"}

    def test_services_the_hub_does_not_know_are_left_out(self, test_settings: Settings):
        settings = test_settings.model_copy(update={"s3_url": "http://s3", "fhir_url": "http://fhir"})
        probes = {
            service: _probe()
            for service in (
                "s3",
                "fhir",
            )
        }

        names = set(_by_name(self._report(settings, probes=probes)))

        assert not {"s3", "fhir"} & names

    def test_adapter_reports_itself_as_api(self, test_settings: Settings):
        api = _by_name(self._report(test_settings))["api"]

        assert api == NodeComponentReport(name="api", status="ok", version="1.3.1", uptime=42)

    def test_unconfigured_optional_services_are_disabled(self, test_settings: Settings):
        components = _by_name(self._report(test_settings))

        for name in ("victoriaLogs", "messenger", "ui"):
            assert components[name] == NodeComponentReport(name=name, status="disabled")

    def test_probed_service_carries_health_version_and_checks(self, test_settings: Settings):
        report = self._report(
            test_settings,
            probes={"po": _probe(latency_ms=12.5)},
            infos={"po": {"version": "1.5.1", "uptime": 2075}},
            checks={"po": {"total_checks": 1440, "successful_checks": 1438}},
        )

        assert _by_name(report)["podOrchestrator"] == NodeComponentReport(
            name="podOrchestrator",
            status="ok",
            version="1.5.1",
            latency=12.5,
            uptime=2075,
            checks_total=1440,
            checks_successful=1438,
        )

    def test_failed_probe_is_an_error_with_its_message(self, test_settings: Settings):
        report = self._report(
            test_settings,
            probes={"storage": _probe(status=ServiceCheckStatus.ERROR, message="ConnectError()", latency_ms=None)},
        )

        storage = _by_name(report)["storage"]
        assert storage.status == "error"
        assert storage.message == "ConnectError()"
        assert storage.version is None
        assert storage.checks_total is None

    def test_node_version_only_sent_when_configured(self, test_settings: Settings):
        assert self._report(test_settings).version is None

        settings = test_settings.model_copy(update={"node_deployment_version": "0.9.0"})
        assert self._report(settings).version == "0.9.0"


class TestNodeUiProbe:
    """The node UI joins the optional health probes."""

    def test_node_ui_is_probed_when_configured(self, test_settings: Settings):
        assert build_probe_targets(test_settings)["node_ui"] is None

        settings = test_settings.model_copy(update={"node_ui_url": "http://ui:3000/"})
        assert build_probe_targets(settings)["node_ui"] == "http://ui:3000/healthz"


class TestNodeStatusSettings:
    def test_default_interval(self):
        assert UserSettings().node_status.interval == 60

    def test_interval_must_beat_the_hub_offline_window(self):
        with pytest.raises(ValidationError):
            NodeStatusSettings(interval=300)


class TestReportOnce:
    """One reporting cycle against a mocked Hub client."""

    def setup_method(self):
        self.health_monitor = MagicMock(enabled=False, database=None)
        self.health_monitor.latest_results.return_value = None
        self.reporter = NodeStatusReporter(self.health_monitor)
        self.core_client = MagicMock()

        self.patchers = [
            patch("hub_adapter.node_status.get_core_client", return_value=self.core_client),
            patch("hub_adapter.node_status.get_flame_hub_auth_flow"),
            patch("hub_adapter.node_status.get_node_id", new_callable=AsyncMock, return_value=TEST_MOCK_NODE_ID),
            patch("hub_adapter.node_status.probe_all", new_callable=AsyncMock, return_value={"po": _probe()}),
            patch(
                "hub_adapter.node_status.get_proxy_client",
                return_value=_client(_json_response({"version": "1.5.1", "uptime": 10})),
            ),
        ]
        self.mocks = {p.attribute: p.start() for p in self.patchers}

    def teardown_method(self):
        for patcher in self.patchers:
            patcher.stop()

    @pytest.mark.asyncio
    async def test_sends_report_through_the_hub_client(self, test_settings: Settings):
        settings = test_settings.model_copy(update={"node_deployment_version": "0.9.0"})

        with patch("hub_adapter.node_status.get_settings", return_value=settings):
            report = await self.reporter.report_once()

        self.core_client.report_node_status.assert_called_once_with(
            TEST_MOCK_NODE_ID, report.components, version="0.9.0"
        )
        assert _by_name(report)["podOrchestrator"].version == "1.5.1"

    @pytest.mark.asyncio
    async def test_skips_when_no_node_is_linked(self, test_settings: Settings):
        self.mocks["get_node_id"].return_value = "nothingFound"

        with patch("hub_adapter.node_status.get_settings", return_value=test_settings):
            assert await self.reporter.report_once() is None

        self.core_client.report_node_status.assert_not_called()

    @pytest.mark.asyncio
    async def test_rejected_report_returns_none(self, test_settings: Settings):
        request = httpx2.Request("PUT", "https://hub/nodes/x/status")
        self.core_client.report_node_status.side_effect = HubAPIError("bad request", request)

        with patch("hub_adapter.node_status.get_settings", return_value=test_settings):
            assert await self.reporter.report_once() is None

    @pytest.mark.asyncio
    async def test_unreachable_hub_returns_none(self, test_settings: Settings):
        self.core_client.report_node_status.side_effect = httpx2.ConnectError("down")

        with patch("hub_adapter.node_status.get_settings", return_value=test_settings):
            assert await self.reporter.report_once() is None

    @pytest.mark.asyncio
    async def test_reuses_the_monitors_latest_sweep(self, test_settings: Settings):
        self.health_monitor.latest_results.return_value = {
            "po": _probe(status=ServiceCheckStatus.ERROR, message="down", latency_ms=None)
        }

        with patch("hub_adapter.node_status.get_settings", return_value=test_settings):
            report = await self.reporter.report_once()

        self.mocks["probe_all"].assert_not_called()
        assert _by_name(report)["podOrchestrator"].status == "error"
        assert _by_name(report)["podOrchestrator"].message == "down"

    @pytest.mark.asyncio
    async def test_probes_itself_without_a_current_sweep(self, test_settings: Settings):
        with patch("hub_adapter.node_status.get_settings", return_value=test_settings):
            report = await self.reporter.report_once()

        self.mocks["probe_all"].assert_awaited_once_with(test_settings)
        assert _by_name(report)["podOrchestrator"].status == "ok"

    @pytest.mark.asyncio
    async def test_includes_24h_check_counts_when_monitoring(self, test_settings: Settings):
        self.health_monitor.enabled = True
        summary = {"po": {"total_checks": 10, "successful_checks": 9}}

        with (
            patch("hub_adapter.node_status.get_settings", return_value=test_settings),
            patch("hub_adapter.node_status.summarize_range", return_value=summary) as mock_summarize,
        ):
            report = await self.reporter.report_once()

        mock_summarize.assert_called_once()
        assert _by_name(report)["podOrchestrator"].checks_total == 10
        assert _by_name(report)["podOrchestrator"].checks_successful == 9


class TestReporterLifecycle:
    @pytest.mark.asyncio
    async def test_does_not_start_without_hub_credentials(self, test_settings: Settings):
        reporter = NodeStatusReporter(MagicMock())
        settings = test_settings.model_copy(update={"hub_node_client_id": None})

        with patch("hub_adapter.node_status.get_settings", return_value=settings):
            await reporter.start()

        assert reporter._task is None

    @pytest.mark.asyncio
    async def test_start_uses_configured_interval_and_stop_cancels(self, test_settings: Settings):
        reporter = NodeStatusReporter(MagicMock())
        user_settings = UserSettings(node_status=NodeStatusSettings(interval=30))

        with (
            patch("hub_adapter.node_status.get_settings", return_value=test_settings),
            patch("hub_adapter.node_status.load_persistent_settings", return_value=user_settings),
            patch.object(NodeStatusReporter, "report_once", new_callable=AsyncMock),
        ):
            await reporter.start()
            assert reporter.interval == 30
            assert reporter._task is not None

            await reporter.stop()

        assert reporter._task is None

    @pytest.mark.asyncio
    async def test_loop_survives_an_unexpected_error(self, test_settings: Settings):
        reporter = NodeStatusReporter(MagicMock())
        reporter.interval = 0
        calls = 0

        async def flaky():
            nonlocal calls
            calls += 1
            if calls == 1:
                raise RuntimeError("boom")

        with patch.object(reporter, "report_once", side_effect=flaky):
            task = asyncio.create_task(reporter._run())
            while calls < 2:
                await asyncio.sleep(0)
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

        assert calls >= 2
