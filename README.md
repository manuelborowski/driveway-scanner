# Driveway Scanner server

A small FastAPI and SQLite service for adopting `driveway-scanner-node`, `garage-node` and other nodes with the same API, managing their settings, and distributing BLE beacon filters.

## Project layout

- `app.py` is the Uvicorn entry point (`app:app`).
- `driveway/api/` contains the node, beacon-filter, and callback routes.
- `driveway/access.py` requires the key from public addresses.
- `driveway/log.py` sets up the [log files](#log-files).
- `driveway/adoption.py` handles multicast adoption packets.
- `driveway/detection.py` recognizes a car that leaves or returns, `driveway/presence.py` keeps the events, and `driveway/garage_control.py` operates the door and light.
- `driveway/calibration.py` records the trips of the [calibrate page](#calibrate-page).
- `driveway/orphans.py` removes saved nodes that are back in orphan mode.
- `driveway/node_client.py` sends requests to the nodes.
- `driveway/database.py`, `driveway/schemas.py`, and `driveway/*_service.py` hold persistence, request models, and shared operations.
- `version.txt` lists one version per line (`0.1: initial version`); the highest one is shown on both pages.
- `driveway/static/` contains the pages and styles; page JavaScript is under `driveway/static/js/`. The pages have `img/favicon.svg` as their icon, except the mobile page, which has the garage icon.

## Run

Create `instance/config.py` first (see [Local configuration](#local-configuration)); the server does not start without it.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app:app --host 0.0.0.0 --port 5124
```

Open `http://localhost:5124`. The server stores its database at `driveway/db/driveway-scanner.sqlite3`. Set `DB_PATH` in `instance/config.py` to use another path.

## Log files

The server logs to `log/driveway-scanner.log` in the project directory, and to the console. Each line has the local time, log level, function name and message:

```text
2026-12-28 13:30:05,123 INFO     pulse_node: Sent a pulse to the port of garage node garage
```

At 5 MB the file is renamed to `driveway-scanner.log.1` and a new one is started. The five latest old files are kept. Git ignores the directory.

The log has starts and stops, new, changed and removed nodes, pulses, beacon changes, requests refused for lack of the [key](#access-from-public-addresses), warnings and errors. Individual requests and heartbeats are only shown on the console, by Uvicorn. If the key occurs in a message, the log shows `<key>` instead.

The log of a garage node is stored in the same file, with the function name `record_log`:

```text
2026-12-28 13:30:05,456 INFO     record_log: garage node garage: output out_relais_port on (uptime 6.125 s)
```

The node sends these messages to its **Logging callback URL**, which is set when the node is adopted. For a node that was adopted by server 0.8 or earlier, copy the URL of its **Heartbeat callback URL** to that field on the configuration page and save. Clear the field to stop storing the node's log. The time in front is when the server received the message. After a network outage the node sends up to 32 held messages, and the uptime shows when each one happened. The [garage-node README](../garage-node/README.md#usb-serial-log) describes what it logs.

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
GARAGE_HEARTBEAT_INTERVAL_SECONDS = 30
PUBLIC_KEY = ""
FRONT_SCANNER = "scanner-1"
BACK_SCANNER = "scanner-2"
```

`DB_PATH`, `ADOPT_GROUP`, `ADOPT_PORT`, and `WEB_PORT` are required and have no built-in defaults. A relative `DB_PATH` is resolved from the project directory. The remaining settings are optional.

`WEB_PORT` must match Uvicorn's `--port` argument. `ADOPT_INTERFACE` can remain empty for automatic interface detection. `CALLBACK_BASE_URL` can remain empty to select the server address routed to each node.

## Access from public addresses

Every page, API endpoint and file needs the key when the request comes from a public address. The key is the first part of the path, for example `https://<public-name>/<key>/mobile`. Without the right key the server answers 404. Requests from private addresses, such as the nodes and devices on the home network, work with and without the key, so a link with the key can also be used at home.

Set `PUBLIC_KEY` in `instance/config.py` to at least 16 letters, digits, hyphens or underscores, and restart the server. This command makes one:

```powershell
py -c "import secrets; print(secrets.token_hex(16))"
```

If `PUBLIC_KEY` is empty, public addresses have no access at all. To withdraw a key that has leaked, replace it and restart the server.

A request that came through a reverse proxy also needs the key, because the server then only sees the address of the proxy. It recognizes such a request by its `X-Forwarded-For`, `X-Real-IP`, `Forwarded` or `Via` header, so the proxy must add one of these. The standard `proxy_params` of nginx does. This also means that the public name needs the key at home; only the direct address `http://<server-ip>:5124` works without it. A router that replaces the visitor's address with its own when forwarding a port cannot be recognized, and would let visitors in without the key.

Share the link with `https://`, because the key is sent unencrypted over plain HTTP. If nginx runs on another machine, add `--forwarded-allow-ips <nginx-ip>` to the Uvicorn command, so that redirects also use HTTPS. The key also appears in the access log of nginx, in the requests that Uvicorn prints on the console, and in the browser history. It is left out of the [log files](#log-files).

## Network and node API

The server listens for UDP multicast announcements on `239.255.51.35:5124`, matching the preliminary node firmware's `adopt_port`. The browser/API also uses port 5124 over TCP. Ensure the host firewall and network allow both TCP and multicast UDP. The listener automatically joins on the PC's non-loopback IPv4 interfaces. Change `ADOPT_PORT` in `instance/config.py` only if you later change the firmware port. To override interface detection, set `ADOPT_INTERFACE` there to a specific LAN IPv4 address.

Every node type uses the same field names and the same settings request, so the server handles all of them with the same code. Their READMEs describe the API: [garage-node](../garage-node/README.md#settings) and [driveway-scanner-node](../driveway-scanner-node/README.md#settings).

The `node` field gives the node type, such as `scanner` or `garage`. Invalid packets are ignored. A node is known by its type and `name`. When a valid `{"node":"...", "name":"...", "ip_address":"...", "api_port":80, "firmware_version":"..."}` announcement arrives, the server inserts or refreshes the node's address and last-seen timestamp, and lists it under **Adopting nodes**. The node itself must be on the server's reachable network.

Adoption reads `GET /api/v1/settings` on the node and checks that it is the same node. It then sends these settings with `PATCH /api/v1/settings`:

- `callbacks`: this server's address, `http://<server-ip>:5124/api/v1/callbacks`, for every topic without a URL saved here.
- `heartbeat_interval_seconds`: `NODE_HEARTBEAT_INTERVAL_SECONDS`, or `GARAGE_HEARTBEAT_INTERVAL_SECONDS` for a garage node.
- `beacon_filters`, if the node has them.
- `adopted`: `true`, which ends the announcements.

The server selects its local IPv4 route to each node. Set `CALLBACK_BASE_URL` in `instance/config.py` if a specific node-reachable base URL is needed (for example `http://192.168.1.203:5124`).

Beacon filters are saved in SQLite, with the type (Eye Beacon or BCN02) and name of the beacon for use on the pages. The MAC address and minimum RSSI are also sent to each adopted scanner when a filter changes.

Clear **Enabled** and click **Update** to ignore a beacon without removing it. The scanners then no longer get its filter, and the server does not record it, follow it or operate the garage for it. When it is enabled again, it counts as being where it last was: at home or away.

The server checks the filters and the heartbeat interval saved on a node, and corrects them, at the first heartbeat after the node powers up, after the server restarts, or after a change could not be delivered. It recognizes a power-up by the `uptime_seconds` in the heartbeat, so the node's heartbeat callback must point to this server. If a callback comes from a new IP address, the server stores that too.

A new node type that follows this API can be adopted without changes to the server. To show its state on the page, add a `statusText` for it to `NODE_TYPES` in `driveway/static/js/nodes.js`.

### Force-adopt a node

A scanner or garage node that does not announce itself, for example because it still belongs to another server, can be adopted by its address. Enter its IP address under **Adopting nodes** on the configuration page and click **Force-adopt node**. The node does not have to be in orphan mode. The server reads from the node which type it is.

The server sends the same settings as at a normal adoption, but replaces every callback URL on the node, so it no longer reports to the other server. Delete the node on that server too, because it keeps sending its beacon filters to the scanners it has saved, and can still operate the door of a garage node.

Nothing is saved if the node does not answer, if the device is not a node, or if another node of the same type and name still answers at its own address. A garage node refuses the change for about a second while its door relay is on, and in test or pristine mode if it was in orphan mode before. The page uses `POST /api/nodes/adopt` with `{"ip_address": "192.168.1.50"}`; add `api_port` if it is not 80.

### Versions

The nodes need the common API: at least version 0.10 of `garage-node` and 0.5 of `driveway-scanner-node`. The server does not recognize older firmware.

Server versions before 0.6 kept their nodes in other tables, which are no longer read, and gave the nodes other callback addresses. The beacon filters are kept. Adopt each node again after updating the server from such a version. If a node does not announce itself, [force-adopt](#force-adopt-a-node) it, or put it in orphan mode first with its button, or with this command:

```powershell
Invoke-RestMethod -Method Patch -Uri 'http://<node-ip>/api/v1/settings' -ContentType 'application/json' -Body '{"adopted":false}'
```

## Saved nodes in orphan mode

When a saved node announces itself again, for example after its button was held, the server removes it from the database with its callback URLs. The node's next announcement, within about five seconds, lists it under **Adopting nodes** as a new node.

Before removing a node, the server asks it whether it really is in orphan mode (`adopted` in its settings). This way a late announcement cannot remove a node that was just adopted. If the node does not answer, it stays saved until a later announcement is confirmed. A saved node also stays if another device announces the same name while the saved one still answers at its own address as adopted. The new device is then not listed until it has its own name.

## Configuration page

Click a saved node's name on the configuration page to collapse or expand its settings. The browser remembers which nodes are collapsed.

Each saved node has one editable callback URL per topic. Clear a URL to end that subscription. Clear **Adopted** and save to return the node to orphan mode. Deleting a node only removes it from this server, so it must be put in orphan mode again before it can be adopted, or [force-adopted](#force-adopt-a-node).

The page shows the firmware version that every node reports in its announcements and callbacks. Versions are kept in memory, so a node shows **Firmware unknown** after a server restart until it is heard from again.

## Garage nodes

To put a garage node in orphan mode, hold its GP9 button for 10 to 15 seconds or send `POST /api/v1/mode` with `mode=orphan`. A new one starts in that mode after its Wi-Fi setup.

Each saved garage node also shows its door position, light and mode. Its name can only be changed on the node's own setup page, and a renamed node must be adopted again. Its border turns orange when nothing has arrived within `GARAGE_HEARTBEAT_TIMEOUT_SECONDS` (default 75). It sends a heartbeat every `GARAGE_HEARTBEAT_INTERVAL_SECONDS` (default 30).

## Mobile page

Open `http://<server-ip>:5124/mobile` on a phone to operate the door and the light of each adopted garage node. The page has no login, so anyone on the network can operate the door. From a public address, the [key](#access-from-public-addresses) is needed.

The icons show the last state that the node sent, and each button sends it one pulse with `POST /api/nodes/garage/<name>/port/pulse` or `.../light/pulse`. The node decides what a pulse does and keeps track of the door: see [Door state](../garage-node/README.md#door-state).

The icons are the `garage-*.svg` and `light-*.svg` files in `driveway/static/img`. **Fout!** means that there is no current heartbeat or that both limit switches are active. After a server restart, it shows until the node's next callback, at most `GARAGE_HEARTBEAT_INTERVAL_SECONDS` later.

### Install as an app on Android

Open the page in Chrome through the [public address](#access-from-public-addresses), `https://<public-name>/<key>/mobile`, and choose **Install app** or **Add to Home screen** in the menu. Chrome only installs a page as an app over HTTPS, so `http://<server-ip>:5124/mobile` gives a plain shortcut at most. The app needs a connection to the server.

The app keeps the address with the key. After replacing the key, remove the app and install it again from the new address. To build the app, Chrome sends that address to a Google service, so Google receives the key too.

The app is described in `driveway/static/mobile.webmanifest`. Its icons, `app-*.png` in `driveway/static/img`, were made from `garage-closed.svg`, because Android needs PNG files. The maskable one has a background and a margin, so that Android can cut it to the shape of the other icons.

## Received beacon callbacks

Beacon observations are held in memory and shown at `http://localhost:5124/received` (latest 200 displayed, up to 1000 retained until server restart).

## Heartbeats

Saved nodes have a green border while heartbeats are current and an orange border when no heartbeat has arrived within `HEARTBEAT_TIMEOUT_SECONDS` (default 10 seconds, configurable in `instance/config.py`). The server sets adopted scanners to send heartbeats every `NODE_HEARTBEAT_INTERVAL_SECONDS` (default 5 seconds).

## Calibrate page

Open `http://<server-ip>:5124/calibrate` on a phone to record which RSSI the scanners measure at each position of the car. A scanner only reports beacons that pass their [filter](#network-and-node-api), so set a low minimum RSSI, such as -127, for the tag in the car first. The page shows the type and name that are saved with the filter, looked up by the MAC address of the beacon.

The driveway has five areas: A (not at home), B (between the road and scanner 1), C (between scanners 1 and 2), D (between scanner 2 and the garage) and E (in the garage). Click **Start recording**, and push a round button when the car is in an area, and an arrow button when it crosses between two areas, in either direction. Every push is recorded, also a second one of the same button, and buttons can be skipped.

The server derives the trips and their direction from the order and the times of the pushes. A trip ends when the car turns, or after five minutes without a push, and counts if it goes from D or E to A or B, or back. The page shows how many trips it has since the start. The pushed buttons of the current trip are green.

The server records the beacons until you click **Stop recording**, also when the page is closed. It stops by itself two hours after the start. The position buttons only work while it records. It uses these tables, with times in UTC:

- `calibration_beacons`: `received_at`, `scanner`, `beacon_mac`, `rssi` and the scanner's `uptime_ms`.
  The type and name are in `beacons`: join on `beacons.mac_address = calibration_beacons.beacon_mac`.
- `calibration_marks`: `pressed_at` and `position`, which is an area (`C`) or a crossing (`C-D`).

Without a connection, for example when the phone leaves the Wi-Fi, the page keeps the pushes and sends them later with the time at which they were made. A start or stop only takes effect when it reaches the server. Use the [public address](#access-from-public-addresses) to stay connected on mobile data.

## Leaving and returning

The server follows every beacon that has a [filter](#network-and-node-api), and recognizes when the car it is in leaves or returns. Keep the tag in the car: someone who walks past both scanners with it looks the same.

Scanner 1 is at the front corner of the house and scanner 2 at the back corner, facing each other. Their node names are `scanner-1` and `scanner-2`; set `FRONT_SCANNER` and `BACK_SCANNER` in `instance/config.py` if yours have other names. The events are recognized between the road and scanner 1:

- **Leaving**: since its last return, the tag passed scanner 1 after scanner 2, and both scanners now receive it much weaker than between the scanners. A car that stops on the driveway and goes back to the garage does not leave.
- **Returning**: the tag was away, and scanner 1 starts to receive it better than scanner 2. Since it left, its signal must have been weak or absent for 15 seconds, so that a car waiting at the road does not open the door. A car that comes back sooner has to open the door itself.

A new tag counts as being at home. If leaving is missed, the tag still counts as being at home, so its next return is not recognized either. After that it is right again.

The signal levels are relative to the strongest signal of the tag at the scanners. That comes from the trips recorded on the [calibrate page](#calibrate-page), so calibrate a new type of tag first, and restart the server to use the latest 10 trips. The levels then follow the median of the last 10 times that the tag left, by at most 10 dB. The log gets a warning if the signal of a tag becomes weak, or if far fewer beacons are received than usual. The detection is in `driveway/detection.py`.

If **Operate the garage automatically** is on, on the configuration page, the server then operates the adopted garage node. It is off at first, and there must be exactly one garage node.

| Event | Door | Light |
|---|---|---|
| Returning | Opens, also if it is closing | On |
| Leaving | Closes. If it is still opening, the server waits until it is open. | Off |

If the door does not start to move within six seconds, the server sends one more pulse, because the opener can miss a pulse while it finishes a movement. A door that is stopped halfway is left as it is, because the direction of the next pulse is not certain. If the door was closed, the garage node switches the light off again after five minutes. If it was already open, the light stays on until it is switched off.

**The door closes without anyone watching.** Only use this with a door that stops or reverses by itself when something is in the way.

The configuration page shows the latest events and what was done, and the log has them too. The table `tag_events` has all events, with times in UTC. `trip_beacons` has the beacons received from a minute before a tag passes a scanner until two minutes after, for 30 days.
