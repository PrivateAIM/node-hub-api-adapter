# Node Hub API Adapter

## Description

Service that proxies certain resources from the Hub Core API (projects, analysis, nodes) and queries other node services
(Storage, Pod Orchestration, Kong) for the Node UI. Needs to check for authorization, e.g. analysis should only be
allowed to see other nodes participating in the current analysis.

## Testing

This module assumes there is a running Keycloak instance available. One can be quickly created with an appropriate test
realm and user using the [docker-compose file](docker/kong/docker-compose.yml) which will populate the keycloak instance
using the [instance export file](docker/kong/test-realm.json).

Once started, the API can be found at http://127.0.0.1:5000 with a GUI for the API available
at http://127.0.0.1:5000/docs. Here, users must authorize themselves with the deployed keycloak instance (from
the [docker-compose file](docker/kong/docker-compose.yml)) to run protected endpoints:

- Test User: `flameuser`
- Test pwd: `flamepwd`

## Environment

The following environment variables need to be set for operation, find a detailed description of each in the table
further down:

```bash
IDP_URL="https://my.user.keycloak.com/realms/flame"  # URL to the IDP used for user authentication. If the IDP is Keycloak, be sure to include the realm
API_ROOT_PATH=""  # Subpath to serve the API on
PODORC_SERVICE_URL="http://localhost:18080"  # URL to Pod Orchestration service
STORAGE_SERVICE_URL="http://localhost:8000"  # URL to the Storage service
KONG_ADMIN_SERVICE_URL="http://localhost:8000"  # URL to the Kong admin service
KONG_PROXY_SERVICE_URL="http://localhost:8000"  # URL to the Kong proxy service
VICTORIA_LOGS_URL="http://localhost:9428"  # URL to the VictoriaLogs service for event log queries
HUB_AUTH_SERVICE_URL="https://auth.privateaim.dev"  # URL for auth EPs for the Hub
HUB_SERVICE_URL="https://core.privateaim.dev"  # URL for project/analysis EPs for the Hub
HUB_NODE_CLIENT_ID=""  # Client UUID for a registered node
HUB_NODE_CLIENT_SECRET=""  # Client secret for a registered node
OVERRIDE_JWKS=""  # JWKS URI to override the endpoints fetched from the IDP issuer (meant for local testing)
HTTP_PROXY=""  # Forward proxy address for HTTP requests
HTTPS_PROXY=""  # Forward proxy address for HTTPS requests
AUTOSTART__ENABLED=false  # Whether the API should also operate in "autostart" mode where it'll start analyses automatically
AUTOSTART__INTERVAL=60  # How often (in seconds) the server should check for new analyses
NODE_STATUS__INTERVAL=60  # How often (in seconds) the node status is reported to the Hub, at most 240
REQUIRE_DATA_STORE=true  # Whether a data store is required for an analysis to start
EXTRA_CA_CERTS=""  # Path to a concatenated file containing all of the additional SSL certificates needed for communication
ROLE_CLAIM_NAME="" # Period separated list of keys leading to the role value for a user e.g. "resource_access.node-ui.role"
ADMIN_ROLE="admin"  # Role name for users who have full access and control as defined in the IDP
STEWARD_ROLE="steward"  # Role name for users who can only modify data stores as defined in the IDP
RESEARCHER_ROLE="researcher"  # Role name for users who can only modify analyses as defined in the IDP
```

