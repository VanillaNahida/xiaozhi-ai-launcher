"""Wire pages, tray actions and process events without owning command definitions."""

import os
import subprocess
import time
import uuid
from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QSystemTrayIcon
from qfluentwidgets import (Action, FluentIcon as Icon, FluentWindow, InfoBar, MessageBox,
                            NavigationItemPosition, SystemTrayMenu)

import updates
from ..services.commands import AI, MYSQL, PORTS, ROOT, WEB, WEB_REPAIR, services, web_command
from ..services.launcher import CONSOLE_URL, Launcher, listening
from ..services.processes import Processes
from ..services.tools import CONFIG, MYSQL_INIT, PACK_UPDATE, SERVER_UPDATE, TEST_PAGE, tools
from .analysis import AnalysisPage
from .branding import app_icon
from .home import HomePage
from .migration import MigrationDialog
from .mysql_setup import MySQLDialog
from ..services.mysql_setup import existing
from ..services.migration import WELCOME
from .about import AboutPage
from .settings import SettingsPage, ToolsPage
from .terminal import TerminalPage


class Window(FluentWindow):
    def __init__(self):
        super().__init__()
        self.setMicaEffectEnabled(False)
        area = self.screen().availableGeometry()
        self.resize(min(1100, area.width() - 48), min(770, area.height() - 48))
        self.setMinimumSize(815, 560)
        self.move(area.center() - self.rect().center())
        self.setWindowTitle("小智 AI Desktop")
        self.setWindowIcon(app_icon())
        self.navigationInterface.setExpandWidth(190)
        self.navigationInterface.setMinimumExpandWidth(970)
        self.jobs = Processes(ROOT)
        self.home, self.terminal = HomePage(), TerminalPage()
        self.analysis = AnalysisPage(ROOT, self.jobs.logs)
        self.tools, self.settings = ToolsPage(), SettingsPage()
        self.addSubInterface(self.home, Icon.HOME, "服务概览")
        self.addSubInterface(self.terminal, Icon.COMMAND_PROMPT, "终端")
        self.addSubInterface(self.analysis, Icon.ROBOT, "AI 分析")
        self.addSubInterface(self.tools, Icon.DEVELOPER_TOOLS, "配置与工具")
        self.addSubInterface(self.settings, Icon.SETTING, "设置与更新", NavigationItemPosition.BOTTOM)
        self.about = AboutPage()
        self.addSubInterface(self.about, Icon.INFO, "关于", NavigationItemPosition.BOTTOM)
        self.about.check.clicked.connect(self.settings.clicked)
        self.settings.checking.connect(self.about.check.setDisabled)
        self.navigationInterface.expand(useAni=False)

        self.launcher = Launcher(ROOT, self.jobs)
        self.exiting = False
        self.setup_active = False
        self.jobs.opened.connect(self.opened)
        self.jobs.output.connect(self.terminal.append_output)
        self.jobs.finished.connect(self.finished)
        self.jobs.changed.connect(self.refresh)
        self.launcher.changed.connect(self.refresh)
        self.launcher.error.connect(self.warn)
        self.launcher.browse.connect(self.browse)
        self.home.toggle.connect(self.toggle)
        self.home.logs.connect(self.logs)
        self.home.banner.launch.clicked.connect(self.start_all)
        self.home.banner.stop.clicked.connect(self.stop_all)
        self.home.web.clicked.connect(lambda: self.browse(CONSOLE_URL))
        self.terminal.stopRequested.connect(self.stop)
        self.terminal.inputSubmitted.connect(self.jobs.send)
        self.tools.requested.connect(self.tool)
        self.tools.migrate.clicked.connect(lambda: self.migrate())
        self.settings.folder.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(ROOT))))
        self.settings.repair_web.clicked.connect(self.repair_web)
        self.settings.ready.connect(self.install)
        self.server_update = None
        self.updater = None
        self.terminal.set_font_size(self.settings.size_box.value())
        self.settings.size_box.valueChanged.connect(self.terminal.set_font_size)
        self.init_tray()
        self.refresh()

    def welcome(self):
        if not (ROOT / WELCOME).exists():
            self.migrate(first=True)
        if self.settings.auto.isChecked() and not updates.RECOVERED:
            QTimer.singleShot(750, self.settings.fetch)

    def migrate(self, first=False):
        if self.setup_active or self.jobs.active or self.launcher.phase or self.settings.busy:
            self.warn("迁移前请停止全部服务和终端，并完成桌面更新。")
            return
        self.setup_active = True
        try:
            dialog = MigrationDialog(self, first)
            dialog.exec()
            dialog.deleteLater()
        finally:
            self.setup_active = False
            self.refresh()

    def init_tray(self):
        self.tray = QSystemTrayIcon(self.windowIcon(), self)
        self.menu = SystemTrayMenu(parent=self)
        for icon, text, action in [(self.windowIcon(), "显示小智 AI", self.restore),
                                    (Icon.POWER_BUTTON, "停止服务并退出", self.quit_app)]:
            item = Action(icon, text, self)
            item.triggered.connect(action)
            self.menu.addAction(item)
        self.tray.setContextMenu(self.menu)
        self.tray.activated.connect(lambda reason: self.restore() if reason in (
            QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick) else None)
        self.tray.setToolTip("小智 AI Desktop")
        self.tray.show()

    def warn(self, message):
        if self.isVisible():
            InfoBar.warning("小智 AI", message, parent=self, duration=6500)
        else:
            self.tray.showMessage("小智 AI", message)

    def confirm(self, title, text, action):
        dialog = MessageBox(title, text, self)
        dialog.yesButton.setText(action)
        dialog.cancelButton.setText("取消")
        return dialog.exec()

    def refresh(self):
        self.home.refresh(self.jobs, self.launcher)
        repairing = WEB_REPAIR in self.jobs.active
        self.settings.repair_web.setText("查看进度" if repairing else "修复依赖")
        if self.exiting and not self.jobs.active:
            self.tray.hide()
            QApplication.exit()

    def opened(self, name):
        self.terminal.open_tab(name)
        self.terminal.set_running(name, True)

    def logs(self, name):
        self.terminal.open_tab(name)
        self.switchTo(self.terminal)

    def finished(self, name, code):
        self.terminal.finish(name, code)
        if name == WEB_REPAIR and code == 0:
            InfoBar.success("前端依赖已修复", "现在可以启动管理前端。", parent=self)
        elif code and name not in self.jobs.stopping and code != -1:
            self.warn(f"{name} 已退出，退出码 {code}。请查看终端。")

    def blocked(self):
        locked = self.setup_active or self.jobs.stopping or WEB_REPAIR in self.jobs.active or any(
            t.requires_idle and t.name in self.jobs.active for t in tools(ROOT))
        if locked:
            self.warn("请等待维护或停止操作完成。")
        return bool(locked)

    def repair_web(self):
        if WEB_REPAIR in self.jobs.active:
            self.logs(WEB_REPAIR)
            return
        if self.blocked():
            return
        if self.launcher.phase or WEB in self.jobs.active or listening(PORTS[WEB]):
            self.warn("请等待一键启动结束并停止管理前端，再修复依赖。")
            return
        self.jobs.start(WEB_REPAIR, (web_command(ROOT, repair=True),))
        self.switchTo(self.terminal)

    def start_all(self):
        if self.blocked() or self.launcher.phase:
            return
        if not self.launcher.initialized:
            if self.jobs.active:
                self.warn("首次初始化数据库前请先停止全部进程。")
                return
            try:
                if existing(ROOT):
                    self.tool(MYSQL_INIT)
                    return
            except OSError as exc:
                self.warn(str(exc))
                return
            if not self.confirm("首次启动", "将创建本地 MySQL 数据库，生成密码并写入管理 API 配置。凭据将保存在一键包的 MySQL密码.txt 中。", "初始化并启动"):
                return
        self.launcher.begin()
        if self.launcher.phase:
            self.switchTo(self.terminal)

    def toggle(self, name):
        if name in self.jobs.active:
            self.stop(name)
        elif not self.blocked():
            if name == MYSQL and not self.launcher.initialized:
                self.tool(MYSQL_INIT)
                return
            if name == AI and not self.launcher.configured:
                self.tool(CONFIG)
                return
            if listening(PORTS[name]):
                self.launcher.error.emit(f"{name} 端口 {PORTS[name]} 已被占用。")
                return
            self.jobs.start(name, (services(ROOT)[name],))
            self.switchTo(self.terminal)

    def tool(self, name):
        if name in self.jobs.active:
            self.logs(name)
            return
        if self.blocked():
            return
        tool = next(t for t in tools(ROOT) if t.name == name)
        if tool.requires_idle and (self.jobs.active or self.launcher.phase):
            self.warn("该操作需要独占一键包，请先停止全部服务和终端。")
            return
        if name == MYSQL_INIT:
            if self.settings.busy:
                self.warn("请等待桌面更新完成后再初始化。")
                return
            self.setup_active = True
            try:
                dialog = MySQLDialog(self, ROOT)
                dialog.exec()
                dialog.deleteLater()
            except OSError as exc:
                self.warn(str(exc))
            finally:
                self.setup_active = False
                self.refresh()
            return
        if tool.warning and not self.confirm(name, tool.warning, "继续"):
            return
        if tool.url and listening(8006):
            self.warn("测试页端口 8006 已被占用。")
            return
        if name == PACK_UPDATE:
            if self.updater is None:
                from updates import Branch
                self.start_updater(Branch(self.settings.source.currentText(), "main"), full=True)
            return
        if name == SERVER_UPDATE:
            from .server_update import ServerUpdate
            dialog = ServerUpdate(ROOT, self)
            self.server_update = dialog
            try:
                QTimer.singleShot(0, dialog.worker.start)
                dialog.exec()
            finally:
                self.server_update = None
                dialog.deleteLater()
                if dialog.quit_requested:
                    QTimer.singleShot(0, self.quit_app)
            return
        self.jobs.start(name, tool.commands)
        self.switchTo(self.terminal)
        if tool.url:
            self.open_when_ready(tool.url, 60)

    def open_when_ready(self, url, remaining):
        if TEST_PAGE not in self.jobs.active:
            return
        if listening(8006):
            self.browse(url)
        elif remaining:
            QTimer.singleShot(500, lambda: self.open_when_ready(url, remaining - 1))
        else:
            self.warn("测试页尚未就绪，请检查测试页日志。")

    @staticmethod
    def browse(url):
        QDesktopServices.openUrl(QUrl(url))

    def stop(self, name):
        if name in PORTS or name == self.launcher.phase:
            self.launcher.cancel()
        self.jobs.stop(name)

    def stop_all(self):
        self.launcher.cancel()
        self.jobs.stop_all()

    def closeEvent(self, event):
        event.ignore()
        if self.exiting:
            return
        if not self.settings.minimize.isChecked():
            if self.confirm("停止服务并退出？", "将停止启动器管理的所有服务和工具，并退出小智 AI。", "停止并退出"):
                self.quit_app()
        elif self.tray.isSystemTrayAvailable():
            self.hide()
        else:
            self.showMinimized()

    def restore(self):
        if self.isMinimized():
            self.showNormal()
        self.show()
        self.raise_()
        self.activateWindow()

    def quit_app(self):
        if self.server_update is not None:
            dialog = self.server_update
            dialog.reject()
            if dialog.busy:
                dialog.label.setText("正在等待更新任务结束并清理临时文件，随后退出…")
                dialog.quit_requested = True
            else:
                QTimer.singleShot(0, self.quit_app)
            return
        if self.setup_active:
            self.restore()
            return
        if self.exiting:
            return
        self.exiting = True
        self.setEnabled(False)
        self.stop_all()
        self.refresh()

    def install(self):
        if self.exiting or self.setup_active or self.server_update is not None:
            return
        if not self.isVisible() or self.isMinimized():
            self.tray.showMessage("发现新版本", self.settings.status.text())
            return
        from .update_dialog import UpdateDialog
        update = self.settings.available
        dialog = UpdateDialog(self, update, self.settings.notes)
        if dialog.exec():
            if self.blocked():
                return
            self.start_updater(update)
        dialog.deleteLater()

    def start_updater(self, update, full=False):
        if self.updater is not None:
            return
        self.ready_path = ROOT / "data" / (".updater-" + uuid.uuid4().hex)
        command = [str(ROOT / "runtime/conda_env/pythonw.exe"), "-m", "updates.progress",
                   update.source, update.tag, str(os.getpid()), self.ready_path.name]
        if full:
            command.append("--full")
        try:
            with (ROOT / "desktop-update.log").open("ab") as log:
                self.updater = subprocess.Popen(
                    command, cwd=ROOT, stdout=log, stderr=log, stdin=subprocess.DEVNULL)
        except OSError as exc:
            self.warn(f"无法启动更新器 · {exc}")
            return
        self.setEnabled(False)
        self.updater_deadline = time.monotonic() + 30
        QTimer.singleShot(100, self.check_updater)

    def check_updater(self):
        if self.updater.poll() is None:
            if self.ready_path.is_file():
                self.ready_path.unlink(missing_ok=True)
                self.quit_app()
                return
            if time.monotonic() < self.updater_deadline:
                QTimer.singleShot(100, self.check_updater)
                return
            self.updater.terminate()
        self.ready_path.unlink(missing_ok=True)
        self.updater = None
        self.setEnabled(True)
        self.warn("更新器未成功打开，主程序已保留。请查看 desktop-update.log。")
