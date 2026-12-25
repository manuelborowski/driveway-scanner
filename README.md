# Driveway Scanner server

A small FastAPI and SQLite service for adopting `driveway-scanner-node` and `garage-node` devices, managing their receiver settings, and distributing BLE beacon filters.

## Project layout

- `app.py` is the Uvicorn entry point (`app:app`).
- `driveway/api/` contains the scanner node, garage node, beacon-filter, and callback routes.
- `driveway/adoption.py` handles multicast adoption packets.
- `driveway/orphans.py` removes saved nodes that are back in orphan mode.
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
GARAGE_HEARTBEAT_TIMEOUT_SECONDS = 75
```

`DB_PATH`, `ADOPT_GROUP`, `ADOPT_PORT`, and `WEB_PORT` are required and have no built-in defaults. A relative `DB_PATH` is resolved from the project directory. The remaining settings are optional.

`WEB_PORT` must match Uvicorn's `--port` argument. `ADOPT_INTERFACE` can remain empty for automatic interface detection. `CALLBACK_BASE_URL` can remain empty to select the server address routed to each node.

## Network and node API

The server listens for UDP multicast announcements on `239.255.51.35:5124`, matching the preliminary node firmware's `adopt_port`. The browser/API also uses port 5124 over TCP. Ensure the host firewall and network allow both TCP and multicast UDP. The listener automatically joins on the PC's non-loopback IPv4 interfaces. Change `ADOPT_PORT` in `instance/config.py` only if you later change the firmware port. To override interface detection, set `ADOPT_INTERFACE` there to a specific LAN IPv4 address.

The `node` field of an announcement gives the node type, `scanner` or `garage`. Packets without it, such as those from older scanner firmware, are ignored. When a valid `{"node":"scanner", "scanner_id":"...", "ip_address":"...", "api_port":80}` packet arrives, the server inserts or refreshes the node's address and last-seen timestamp. Settings are sent to the node at `PATCH http://<ip>:<api_port>/api/v1/settings`. The node itself must be on the server's reachable network.

Beacon filters are saved in SQLite and sent as `beacon_filters` to a node when it is adopted, and to each node with `adopted=true` when a filter changes. The server also checks the filters saved on a node, and replaces them if they differ, at the first heartbeat after the node powers up, after the server restarts, or after a change could not be delivered. It recognizes a power-up by the `uptime_seconds` in the heartbeat, so the node's heartbeat callback must point to this server. If the node has a new IP address by then, the server stores that too. Settings include `scanner_id`, `beacon_callback_url`, `heartbeat_callback_url`, and `adopted`; scanner ID changes are applied to the device and tracked by the server.

## Saved nodes in orphan mode

When a saved scanner or garage node announces itself again, for example after its button was held, the server removes it from the database with its callback URLs. The node's next announcement, within about five seconds, lists it under **Adopting nodes** as a new node.

Before removing a node, the server asks it whether it really is in orphan mode (`adopted` in a scanner's settings, `mode` in a garage node's status). This way a late announcement cannot remove a node that was just adopted. If the node does not answer, it stays saved until a later announcement is confirmed. A saved node also stays if another device announces the same name while the saved one still answers at its own address as adopted, such as a new scanner with the default ID `scanner-01`. The new device is then not listed until it has its own name.

## Configuration page

Click a saved node's name on the configuration page to collapse or expand its settings. The browser remembers which nodes are collapsed.

## Firmware versions

The configuration page shows the firmware version of every node, saved or waiting for adoption. The server reads it from `GET /api/v1/status` on the node (`firmware_version` on a scanner, `version` on a garage node) when a scanner's heartbeat or any node's announcement arrives, at most every 30 seconds. Saved garage nodes also report it in their callbacks. Versions are kept in memory, so a node shows **Firmware unknown** after a server restart until it is heard from again. It also shows that if its firmware does not report a version.

## Garage nodes

A `garage-node` announces itself on the same multicast group and port while it is in orphan mode, with `{"node":"garage", "ip":"...", "hostname":"..."}`. It then appears under **Adopting nodes**. To put a node in orphan mode, hold its GP9 button for 10 to 15 seconds or send `POST /api/v1/mode` with `mode=orphan`.

Adoption checks that the device at the announced address still has the same hostname. It then subscribes this server to the node's `port` (door), `light` and `heartbeat` topics at `http://<server-ip>:5124/api/v1/callbacks/garage` and sets the node to active mode, which ends the announcements. `CALLBACK_BASE_URL` applies here too.

Each saved garage node shows its door position, light, mode and firmware version, and has one editable callback URL per topic. Clear a URL to end that subscription. The `logging` topic is empty by default because this server does not store the log, but you can enter another receiver. Clear **Adopted** and save to return the node to orphan mode. Deleting a node only removes it from this server, so it must be put in orphan mode again before it can be adopted.

Nodes are stored by hostname in the `garage_nodes` table. The hostname can only be changed on the node's own setup page, and a renamed node must be adopted again. If a node gets a new IP address, its next callback updates it here. The node sends a heartbeat every 30 seconds, and its border turns orange when nothing has arrived within `GARAGE_HEARTBEAT_TIMEOUT_SECONDS` (default 75).

## Received beacon callbacks

On adoption, the server sends `PATCH /api/v1/settings` with `beacon_callback_url` set to `http://<server-ip>:5124/api/v1/callbacks/beacon` and `heartbeat_callback_url` set to `http://<server-ip>:5124/api/v1/callbacks/heartbeat`. The callbacks are editable for each saved node. The server selects its local IPv4 route to each node; set `CALLBACK_BASE_URL` in `instance/config.py` if a specific node-reachable base URL is needed (for example `http://192.168.1.203:5124`). Beacon observations are held in memory and shown at `http://localhost:5124/received` (latest 200 displayed, up to 1000 retained until server restart).

Saved nodes have a green border while heartbeats are current and an orange border when no heartbeat has arrived within `HEARTBEAT_TIMEOUT_SECONDS` (default 10 seconds, configurable in `instance/config.py`). The server sets adopted nodes to send heartbeats every `NODE_HEARTBEAT_INTERVAL_SECONDS` (default 5 seconds).
