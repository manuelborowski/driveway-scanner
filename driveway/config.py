"""Application configuration."""
import re
import runpy
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = Path(__file__).resolve().parent / "static"
LOG_DIR = BASE_DIR / "log"
DB_PATH = ADOPT_GROUP = ADOPT_PORT = ADOPT_INTERFACE = WEB_PORT = CALLBACK_BASE_URL = PUBLIC_KEY = ""
HEARTBEAT_TIMEOUT_SECONDS = 10
NODE_HEARTBEAT_INTERVAL_SECONDS = 5
GARAGE_HEARTBEAT_TIMEOUT_SECONDS = 75
GARAGE_HEARTBEAT_INTERVAL_SECONDS = 30
# Names of the scanner nodes at the front and back corner of the house.
FRONT_SCANNER = "scanner-1"
BACK_SCANNER = "scanner-2"
MAC_PATTERN = re.compile(r"^(?:[0-9A-Fa-f]{12}|(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2})$")

_INSTANCE_CONFIG = BASE_DIR / "instance" / "config.py"
_CONFIGURABLE_SETTINGS = {
    "DB_PATH", "ADOPT_GROUP", "ADOPT_PORT", "ADOPT_INTERFACE", "WEB_PORT", "CALLBACK_BASE_URL",
    "HEARTBEAT_TIMEOUT_SECONDS", "NODE_HEARTBEAT_INTERVAL_SECONDS", "GARAGE_HEARTBEAT_TIMEOUT_SECONDS",
    "GARAGE_HEARTBEAT_INTERVAL_SECONDS", "PUBLIC_KEY", "FRONT_SCANNER", "BACK_SCANNER"
}
if _INSTANCE_CONFIG.is_file():
    _overrides = runpy.run_path(str(_INSTANCE_CONFIG))
    for _setting in _CONFIGURABLE_SETTINGS.intersection(_overrides):
        globals()[_setting] = _overrides[_setting]

DB_PATH = Path(DB_PATH).expanduser()
if not DB_PATH.is_absolute():
    DB_PATH = BASE_DIR / DB_PATH
ADOPT_PORT = int(ADOPT_PORT)
WEB_PORT = int(WEB_PORT)
HEARTBEAT_TIMEOUT_SECONDS = int(HEARTBEAT_TIMEOUT_SECONDS)
NODE_HEARTBEAT_INTERVAL_SECONDS = int(NODE_HEARTBEAT_INTERVAL_SECONDS)
GARAGE_HEARTBEAT_TIMEOUT_SECONDS = int(GARAGE_HEARTBEAT_TIMEOUT_SECONDS)
GARAGE_HEARTBEAT_INTERVAL_SECONDS = int(GARAGE_HEARTBEAT_INTERVAL_SECONDS)
ADOPT_GROUP = str(ADOPT_GROUP)
ADOPT_INTERFACE = str(ADOPT_INTERFACE).strip()
CALLBACK_BASE_URL = str(CALLBACK_BASE_URL).strip().rstrip("/")
PUBLIC_KEY = str(PUBLIC_KEY)
if PUBLIC_KEY and not re.fullmatch(r"[A-Za-z0-9_-]{16,}", PUBLIC_KEY):
    raise ValueError("PUBLIC_KEY must be at least 16 letters, digits, hyphens or underscores")


def heartbeat_interval(node_type: str) -> int:
    """Seconds between the heartbeats of a node of this type."""
    return GARAGE_HEARTBEAT_INTERVAL_SECONDS if node_type == "garage" else NODE_HEARTBEAT_INTERVAL_SECONDS


def heartbeat_timeout(node_type: str) -> int:
    """Seconds without a heartbeat after which a node of this type is shown as stale."""
    return GARAGE_HEARTBEAT_TIMEOUT_SECONDS if node_type == "garage" else HEARTBEAT_TIMEOUT_SECONDS
