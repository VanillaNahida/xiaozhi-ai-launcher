"""Shared full-colour artwork for desktop and Windows shell surfaces."""

from pathlib import Path

from PySide6.QtGui import QIcon
from ..services.commands import AI, API, MYSQL, REDIS, WEB

LOGO = Path(__file__).resolve().parents[1] / "assets/xiaozhi-logo.png"
SERVICE_LOGOS = {MYSQL: "mysql.svg", REDIS: "redis.svg", WEB: "vuejs.svg",
                 API: "java.svg", AI: "xiaozhi-logo.ico"}


def app_icon():
    return QIcon(str(LOGO.with_suffix(".ico")))


def service_icon(name):
    return QIcon(str(LOGO.with_name(SERVICE_LOGOS[name])))
