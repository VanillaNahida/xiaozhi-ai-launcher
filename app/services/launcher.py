"""One-click startup, with explicit readiness gates and first-run setup."""

from pathlib import Path
import socket
import time

from PySide6.QtCore import QObject, QTimer, Signal

from .commands import AI, API, MYSQL, PORTS, REDIS, WEB, services
from .processes import Processes
from . import mysql_setup
from .tools import CONFIG, MYSQL_INIT, tools

CONSOLE_URL = "http://127.0.0.1:8001"


def listening(port):
    with socket.socket() as sock:
        sock.settimeout(0.04)
        return sock.connect_ex(("127.0.0.1", port)) == 0


class Launcher(QObject):
    changed = Signal()
    error = Signal(str)
    browse = Signal(str)

    def __init__(self, root: Path, jobs: Processes):
        super().__init__()
        self.root, self.jobs = root, jobs
        self.phase = ""
        self.timer = QTimer(self)
        self.timer.setInterval(1000)
        self.timer.timeout.connect(self.tick)
        jobs.finished.connect(self.completed)
        self.error.connect(jobs.logs.event)
        self.deadline = 0

    @property
    def initialized(self):
        return mysql_setup.initialized(self.root)

    @property
    def configured(self):
        return ((self.root / "data/.config_init_success").is_file()
                and (self.root / "src/main/xiaozhi-server/data/.config.yaml").is_file())

    def run_tool(self, name):
        tool = next(t for t in tools(self.root) if t.name == name)
        self.jobs.start(tool.name, tool.commands)

    def begin(self):
        if self.phase:
            return
        initialized = self.initialized
        missing = [str(p) for cmd in services(self.root).values() for p in cmd.missing()
                   if initialized or p != self.root / mysql_setup.INI]
        if missing:
            self.error.emit("缺少运行文件，请检查一键包目录。\n" + "\n".join(missing))
            return
        busy = [f"{key} · {port}" for key, port in PORTS.items()
                if key not in self.jobs.active and listening(port)]
        if busy:
            self.error.emit("端口已被其他进程占用，请先检查以下服务。\n" + "\n".join(busy))
            return
        if not initialized:
            self.wait(MYSQL_INIT)
            self.run_tool(MYSQL_INIT)
        else:
            self.start_databases()

    def wait(self, phase):
        self.phase = phase
        if phase:
            self.jobs.logs.event(f"一键启动 · {phase}")
        self.changed.emit()

    def start_databases(self):
        self.wait("等待数据库")
        self.deadline = time.monotonic() + 90
        self.timer.start()
        for name in (MYSQL, REDIS, WEB):
            if self.phase:
                self.jobs.start(name, (services(self.root)[name],))

    def tick(self):
        if time.monotonic() >= self.deadline:
            self.cancel(f"{self.phase}超时，请查看对应终端。已启动的进程会保留。")
            return
        if self.phase == "等待数据库":
            if not all(listening(PORTS[n]) for n in (MYSQL, REDIS)):
                return
            self.wait("等待管理服务")
            self.deadline = time.monotonic() + 300
            self.jobs.start(API, (services(self.root)[API],))
        elif self.phase == "等待管理服务" and listening(PORTS[API]):
            if not self.configured and not listening(PORTS[WEB]):
                return
            self.timer.stop()
            if self.configured:
                self.start_ai()
            else:
                self.wait(CONFIG)
                self.browse.emit(CONSOLE_URL)
                self.run_tool(CONFIG)

    def start_ai(self):
        self.cancel()
        self.jobs.start(AI, (services(self.root)[AI],))

    def completed(self, name, code):
        if not self.phase:
            return
        if name == self.phase == MYSQL_INIT:
            if code == 0 and self.initialized:
                self.start_databases()
            else:
                self.cancel("数据库初始化未完成，请查看初始化日志。")
        elif name == self.phase == CONFIG:
            if code == 0 and self.configured:
                self.start_ai()
            else:
                self.cancel("密钥尚未配置。完成配置后可再次一键启动。")
        elif name in PORTS:
            self.cancel(f"{name} 已退出，请检查终端日志。")

    def cancel(self, reason=""):
        self.timer.stop()
        self.wait("")
        if reason:
            self.error.emit(reason)
