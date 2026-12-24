# Driveway Scanner server

A small FastAPI and SQLite service for adopting `driveway-scanner-node` devices, managing their receiver settings, and distributing BLE beacon filters.

## Project layout

- `app.py` is the Uvicorn entry point (`app:app`).
- `driveway/api/` contains the node, beacon-filter, and observation routes.
- `driveway/adoption.py` handles multicast adoption packets.
- `driveway/database.py`, `driveway/schemas.py`, and `driveway/*_service.py` hold persistence, request models, and shared operations.
- `version.txt` lists one version per line (`0.1: initial version`); the highest one is shown on both pages.
- `driveway/static/` contains the pages and styles; page JavaScript is under `driveway/static/js/`.

## Run

Create `instance/config.py` first (see [Local configuration](#local-configuration)); the server does not start without it.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 5124
```

Open `http://localhost:5124`. The server stores its database at `driveway/db/driveway-scanner.sqlite3`. Set `DB_PATH` in `instance/config.py` to use another path.

## Local configuration

Settings are loaded from `instance/config.py`, following the pattern used in `classroomcloud`. This file is ignored by Git, so create it after cloning:

```python
DB_PATH = "driveway/db/driveway-scanner.sqlite3"
ADOPT_GROUP = "239.255.51.35"
ADOPT_PORT = 5124
ADOPT_INTERFACE = ""
WEB_PORT = 5124
CALLBACK_BASE_URL = ""
HEARTBEAT_TIMEOUT_SECONDS = 10
NODE_HEARTBEAT_INTERVAL_SECONDS = 5
```

`DB_PATH`, `ADOPT_GROUP`, `ADOPT_PORT`, and `WEB_PORT` are required and have no built-in defaults. A relative `DB_PATH` is resolved from the project directory. The remaining settings are optional.

`WEB_PORT` must match Uvicorn's `--port` argument. `ADOPT_INTERFACE` can remain empty for automatic interface detection. `CALLBACK_BASE_URL` can remain empty to select the server address routed to each node.

## Network and node API

The server listens for UDP multicast announcements on `239.255.51.35:5124`, matching the preliminary node firmware's `adopt_port`. The browser/API also uses port 5124 over TCP. Ensure the host firewall and network allow both TCP and multicast UDP. The listener automatically joins on the PC's non-loopback IPv4 interfaces. Change `ADOPT_PORT` in `instance/config.py` only if you later change the firmware port. To override interface detection, set `ADOPT_INTERFACE` there to a specific LAN IPv4 address.

When a valid `{"type":"adopt", "scanner_id":"...", "ip_address":"...", "api_port":80}` packet arrives, the server inserts or refreshes the node's address and last-seen timestamp. Settings are sent to the node at `PATCH http://<ip>:<api_port>/api/v1/settings`. The node itself must be on the server's reachable network.

Beacon filters are saved in SQLite and sent as `beacon_filters` to each node with `adopted=true`. Settings include `scanner_id`, `beacon_callback_url`, `heartbeat_callback_url`, and `adopted`; scanner ID changes are applied to the device and tracked by the server.

## Received beacon callbacks

On adoption, the server sends `PATCH /api/v1/settings` with `beacon_callback_url` set to `http://<server-ip>:5124/api/v1/callbacks/beacon` and `heartbeat_callback_url` set to `http://<server-ip>:5124/api/v1/callbacks/heartbeat`. The callbacks are editable for each saved node. The server selects its local IPv4 route to each node; set `CALLBACK_BASE_URL` in `instance/config.py` if a specific node-reachable base URL is needed (for example `http://192.168.1.203:5124`). Beacon observations are held in memory and shown at `http://localhost:5124/received` (latest 200 displayed, up to 1000 retained until server restart).

Saved nodes have a green border while heartbeats are current and an orange border when no heartbeat has arrived within `HEARTBEAT_TIMEOUT_SECONDS` (default 10 seconds, configurable in `instance/config.py`). The server sets adopted nodes to send heartbeats every `NODE_HEARTBEAT_INTERVAL_SECONDS` (default 5 seconds).
