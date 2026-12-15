"""Grouped server maintenance actions and desktop update preferences."""

import threading
from PySide6.QtCore import QSettings, Signal
from qfluentwidgets import (CheckBox, SpinBox, ComboBox, FluentIcon as Icon,
                            PrimaryPushButton, PushButton)

import updates
from ..services.commands import ROOT
from ..services.tools import tools
from .branding import app_icon
from .widgets import Page, Row, muted


class ToolsPage(Page):
    requested = Signal(str)

    def __init__(self):
        super().__init__("tools", "配置与工具")
        self.migrate = PushButton(Icon.FOLDER, "迁移旧版配置")
        self.header.addWidget(self.migrate)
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
