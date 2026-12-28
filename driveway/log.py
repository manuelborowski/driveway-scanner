"""Logging to the console and to files in the log directory."""

import logging
from logging.handlers import RotatingFileHandler

from driveway.config import LOG_DIR, PUBLIC_KEY

LOG_FILE = LOG_DIR / "driveway-scanner.log"
MAX_BYTES = 5_000_000
OLD_FILES = 5


class LogFormatter(logging.Formatter):
    """Local time, level, function name and message, without the public key."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)-8s %(funcName)s: %(message)s")

    def formatMessage(self, record: logging.LogRecord) -> str:
        # Names in a message can come from a request. A line break in one must not look like a new entry.
        return super().formatMessage(record).rstrip().replace("\r", "\\r").replace("\n", "\\n")

    def format(self, record: logging.LogRecord) -> str:
        text = super().format(record)
        return text.replace(PUBLIC_KEY, "<key>") if PUBLIC_KEY else text


def setup_logging() -> None:
    """Log this server from INFO, and the libraries from WARNING.

    Uvicorn prints its own messages, so those only need the file. Its access log has a line for every
    heartbeat and page refresh, and is left out of the file.
    """
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    file = RotatingFileHandler(LOG_FILE, maxBytes=MAX_BYTES, backupCount=OLD_FILES, encoding="utf-8")
    console = logging.StreamHandler()
    for handler in (file, console):
        handler.setFormatter(LogFormatter())
        logging.getLogger().addHandler(handler)
    logging.getLogger("uvicorn").addHandler(file)
    logging.getLogger("driveway").setLevel(logging.INFO)
