"""Run sequential commands in named sessions. Only stop processes we started."""

import codecs
import re
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QTimer, Signal

from .commands import Command, MYSQL, REDIS, environment
from .logs import ServiceLogs
from .tools import CONFIG, CONFIG_HINT


class Processes(QObject):
    opened = Signal(str)
    output = Signal(str, str)
    finished = Signal(str, int)
    changed = Signal()

    def __init__(self, root: Path):
        super().__init__()
        self.root = root
        self.active: dict[str, QProcess] = {}
        self.stopping = set()
        self.logs = ServiceLogs(root)
        self.opened.connect(self.logs.opened)
        self.output.connect(self.logs.output)
        self.finished.connect(self.logs.finished)

    def start(self, name: str, commands: tuple[Command, ...]):
        if name in self.active:
            return
        self.opened.emit(name)
        self._run(name, commands)

    def _run(self, name, commands):
        command = commands[0]
        missing = command.missing()
        if missing:
            self.output.emit(name, "缺少必要文件或目录\n" + "\n".join(map(str, missing)) + "\n")
            self.finished.emit(name, -1)
            return
        proc = QProcess(self)
        env = environment(self.root)
        env.insert("PYTHONIOENCODING", command.encoding + ":replace")
        env.insert("FORCE_COLOR", "1")
        env.insert("TERM", "xterm-256color")
        proc.setProcessEnvironment(env)
        proc.setProperty("encoding", command.encoding)
        proc.setWorkingDirectory(str(command.cwd))
        proc.setProcessChannelMode(QProcess.MergedChannels)
        decoder = codecs.getincrementaldecoder(command.encoding)("replace")

        def read(final=False):
            text = decoder.decode(bytes(proc.readAllStandardOutput()), final=final)
            if text:
                self.output.emit(name, text)

        def done(code):
            if self.active.get(name) is not proc:
                return
            read(True)
            self.active.pop(name)
            proc.deleteLater()
            stopped = name in self.stopping
            self.stopping.discard(name)
            if not stopped and code == 0 and len(commands) > 1:
                self._run(name, commands[1:])
                return
            status = "已停止" if stopped else f"已退出，退出码 {code}"
            self.output.emit(name, f"\n{name} {status}\n")
            self.finished.emit(name, code if not stopped or code == 0 else -1)
            self.changed.emit()

        def error(reason):
            if reason == QProcess.FailedToStart:
                self.output.emit(name, proc.errorString() + "\n")
                done(-1)

        proc.readyReadStandardOutput.connect(read)
        proc.finished.connect(done)
        proc.errorOccurred.connect(error)
        self.active[name] = proc
        detail = CONFIG_HINT if name == CONFIG else command.cwd
        self.output.emit(name, f"\n▶  {name}    ·    {detail}\n")
        proc.start(str(command.exe), list(command.args))
        self.changed.emit()

    def send(self, name, text):
        if name in self.active and name not in self.stopping:
            proc = self.active[name]
            try:
                proc.write((text + "\r\n").encode(proc.property("encoding")))
            except UnicodeEncodeError:
                self.output.emit(name, "命令行不支持该字符，未发送。\n")

    def stop(self, name):
        if name not in self.active or name in self.stopping:
            return
        proc = self.active[name]
        self.stopping.add(name)
        self.output.emit(name, "\n正在停止…\n")
        self.changed.emit()
        if proc.state() == QProcess.Starting:
            proc.started.connect(lambda: self._terminate(name, proc))
        else:
            self._terminate(name, proc)

    def _terminate(self, name, proc):
        if self.active.get(name) is not proc:
            return

        def force():
            if self.active.get(name) is not proc or not proc.processId():
                return
            kill = QProcess(self)
            kill.finished.connect(kill.deleteLater)
            kill.start("taskkill.exe", ["/PID", str(proc.processId()), "/T", "/F"])

        if name not in (MYSQL, REDIS):
            force()
            return
        rt = self.root / "runtime"
        admin = QProcess(self)
        admin.finished.connect(admin.deleteLater)
        env = environment(self.root)
        if name == MYSQL:
            exe = rt / "mysql-8.4.7/bin/mysqladmin.exe"
            args = ["--no-defaults", "-h127.0.0.1", "-P3306", "-uroot", "shutdown"]
            try:
                text = (self.root / "MySQL密码.txt").read_text(encoding="utf8")
                match = re.search(r"^(?:你的MySQL数据库密码是|密码):\s*(\S+)", text, re.M)
                if match:
                    env.insert("MYSQL_PWD", match[1])
            except (OSError, UnicodeError):
                pass
        else:
            exe = rt / "Redis/redis-cli.exe"
            args = ["-h", "127.0.0.1", "-p", "6379", "shutdown"]
        # Only send administrative commands to a listener owned by this child.
        import psutil
        try:
            port = 3306 if name == MYSQL else 6379
            if any(c.status == psutil.CONN_LISTEN and c.laddr.port == port
                   for c in psutil.Process(proc.processId()).net_connections(kind="tcp")):
                admin.setProcessEnvironment(env)
                admin.start(str(exe), args)
                QTimer.singleShot(20000, force)
                return
        except psutil.Error:
            pass
        admin.deleteLater()
        force()

    def stop_all(self):
        for name in reversed(list(self.active)):
            self.stop(name)
