"""Application version, read from version.txt in the project directory."""

import re

from driveway.config import BASE_DIR

VERSION_FILE = BASE_DIR / "version.txt"
# Each entry is a line such as "0.1: initial version".
_VERSION_LINE = re.compile(r"^\s*v?(\d+(?:\.\d+)*)\s*(?::|$)", re.IGNORECASE | re.MULTILINE)


def get_version() -> str:
    """Return the highest version listed, or an empty string if there is none."""
    try:
        text = VERSION_FILE.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeDecodeError):
        return ""
    versions = _VERSION_LINE.findall(text)
    return max(versions, key=lambda value: [int(part) for part in value.split(".")], default="")