| EnvVar                                        | Description                                                                                                    |           Default           | Required |
| --------------------------------------------- | -------------------------------------------------------------------------------------------------------------- | :-------------------------: | :------: |
| IDP_URL                                       | URL to the IDP used for user authentication. If the IDP is Keycloak, be sure to include the realm              | https://auth.privateaim.dev |    x     |
| API_ROOT_PATH                                 | Subpath to serve the API on                                                                                    |                             |          |
| CORS_ALLOWED_ORIGINS                          | Comma separated list of origins allowed to make cross-origin requests                                          |             \*              |          |
| PODORC_SERVICE_URL                            | URL to the pod orchestrator service                                                                            |                             |    x     |
| STORAGE_SERVICE_URL                           | URL to the Storage service                                                                                     |                             |    x     |
| KONG_ADMIN_SERVICE_URL                        | URL to the Kong admin service                                                                                  |                             |    x     |
| KONG_PROXY_SERVICE_URL                        | URL to the Kong proxy service                                                                                  |                             |    x     |
| KONG_REQUEST_TIMEOUT                          | Timeout (in seconds) for requests to the Kong admin service                                                    |             10              |          |
| VICTORIA_LOGS_URL                             | URL to the VictoriaLogs service used for event log queries                                                     |                             |          |
| CONTAINER_NAME_FIELD                          | VictoriaLogs field holding the container name, which depends on the log collector                              |  kubernetes.container_name  |          |
| MESSAGE_BROKER_URL                            | URL to the message broker, used for health checks and reporting its version to the Hub                         |                             |          |
| S3_URL                                        | URL to the S3 service, used for health checks                                                                  |                             |          |
| FHIR_URL                                      | URL to the FHIR service, used for health checks                                                                |                             |          |
| NODE_UI_URL                                   | URL to the node UI, used to report its health and version to the Hub                                           |                             |          |
| NODE_DEPLOYMENT_VERSION                       | Deployed version of the node as a whole (e.g. its Helm chart version), reported to the Hub                     |                             |          |
| HUB_SERVICE_URL                               | URL to the core Hub service                                                                                    | https://core.privateaim.dev |    x     |
| HUB_AUTH_SERVICE_URL                          | URL to the auth Hub service                                                                                    | https://auth.privateaim.dev |    x     |
| HUB_NODE_CLIENT_ID                            | Client UUID for a registered node                                                                              |                             |    x     |
| HUB_NODE_CLIENT_SECRET                        | Client secret for a registered node                                                                            |                             |    x     |
| HUB_REQUEST_TIMEOUT                           | Timeout (in seconds) for requests to the Hub                                                                   |             10              |          |
| OVERRIDE_JWKS                                 | JWKS URI to override the endpoints fetched from the IDP issuer (meant for local testing)                       |                             |          |
| HTTP_PROXY                                    | Forward proxy address for HTTP requests                                                                        |                             |          |
| HTTPS_PROXY                                   | Forward proxy address for HTTPS requests                                                                       |                             |          |
| NO_PROXY                                      | Comma separated list of hosts that bypass the forward proxy                                                    |                             |          |
| AUTOSTART\_\_ENABLED                          | Whether the API should also operate in "autostart" mode where it'll start analyses automatically               |            false            |          |
| AUTOSTART\_\_INTERVAL                         | How often (in seconds) the server should check for new analyses                                                |             60              |          |
| AUTOSTART\_\_DEFAULT_PROJECT_AUTOSTART_POLICY | Whether analyses of projects not listed in AUTOSTART\_\_PROJECTS are started automatically                     |            false            |          |
| AUTOSTART\_\_PROJECTS                         | JSON object of project UUIDs to whether their analyses are started automatically e.g. `{"<project-id>": true}` |             {}              |          |
| KONG_CLEANUP\_\_INTERVAL                      | How often (in seconds) Kong consumers of finished analyses are cleaned up                                      |             600             |          |
| SERVICE_HEALTH\_\_INTERVAL                    | How often (in seconds) the downstream services are probed and the results stored                               |             60              |          |
| SERVICE_HEALTH\_\_RETENTION_DAYS              | How many days stored service health checks are kept                                                            |             30              |          |
| NODE_STATUS\_\_INTERVAL                       | How often (in seconds) the node status is reported to the Hub, at most 240                                     |             60              |          |
| REQUIRE_DATA_STORE                            | Whether a data store is required for an analysis to start                                                      |            true             |          |
| EXTRA_CA_CERTS                                | Path to a concatenated file containing all of the additional SSL certificates needed for communication         |                             |          |
| ROLE_CLAIM_NAME                               | Period separated list of keys leading to the role value for a user e.g. "resource_access.node-ui.roles"        |                             |          |
| ADMIN_ROLE                                    | Role name for users who have full access and control as defined in the IDP                                     |            admin            |          |
| STEWARD_ROLE                                  | Role name for users who can only modify data stores as defined in the IDP                                      |                             |          |
| RESEARCHER_ROLE                               | Role name for users who can only modify analyses as defined in the IDP                                         |                             |          |
| POSTGRES_USER                                 | Username for connecting to the postgres database which logs events                                             |                             |          |
| POSTGRES_PASSWORD                             | Password for connecting to the postgres database which logs events                                             |                             |          |
| POSTGRES_DB                                   | Name of the postgres database which logs events                                                                |                             |          |
| POSTGRES_HOST                                 | Hostname of the postgres database which logs events                                                            |          localhost          |          |
| POSTGRES_PORT                                 | Port of the postgres database which logs events                                                                |            5432             |          |
| POSTGRES_MAX_CONNECTIONS                      | Maximum number of connections in the postgres connection pool                                                  |             20              |          |
| POSTGRES_STALE_TIMEOUT                        | Seconds after which an idle pooled postgres connection is recycled                                             |             300             |          |
| POSTGRES_POOL_TIMEOUT                         | Seconds to wait for a free postgres connection before giving up                                                |             10              |          |
| WORKER_THREAD_LIMIT                           | Number of worker threads available to the synchronous endpoints and Kong connection pool size                  |             100             |          |

