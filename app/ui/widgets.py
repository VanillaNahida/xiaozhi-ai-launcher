"""Shared layout for scrollable pages and rows."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget
from qfluentwidgets import (CaptionLabel, ScrollArea, StrongBodyLabel,
                            SubtitleLabel, Theme, isDarkTheme)


def muted(text=""):
    label = CaptionLabel(text)
    label.setTextColor("#607181", "#B6C2CB")
    return label


class Page(ScrollArea):
    def __init__(self, name, heading):
        super().__init__()
        self.setObjectName(name)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setFrameShape(QFrame.NoFrame)
        view = QWidget()
        view.setObjectName(name + "View")
        self.setWidget(view)
        self.setStyleSheet(f"#{name}, #{name}View {{ background: transparent; border: none; }}")
        self.content = QVBoxLayout(view)
        self.content.setContentsMargins(28, 22, 28, 28)
        self.content.setSpacing(10)
        self.header = QHBoxLayout()
        self.header.addWidget(SubtitleLabel(heading))
        self.header.addStretch()
        self.content.addLayout(self.header)
        self.content.addSpacing(5)

    def section(self, title):
        self.content.addSpacing(10)
        self.content.addWidget(StrongBodyLabel(title))


class Row(QFrame):
    def __init__(self, icon, title, description, color="#05868B"):
        super().__init__()
        self.setObjectName("item")
        self.setStyleSheet(
            "QFrame#item {background:rgba(255,255,255,14);border:1px solid rgba(255,255,255,15);border-radius:10px}"
            if isDarkTheme() else
            "QFrame#item {background:rgba(255,255,255,205);border:1px solid #E1E7EB;border-radius:10px}")
        self.line = QHBoxLayout(self)
        self.line.setContentsMargins(16, 10, 15, 10)
        self.line.setSpacing(13)
        image = QLabel()
        image.setAlignment(Qt.AlignCenter)
        image.setFixedSize(38, 38)
        if isinstance(icon, QIcon):
            image.setPixmap(icon.pixmap(image.size(), image.devicePixelRatioF()))
        else:
            image.setStyleSheet(f"background:{color};border-radius:10px")
            image.setPixmap(icon.icon(Theme.DARK, color="#ffffff").pixmap(19, 19))
        self.line.addWidget(image)
        labels = QVBoxLayout()
        labels.setSpacing(2)
        heading = StrongBodyLabel(title)
        font = heading.font()
        font.setWeight(QFont.Medium)
        heading.setFont(font)
        labels.addWidget(heading)
        self.detail = muted(description)
        self.detail.setWordWrap(True)
        labels.addWidget(self.detail)
        self.line.addLayout(labels, 1)

    def add(self, widget):
        self.line.addWidget(widget)
        return widget
