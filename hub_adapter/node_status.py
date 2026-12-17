"""Background routine that reports the node's components, their health and their versions to the Hub."""

import asyncio
import importlib.metadata
import logging
import time
from contextlib import suppress
from datetime import UTC, datetime, timedelta

import httpx2
import peewee as pw
from flame_hub import HubAPIError
from flame_hub.models import NodeComponentReport, NodeComponentsReport
from playhouse.pool import MaxConnectionsExceeded
from starlette.concurrency import run_in_threadpool

from hub_adapter.conf import NodeStatusSettings, Settings
from hub_adapter.constants import ServiceTag
from hub_adapter.dependencies import (
    get_core_client,
    get_flame_hub_auth_flow,
    get_node_id,
    get_proxy_client,
    get_settings,
    get_ssl_context,
)
from hub_adapter.middleware import log_event
from hub_adapter.schemas.health import ServiceCheckStatus
from hub_adapter.service_health import PROBE_TIMEOUT, _health_url, build_probe_targets, probe_all, summarize_range
from hub_adapter.user_settings import load_persistent_settings

logger = logging.getLogger(__name__)

DEFAULT_INTERVAL = 60
CHECKS_WINDOW = timedelta(days=1)  # the Hub reads checksTotal and checksSuccessful as the last 24 hours

# Limits enforced by the Hub's validator. A single violation gets the whole report refused.
VERSION_MAX_LENGTH = 64
INTEGER_MAX = 2147483647

ADAPTER_COMPONENT = "api"

# The Hub only accepts this fixed set of component names. Probed services missing from it (s3, fhir and the Hub's
# own core and auth services) are not reported.
COMPONENT_NAMES = {
    "po": "podOrchestrator",
    "storage": "storage",
    "kong": "kong",
    "idp": "idp",
    "victoria_logs": "victoriaLogs",
    "message_broker": "messenger",
    "node_ui": "ui",
}

_STARTED_AT = time.monotonic()


def _adapter_version() -> str | None:
    with suppress(importlib.metadata.PackageNotFoundError):
        return importlib.metadata.version("hub-adapter")

    return None


def build_info_targets(settings: Settings) -> dict[str, tuple[str, tuple[str, ...]]]:
    """Map each configured service that publishes its version to the URL and JSON path to read it from."""
    endpoints = {
        "po": (settings.podorc_service_url, "/po/healthz", ("version",)),
        "storage": (settings.storage_service_url, "/", ("version",)),
        "kong": (settings.kong_admin_service_url, "/", ("version",)),
        "message_broker": (settings.message_broker_url, "/", ("version",)),
        "node_ui": (settings.node_ui_url, "/healthz", ("service", "version")),
    }

    return {
        service: (url, version_path)
        for service, (base, suffix, version_path) in endpoints.items()
        if (url := _health_url(base, suffix))
    }


def _valid_version(value) -> str | None:
    if isinstance(value, str) and 0 < len(value) <= VERSION_MAX_LENGTH:
        return value

    return None


def _valid_uptime(value) -> int | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None

    uptime = round(value)
    return uptime if 0 <= uptime <= INTEGER_MAX else None


async def fetch_service_info(client: httpx2.AsyncClient, url: str, version_path: tuple[str, ...]) -> dict:
    """Read a service's version and uptime in seconds. Either is None when the service does not provide it."""
    info = {"version": None, "uptime": None}

    try:
        resp = await client.get(url, timeout=PROBE_TIMEOUT)
        if resp.status_code != httpx2.codes.OK:
            return info

        body = resp.json()

    except (httpx2.HTTPError, httpx2.InvalidURL, ValueError) as e:
        logger.debug(f"Unable to read version from {url}: {e!r}")
        return info

    if not isinstance(body, dict):
        return info

    version = body
    for key in version_path:
        version = version.get(key) if isinstance(version, dict) else None

    info["version"] = _valid_version(version)
    info["uptime"] = _valid_uptime(body.get("uptime"))
    return info


async def fetch_all_info(settings: Settings) -> dict[str, dict]:
    """Fetch version and uptime from every configured service concurrently."""
    targets = build_info_targets(settings)
    client = get_proxy_client()

    results = await asyncio.gather(
        *(fetch_service_info(client, url, version_path) for url, version_path in targets.values())
    )
    return dict(zip(targets, results, strict=True))


def _component(name: str, probe: dict, info: dict | None, checks: dict | None) -> NodeComponentReport:
    info = info or {}
    checks = checks or {}

    return NodeComponentReport(
        name=name,
        status="ok" if probe["status"] == ServiceCheckStatus.OK else "error",
        version=info.get("version"),
        message=probe.get("message"),
        latency=probe.get("latency_ms"),
        uptime=info.get("uptime"),
        checks_total=checks.get("total_checks"),
        checks_successful=checks.get("successful_checks"),
    )


