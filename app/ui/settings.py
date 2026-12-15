"""Grouped server maintenance actions and desktop update preferences."""

import os
import threading
from pathlib import Path
from PySide6.QtCore import QProcess, QProcessEnvironment, QSettings, Signal
from qfluentwidgets import (CheckBox, SpinBox, ComboBox, FluentIcon as Icon,
                            InfoBar, PrimaryPushButton, PushButton)

import updates
from ..services.commands import ROOT
from ..services.tools import tools
from .branding import app_icon
from .widgets import Page, Row, muted


SHORTCUT_NAME = "小智AI服务端启动器"
SHORTCUT_SCRIPT = """
$ErrorActionPreference = 'Stop'
$folder = [Environment]::GetFolderPath($env:LINK_FOLDER)
if (!$folder) { throw 'Missing special folder' }
$path = Join-Path $folder ($env:LINK_NAME + '.lnk')
$shell = New-Object -ComObject WScript.Shell
$link = $shell.CreateShortcut($path)
$link.TargetPath = $env:LINK_TARGET
$link.WorkingDirectory = Split-Path -LiteralPath $env:LINK_TARGET
$link.Arguments = ''
$link.IconLocation = $env:LINK_TARGET + ',0'
$link.Save()
if (!(Test-Path -LiteralPath $path)) { throw 'Shortcut missing' }
"""


class ToolsPage(Page):
    requested = Signal(str)

    def __init__(self):
        super().__init__("tools", "配置与工具")
        self.migrate = PushButton(Icon.FOLDER, "迁移旧版配置")
        self.header.addWidget(self.migrate)
        self.section("启动器")
        row = Row(app_icon(), SHORTCUT_NAME, "为当前用户创建快捷方式，同名快捷方式会更新。")
        self.shortcuts = {}
        for label, folder in (("发送到桌面", "DesktopDirectory"), ("添加到开始菜单", "Programs")):
            button = row.add(PushButton(label))
            self.shortcuts[folder] = button
            button.clicked.connect(lambda _, dest=folder: self.create_shortcut(dest))
        self.content.addWidget(row)
        self.shortcut = QProcess(self)
        self.shortcut.finished.connect(self.shortcut_finished)
        self.shortcut.errorOccurred.connect(self.shortcut_error)
        icons = [Icon.FINGERPRINT, Icon.LIBRARY, Icon.EDIT, Icon.MICROPHONE, Icon.SPEED_HIGH,
                 Icon.COMMAND_PROMPT, Icon.ZIP_FOLDER, Icon.CODE, Icon.DOWNLOAD, Icon.MUSIC]
        group = None
        for tool, icon in zip(tools(ROOT), icons):
            if tool.group != group:
                group = tool.group
                self.section(group)
            row = Row(icon, tool.name, tool.description)
            action = row.add(PushButton("打开" if not tool.warning else "执行"))
            action.setFixedWidth(82)
            action.clicked.connect(lambda _, name=tool.name: self.requested.emit(name))
            self.content.addWidget(row)
        self.content.addStretch()


    def create_shortcut(self, folder):
        target = ROOT / "XiaozhiDesktop.exe"
        if not target.is_file():
            InfoBar.error("无法创建快捷方式", "找不到 XiaozhiDesktop.exe", parent=self.window())
            return
        for button in self.shortcuts.values():
            button.setEnabled(False)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("LINK_FOLDER", folder)
        env.insert("LINK_NAME", SHORTCUT_NAME)
        env.insert("LINK_TARGET", str(target))
        self.shortcut.setProcessEnvironment(env)
        powershell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        self.shortcut.start(str(powershell), ["-NoProfile", "-NonInteractive", "-Command", SHORTCUT_SCRIPT])

    def shortcut_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.shortcut_finished(-1)

    def shortcut_finished(self, code):
        for button in self.shortcuts.values():
            button.setEnabled(True)
        if code == 0:
            folder = self.shortcut.processEnvironment().value("LINK_FOLDER")
            location = "桌面" if folder == "DesktopDirectory" else "开始菜单"
            InfoBar.success("快捷方式已创建", f"已将{SHORTCUT_NAME}添加到{location}", parent=self.window())
        else:
            InfoBar.error("创建失败", "请检查 Windows PowerShell 和目标目录写入权限。", parent=self.window())


