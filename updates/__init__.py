"""Desktop update API. Network activity runs on the caller's worker thread."""

from .sources import REPO, SOURCES, VERSION, Branch, Update, check
from .install import RECOVERED, confirm_startup, discard, launch, prepare

__all__ = [
    "REPO", "SOURCES", "VERSION", "RECOVERED", "Branch", "Update",
    "check", "prepare", "launch", "discard", "confirm_startup",
]