def build_report(
    settings: Settings,
    probes: dict[str, dict],
    infos: dict[str, dict],
    checks: dict[str, dict],
    adapter_version: str | None,
    adapter_uptime: int | None,
) -> NodeComponentsReport:
    """Assemble the node's status snapshot. Services without a URL are reported as disabled."""
    components = [
        NodeComponentReport(name=ADAPTER_COMPONENT, status="ok", version=adapter_version, uptime=adapter_uptime),
    ]

    for service, url in build_probe_targets(settings).items():
        name = COMPONENT_NAMES.get(service)
        if name is None:
            continue

        if not url or service not in probes:
            components.append(NodeComponentReport(name=name, status="disabled"))
            continue

        components.append(_component(name, probes[service], infos.get(service), checks.get(service)))

    return NodeComponentsReport(version=_valid_version(settings.node_deployment_version), components=components)


class NodeStatusReporter:
    """Manages the loop that reports the node's status to the Hub."""

    def __init__(self, health_monitor):
        self._task: asyncio.Task | None = None
        self._health_monitor = health_monitor
        self.interval: int = DEFAULT_INTERVAL

    async def start(self) -> None:
        """Start the reporting loop, restarting it if it is already running."""
        restarting = self._task is not None
        await self._cancel_current_task()

        settings = get_settings()
        if not settings.hub_node_client_id or not settings.hub_node_client_secret:
            log_event(
                "node_status.disabled",
                event_description="No Hub node client credentials configured, node status is not reported to the Hub",
                level=logging.WARNING,
                service=ServiceTag.NODE_STATUS,
            )
            return

        config = load_persistent_settings().node_status or NodeStatusSettings()
        self.interval = config.interval or DEFAULT_INTERVAL

        log_event(
            "node_status.restarted" if restarting else "node_status.started",
            event_description=f"{'Restarting' if restarting else 'Starting'} node status reporting to the Hub "
            f"with interval {self.interval}s",
            level=logging.INFO,
            service=ServiceTag.NODE_STATUS,
        )
        self._task = asyncio.create_task(self._run())

    async def _run(self) -> None:
        while True:
            try:
                await self.report_once()

            except Exception as e:
                log_event(
                    "node_status.error",
                    event_description=f"Error while reporting node status to the Hub: {e}",
                    level=logging.ERROR,
                    service=ServiceTag.NODE_STATUS,
                )

            await asyncio.sleep(self.interval)

    async def report_once(self) -> NodeComponentsReport | None:
        """Collect and send one status report, returning it, or None when it was not delivered."""
        settings = get_settings()
        ssl_ctx = get_ssl_context(settings)
        core_client = get_core_client(get_flame_hub_auth_flow(ssl_ctx, settings), ssl_ctx, settings)

        node_id = await get_node_id(core_client=core_client, settings=settings)
        if not node_id or node_id == "nothingFound":
            log_event(
                "node_status.no_node",
                event_description="No Hub node is linked to the node client, skipping the status report",
                level=logging.WARNING,
                service=ServiceTag.NODE_STATUS,
            )
            return None

        probes, infos = await asyncio.gather(self._current_probes(settings), fetch_all_info(settings))
        report = build_report(
            settings,
            probes=probes,
            infos=infos,
            checks=await self._recent_checks(),
            adapter_version=_adapter_version(),
            adapter_uptime=_valid_uptime(time.monotonic() - _STARTED_AT),
        )

        try:
            await run_in_threadpool(core_client.report_node_status, node_id, report.components, version=report.version)

        except HubAPIError as e:
            log_event(
                "node_status.rejected",
                event_description=f"Hub refused the node status report: {e}",
                level=logging.ERROR,
                service=ServiceTag.NODE_STATUS,
            )
            return None

        except httpx2.HTTPError as e:
            log_event(
                "node_status.send_error",
                event_description=f"Unable to send node status to the Hub: {e!r}",
                level=logging.ERROR,
                service=ServiceTag.NODE_STATUS,
            )
            return None

        return report

    async def _current_probes(self, settings: Settings) -> dict[str, dict]:
        """Reuse the health monitor's checks and only probe if necessary."""
        latest = self._health_monitor.latest_results()
        if latest is not None:
            return latest

        return await probe_all(settings)

    async def _recent_checks(self) -> dict[str, dict]:
        """Check counts per service over the last 24 hours, or nothing when the health history is not recorded."""
        if not self._health_monitor.enabled:
            return {}

        end = datetime.now(UTC)
        try:
            return await run_in_threadpool(summarize_range, self._health_monitor.database, end - CHECKS_WINDOW, end)

        except (pw.PeeweeException, MaxConnectionsExceeded) as db_err:
            logger.warning(f"Unable to read service health history for the node status report: {db_err}")
            return {}

    async def _cancel_current_task(self) -> None:
        if self._task and not self._task.done():
            self._task.cancel()
            with suppress(asyncio.CancelledError, RuntimeError):
                await self._task

        self._task = None

    async def stop(self) -> None:
        """Stop the reporting task."""
        was_running = self._task is not None
        await self._cancel_current_task()

        if was_running:
            log_event(
                "node_status.stopped",
                event_description="Stopping node status reporting to the Hub",
                level=logging.INFO,
                service=ServiceTag.NODE_STATUS,
            )
