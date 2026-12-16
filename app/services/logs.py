"""Local diagnostic logs for launcher-managed services and startup helpers."""

import re
from datetime import datetime
from pathlib import Path

from .commands import AI, API, MYSQL, REDIS, WEB, WEB_REPAIR
from .tools import CONFIG, MYSQL_INIT


FILES = {
    MYSQL: "mysql.log", REDIS: "redis.log", WEB: "manager-web.log",
    API: "manager-api.log", AI: "xiaozhi-server.log",
    WEB_REPAIR: "web-repair.log", MYSQL_INIT: "mysql-init.log", CONFIG: "config.log",
}
MAX_BYTES = 5 * 1024 * 1024
MAX_LINE = 32768
_ANSI = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*?(?:\x07|\x1b\\))")
_SECRET = re.compile(
    r"""(?:(?:\b|_)(?:authorization|cookie|password|passwd|pwd|secret(?:[_-]?key)?|"""
    r"""(?:access|refresh)?token|api[_-]?key)|密码|密钥)["']?\s*[:=]\s*|\bbearer\s+""",
    re.IGNORECASE,
)
_CREDENTIALS = re.compile(r"(://)[^/\s@]+:[^/\s@]+@")


def clean(line: str) -> str:
    line = _ANSI.sub("", line).replace("\b", "").rstrip()
    line = _CREDENTIALS.sub(r"\1***@", line)
    match = _SECRET.search(line)
    return line[:match.end()] + "***" if match else line


class ServiceLogs:
    def __init__(self, root: Path):
        self.folder = root / "logs"
        self.pending = {}
        self.error = ""
        self.event("启动器已打开")

    def event(self, message: str):
        self._append("launcher.log", message.splitlines())

    def opened(self, name: str):
        if name in FILES:
            self.event(f"启动 {name} · {FILES[name]}")
            self._append(FILES[name], [f"=== 启动 {name} ==="])

    def output(self, name: str, text: str):
        if name not in FILES:
            return
        # Decode and redact whole lines even when QProcess splits a secret or ANSI code.
        lines = (self.pending.pop(name, "") + text).replace("\r", "\n").split("\n")
        self.pending[name] = lines.pop()[:MAX_LINE]
        if lines:
            self._append(FILES[name], lines)

    def finished(self, name: str, code: int):
        if name in FILES:
            self.output(name, "\n")
            self.pending.pop(name, None)
            self.event(f"结束 {name} · 返回码 {code}")

    def _append(self, filename, lines):
        stamp = datetime.now().isoformat(sep=" ", timespec="milliseconds")
        entries = []
        for line in lines:
            line = clean(line[:MAX_LINE])
            if line:
                entries.append(f"[{stamp}] {line}\n")
        if not entries:
            return
        try:
            self.folder.mkdir(exist_ok=True)
            path = self.folder / filename
            if path.resolve() != path:
                raise OSError("日志路径被重定向")
            if path.exists() and path.stat().st_size >= MAX_BYTES:
                path.replace(path.with_suffix(".log.1"))
            with path.open("a", encoding="utf-8", errors="replace") as stream:
                stream.writelines(entries)
        except (OSError, RuntimeError) as exc:
            # A full disk or locked log must not interrupt terminal output or startup.
            self.error = f"部分日志未能保存 · {exc}"
