"""One-click launcher and per-service controls."""

import math

from PySide6.QtCore import Qt, Signal, QRectF
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import (FluentIcon as Icon, PrimaryPushButton, PushButton,
                            StrongBodyLabel, TransparentPushButton, isDarkTheme)

from ..services.commands import AI, API, MYSQL, PORTS, REDIS, WEB, WEB_REPAIR
from .branding import LOGO, service_icon
from .widgets import Page, Row, muted

DETAILS = {
    MYSQL: "关系数据库",
    REDIS: "缓存服务",
    WEB: "智控台网页",
    API: "智控台接口",
    AI: "语音交互服务",
}


class Banner(QWidget):
    """Draw a small voice assistant and sound wave at any display scale."""

    def __init__(self):
        super().__init__()
        self.setFixedHeight(178)
        self.logo = QPixmap(str(LOGO))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(25, 19, 20, 20)
        layout.setSpacing(6)
        heading = QLabel("小智 AI 全模块服务")
        heading.setStyleSheet("font: 700 25px 'MiSans';color:" +
                              ("#E6FFFE" if isDarkTheme() else "#123F4C"))
        layout.addWidget(heading)
        self.caption = QLabel()
        self.caption.setStyleSheet("font: 14px 'MiSans';color:" +
                                   ("#B9DEDF" if isDarkTheme() else "#39606C"))
        layout.addWidget(self.caption)
        layout.addStretch()
        self.launch = PrimaryPushButton(Icon.PLAY_SOLID, "一键启动")
        self.launch.setFixedSize(164, 44)
        self.stop = PushButton(Icon.POWER_BUTTON, "全部停止")
        self.stop.setFixedHeight(44)
        actions = QHBoxLayout()
        actions.addWidget(self.launch)
        actions.addSpacing(5)
        actions.addWidget(self.stop)
        actions.addStretch()
        layout.addLayout(actions)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        g = QLinearGradient(0, 0, self.width(), 80)
        g.setColorAt(0, QColor("#16353E" if isDarkTheme() else "#E0F6F7"))
        g.setColorAt(1, QColor("#174E53" if isDarkTheme() else "#AFEAE1"))
        p.setPen(Qt.NoPen)
        p.setBrush(g)
        p.drawRoundedRect(self.rect(), 16, 16)
        if self.width() < 605:
            return
        p.translate(self.width() - 153, 88)
        for radius in (83, 111, 138):
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(255, 255, 255, 78), 1.3))
            p.drawEllipse(QRectF(-radius, -radius, radius * 2, radius * 2))
        p.setPen(Qt.NoPen)
        for i in range(-16, 17):
            h = 6 + 26 * (1 + math.cos(i * 1.42)) * (1 - abs(i) / 22)
            p.setBrush(QColor(18, 171, 159, 145))
            p.drawRoundedRect(QRectF(i * 8 - 2, -h / 2, 4, h), 2, 2)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(-72, -72, 144, 144, self.logo)


class HomePage(Page):
    toggle = Signal(str)
    logs = Signal(str)

    def __init__(self):
        super().__init__("home", "服务概览")
        self.web = PushButton(Icon.GLOBE, "打开智控台")
        self.header.addWidget(self.web)
        self.banner = Banner()
        self.content.addWidget(self.banner)
        self.content.addSpacing(8)
        header = QHBoxLayout()
        header.addWidget(StrongBodyLabel("服务列表"))
        header.addStretch()
        self.count = muted()
        header.addWidget(self.count)
        self.content.addLayout(header)
        self.rows = {}
        for name, label in DETAILS.items():
            card = Row(service_icon(name), name, f"{label}   ·   端口 {PORTS[name]}")
            status = card.add(QLabel())
            status.setFixedWidth(82)
            logs = card.add(TransparentPushButton(Icon.COMMAND_PROMPT, "终端"))
            logs.clicked.connect(lambda checked=False, n=name: self.logs.emit(n))
            toggle = card.add(PushButton("启动"))
            toggle.setFixedWidth(76)
            toggle.clicked.connect(lambda checked=False, n=name: self.toggle.emit(n))
            self.rows[name] = (status, toggle, logs)
            self.content.addWidget(card)
        self.content.addStretch()

    def refresh(self, jobs, launcher):
        count = len(PORTS.keys() & jobs.active.keys())
        self.count.setText(f"{count} / 5 个服务进程运行中")
        repairing = WEB_REPAIR in jobs.active
        self.banner.launch.setEnabled(not launcher.phase and count < 5 and not jobs.stopping and not repairing)
        self.banner.stop.setEnabled(bool(jobs.active) or bool(launcher.phase))
        if repairing:
            caption = "正在修复管理前端依赖，请在终端查看进度。"
        elif launcher.phase:
            caption = f"正在启动   ·   {launcher.phase}，请在终端查看进度。"
        elif count == 5:
            caption = "五个服务进程均已启动，可在终端查看运行日志。"
        elif not launcher.initialized:
            caption = "首次启动会引导你初始化数据库并配置服务器密钥。"
        else:
            caption = "启动数据库、智控台和语音服务。每个服务都有独立终端。"
        self.banner.caption.setText(caption)
        for name, (status, toggle, logs) in self.rows.items():
            running = name in jobs.active
            logs.setEnabled(running)
            stopping = name in jobs.stopping
            color = ("#53D9BE" if isDarkTheme() else "#008573") if running else "#8795A3"
            status.setStyleSheet(f"color:{color};font:13px 'MiSans'")
            status.setText("●  正在停止" if stopping else ("●  运行中" if running else "●  未启动"))
            toggle.setEnabled(not stopping and not launcher.phase and (not repairing or running))
            toggle.setText("停止" if running else "启动")