## RBAC

The hub adapter supports the use of role-based access control (RBAC) by incorporating specific roles into the JWT. One
can specify up to 3 different roles:

- `ADMIN_ROLE`: Role name for users who have full access and control as defined in the IDP
- `STEWARD_ROLE`: Role name for users who can only modify data stores as defined in the IDP
- `RESEARCHER_ROLE`: Role name for users who can only modify analyses as defined in the IDP

Because this is meant to be IDP-agnostic, the `ROLE_CLAIM_NAME` must be set to indicate where the role names should be
found within the JWT provided by the IDP. This value should be a period "." separated series of keys. For example, if
the returned token is formatted as such:

```json
{
  "sub": "1234567890",
  "name": "John Doe",
  "iat": 1516239022,
  "resource_access": {
    "node-ui": {
      "roles": ["steward"]
    }
  },
  "scope": "openid email profile",
  "email_verified": true
}
```

then the `ROLE_CLAIM_NAME` should be set to `"resource_access.node-ui.roles"` (can be a list or single string value). If
the `ROLE_CLAIM_NAME` is not set, then RBAC is disabled.

Additionally, if the `STEWARD_ROLE` is not set during deployment, it is assumed all users are permitted to modify the
data stores, likewise for `RESEARCHER_ROLE` and modifying analyses. Otherwise, the hub adapter will parse the roles
found using `ROLE_CLAIM_NAME` and check whether either the `ADMIN_ROLE` or `STEWARD_ROLE`/`RESEARCHER_ROLE` is present
in the role list.

## Autostart

The `AUTOSTART` feature of the hub adapter can be enabled to set the software to monitor the Hub for new analyses, and
once detected, it will automatically send the initiate command to the pod orchestrator. For an analysis to qualify as
being ready to start, it must meet the following criteria:

- It was created in the last 24 hours
- Its `approval_status` as reported by the Hub is set to "approved"
- The `build_status` is set to "executed"
- If the node on which the hub adapter is deployed is a "default" node, then a data store is available for the analysis
- The analysis was never previously started on the node

To enable this feature, set `AUTOSTART=true`, and how often (in seconds) the hub adapter will probe the Hub for new
analyses can be set with `AUTOSTART_INTERVAL`.

## Service health monitoring

The hub adapter probes each downstream microservice on an interval and stores the outcome (timestamp, latency,
status, HTTP status code and error message) in the postgres database configured with the `POSTGRES_*` variables.
`GET /health/services/history` serves that history for a timeframe, with per service uptime and latency statistics
alongside the raw datapoints.

This routine requires postgres. If no connection can be made when the hub adapter starts, monitoring stays disabled
for the lifetime of the process and the endpoint reports `monitoring_enabled: false` with the reason why; restart the
hub adapter once the database is reachable to enable it. Services with no URL configured (the optional
`VICTORIA_LOGS_URL`, `MESSAGE_BROKER_URL`, `S3_URL`, `FHIR_URL` and `NODE_UI_URL`) are neither probed nor recorded, and are reported
as `DISABLED`. The live `GET /health/services` endpoint works regardless of whether a database is available.

The probe interval and how long checks are kept are set through the node settings (`POST /node/settings`), which take
effect without a restart:

```json
{ "service_health": { "interval": 60, "retention_days": 30 } }
```

## Node status reporting

The hub adapter reports the node's components to the Hub on an interval, using `report_node_status` from
`flame-hub-client` (`PUT /nodes/:id/status`). Each report carries every component's status, latency, uptime, version
and, when service health monitoring is enabled, its successful and total checks over the last 24 hours. Services
with no URL configured are reported as `disabled`. The Hub only accepts a fixed set of component names, so services
outside it (`S3_URL`, `FHIR_URL` and the Hub's own core and auth services) are not reported:

| Component         | Service           | Version source                    |
| ----------------- | ----------------- | --------------------------------- |
| `api`             | this hub adapter  | package version                   |
| `podOrchestrator` | Pod Orchestration | `/po/healthz`, `version`          |
| `storage`         | Storage           | `/`, `version`                    |
| `kong`            | Kong              | admin `/`, `version`              |
| `messenger`       | Message broker    | `/`, `version`                    |
| `ui`              | Node UI           | `/healthz`, `service.version`     |
| `idp`             | Identity provider | not reported                      |
| `victoriaLogs`    | VictoriaLogs      | not reported                      |

The Hub marks a node offline when it has not reported for 5 minutes, so the interval is capped at 240 seconds. It is
set through the node settings and takes effect without a restart:

```json
{ "node_status": { "interval": 60 } }
```

Reporting needs `HUB_NODE_CLIENT_ID` and `HUB_NODE_CLIENT_SECRET`; without them it stays disabled.