class SettingsPage(Page):
    result = Signal(object)
    ready = Signal()


    def __init__(self):
        super().__init__("settings", "设置与更新")
        self.settings = QSettings("VanillaNahida", "XiaozhiDesktop")

        self.available = None
        self.busy = False
        self.section("桌面端")
        version = Row(app_icon(), f"小智 AI Desktop   v{updates.VERSION}", updates.REPO)
        self.check = version.add(PrimaryPushButton("检查更新"))
        self.check.clicked.connect(self.clicked)
        self.content.addWidget(version)
        source = Row(Icon.CLOUD_DOWNLOAD, "下载源", "按仓库的稳定版标签检查更新")
        self.source = source.add(ComboBox())
        self.source.addItems(list(updates.SOURCES))
        self.source.setCurrentText(self.settings.value("source", "CNB"))
        self.source.currentTextChanged.connect(self.source_changed)
        self.content.addWidget(source)
        self.auto = CheckBox("启动时静默检查更新")
        self.auto.setChecked(self.settings.value("checkOnStartup", True, type=bool))
        self.auto.toggled.connect(lambda b: self.settings.setValue("checkOnStartup", b))
        self.content.addWidget(self.auto)
        self.status = muted("更新会重启控制端，并保留服务端、配置、数据库及运行环境。")
        self.status.setWordWrap(True)
        self.content.addWidget(self.status)
        self.section("本地文件")
        self.path = Row(Icon.FOLDER, "一键包目录", str(ROOT))
        self.content.addWidget(self.path)
        self.folder = self.path.add(PushButton("打开目录"))
        self.content.addWidget(Row(Icon.CODE, "内置 Python", str(ROOT / "runtime/conda_env/python.exe")))
        self.section("终端")
        row = Row(Icon.FONT_SIZE, "终端字号", "同时调整日志和输入框，默认 12 px")
        self.size_box = row.add(SpinBox())
        self.size_box.setRange(9, 28)
        self.size_box.setSuffix(" px")
        self.size_box.setValue(self.settings.value("terminalSize", 12, type=int))
        self.size_box.valueChanged.connect(lambda value: self.settings.setValue("terminalSize", value))
        self.content.addWidget(row)
        self.section("窗口")
        self.content.addWidget(Row(Icon.FONT, "内嵌字体", "本软件使用 MiSans 字体。终端使用 JetBrains Mono，中文回退至 MiSans。"))
        self.content.addWidget(Row(Icon.HIDE, "关闭时最小化到托盘", "再次启动会恢复已有窗口。要完全退出，请使用托盘菜单。"))
        self.content.addStretch()
        self.result.connect(self.handle)
        if updates.RECOVERED:
            self.status.setText("上次更新未成功，已回滚。详见 desktop-update.log。")

    def source_changed(self, value):
        self.settings.setValue("source", value)
        self.available = None
        self.check.setText("检查更新")
        self.status.setText(f"当前使用 {value}。")

    def clicked(self):
        if self.available:
            self.ready.emit()
        else:
            self.fetch()

    def fetch(self):
        if self.busy:
            return
        self.busy = True
        self.source.setEnabled(False)
        self.check.setEnabled(False)
        source = self.source.currentText()
        self.status.setText(f"正在读取 {source} 的版本标签…")

        def worker():
            try:
                from updates.sources import notes
                update = updates.check(source)
                result = (update, notes(update)) if update else None
            except Exception as exc:
                result = exc
            self.result.emit(result)
        threading.Thread(target=worker, daemon=True).start()

    def handle(self, result):
        self.busy = False
        self.source.setEnabled(True)
        self.check.setEnabled(True)
        if isinstance(result, Exception):
            self.status.setText(f"检查失败 · {result}")
        elif result is None:
            self.status.setText("没有发现更高版本。")
        else:
            self.available, self.notes = result
            self.check.setText("查看更新")
            self.status.setText(f"发现新版本 {self.available.tag}")
            self.ready.emit()
