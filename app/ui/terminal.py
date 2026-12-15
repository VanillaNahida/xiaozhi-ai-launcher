"""Tabbed process console. The controller owns the processes and their lifetimes."""

import re

from PySide6.QtCore import QSize, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit, QStackedWidget,
    QTabBar, QToolButton, QVBoxLayout, QWidget,
)
from qfluentwidgets import (
    CaptionLabel, FluentIcon as Icon, MessageBox, PrimaryPushButton, PushButton,
    SubtitleLabel, Theme, TransparentPushButton,
)

from .branding import SERVICE_LOGOS, service_icon
from .fonts import terminal_font
from ..services.tools import CONFIG, CONFIG_HINT

CLOSE_HINT = "按回车键关闭终端"

# Windows programs can emit CSI (colors, cursor control) and OSC (titles,
# hyperlinks) even when their stdout is redirected into a pipe.
_ESCAPE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\].*?(?:\x07|\x1b\\)|[^\[\]])", re.S)

_CONSOLE_STYLE = """
QWidget#console { background: #111B24; border-radius: 12px; }
QWidget#strip {
    background: #22313D; border-top-left-radius: 12px; border-top-right-radius: 12px;
}
QTabBar { font: 13px "MiSans"; }
QTabBar::tab {
    background: transparent; color: #BFCED7; padding: 0 8px 0 13px;
    border-top: 3px solid transparent;
    border-top-left-radius: 8px; border-top-right-radius: 8px;
}
QTabBar::tab:hover { color: white; background: #2F414F; }
QTabBar::tab:selected { color: white; background: #111B24; border-top-color: #43D7C6; }
QTabBar::tear { border: none; background: #22313D; }
QTabBar::scroller { width: 52px; }
QToolButton { background: transparent; border: none; border-radius: 5px; color: white; }
QToolButton:hover { background: #42525F; }
QToolButton:pressed { background: #526570; }
QToolButton#ScrollLeftButton, QToolButton#ScrollRightButton { background: #22313D; }
QPlainTextEdit {
    color: #DEEBF4; background: transparent; border: none;
    selection-background-color: #176D79; selection-color: white;
}
QScrollBar:vertical { width: 10px; background: transparent; }
QScrollBar::handle:vertical { background: #455965; border-radius: 4px; min-height: 24px; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QLineEdit {
    color: #EEFAFF; background: #1D2C38; padding: 8px 12px;
    border: 1px solid #314754; border-radius: 7px;
    placeholder-text-color: #9EAFBA; selection-background-color: #176D79;
}
QLineEdit:focus { border-color: #43D7C6; }
"""


def _tool(icon: Icon, tip: str, size: int) -> QToolButton:
    button = QToolButton()
    button.setIcon(icon.icon(Theme.DARK))
    button.setIconSize(QSize(size - 14, size - 14))
    button.setFixedSize(size, size)
    button.setToolTip(tip)
    button.setAccessibleName(tip)
    return button


class _Tabs(QTabBar):
    """Use native drag and overflow behavior, with room for a name and ×."""

    def __init__(self):
        super().__init__()
        self.setMovable(True)
        self.setExpanding(False)
        self.setDrawBase(False)
        self.setUsesScrollButtons(True)
        self.setElideMode(Qt.ElideRight)

    def tabSizeHint(self, index):
        return QSize(min(222, max(150, super().tabSizeHint(index).width())), 40)

    def minimumTabSizeHint(self, index):
        return QSize(129, 40)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MiddleButton:
            index = self.tabAt(event.position().toPoint())
            if index >= 0:
                self.tabCloseRequested.emit(index)
            return
        super().mouseReleaseEvent(event)


class _Session(QWidget):
    """Each tab retains its own output, scroll position and unsent input."""

    submitted = Signal(str, str)

    def __init__(self, name: str):
        super().__init__()
        self.name = name
        self.running = False
        self.ended = False
        self.closing = False
        self._incomplete = ""
        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMaximumBlockCount(5000)
        self.log.setAccessibleName(name + " 输出")
        self.entry = QLineEdit()
        self.entry.setAccessibleName(name + " 输入")
        self.entry.setClearButtonEnabled(True)
        self.entry.returnPressed.connect(self.submit)
        self.send = PrimaryPushButton(Icon.SEND, "发送")
        self.send.setFixedHeight(38)
        self.send.clicked.connect(self.submit)

        controls = QHBoxLayout()
        controls.addWidget(self.entry, 1)
        controls.addWidget(self.send)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.addWidget(self.log, 1)
        layout.addLayout(controls)
        self.set_running(False)

    def set_running(self, running: bool):
        self.ended = not running and self.running
        self.running = running
        interactive = running and self.name != CONFIG
        self.entry.setEnabled(interactive)
        self.send.setEnabled(interactive)
        if running:
            hint = CONFIG_HINT if self.name == CONFIG else "输入内容，按 Enter 发送"
        else:
            hint = CLOSE_HINT if self.ended else "当前进程未运行"
        self.entry.setPlaceholderText(hint)
        if not running:
            self._incomplete = ""
            self.entry.clear()

    def submit(self):
        if self.running:
            text = self.entry.text()
            self.entry.clear()
            self.submitted.emit(self.name, text)

    def append_output(self, text: str):
        text = _ESCAPE.sub("", self._incomplete + text)
        # An escape sequence or CRLF may be split across two process reads.
        text, sep, tail = text.partition("\x1b")
        self._incomplete = sep + tail if len(tail) < 2048 else ""
        if text.endswith("\r") and not self._incomplete:
            text, self._incomplete = text[:-1], "\r"
        if not text:
            return
        scrollbar = self.log.verticalScrollBar()
        follow = scrollbar.maximum() - scrollbar.value() <= 1
        # Do not replace a user's selection when a new log line arrives.
        cursor = QTextCursor(self.log.document())
        cursor.movePosition(QTextCursor.End)
        cursor.insertText(text)
        if follow:
            scrollbar.setValue(scrollbar.maximum())


class TerminalPage(QWidget):
    newRequested = Signal()
    stopRequested = Signal(str)
    inputSubmitted = Signal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("terminal")
        self.font_size = 12
        self.sessions: dict[str, _Session] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 42, 20, 20)
        layout.setSpacing(14)
        header = QHBoxLayout()
        header.addWidget(SubtitleLabel("终端"))
        self.status = CaptionLabel()
        header.addSpacing(6)
        header.addWidget(self.status)
        header.addStretch()
        self.copy = TransparentPushButton(Icon.COPY, "复制")
        self.copy.setToolTip("复制选中内容，未选中时复制全部输出")
        self.clear = TransparentPushButton(Icon.BROOM, "清空")
        self.stop = PushButton(Icon.POWER_BUTTON, "停止当前")
        for button in (self.copy, self.clear, self.stop):
            header.addWidget(button)
        layout.addLayout(header)

        console = QWidget()
        console.setObjectName("console")
        console.setStyleSheet(_CONSOLE_STYLE)
        body = QVBoxLayout(console)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        strip = QWidget()
        strip.setObjectName("strip")
        row = QHBoxLayout(strip)
        row.setContentsMargins(8, 7, 8, 0)
        row.setSpacing(4)
        self.tabs = _Tabs()
        self.tabs.setFixedHeight(40)
        self.add = _tool(Icon.ADD, "新建命令行 (Ctrl+T)", 30)
        row.addWidget(self.tabs)
        row.addWidget(self.add)
        row.addStretch()
        body.addWidget(strip)
        self.stack = QStackedWidget()
        self.empty = self._empty_state()
        self.stack.addWidget(self.empty)
        body.addWidget(self.stack, 1)
        layout.addWidget(console, 1)

        self.tabs.currentChanged.connect(self._select)
        self.tabs.tabCloseRequested.connect(self._close)
        self.add.clicked.connect(self.newRequested)
        self.copy.clicked.connect(self._copy)
        self.clear.clicked.connect(lambda: self.stack.currentWidget().log.clear())
        self.stop.clicked.connect(lambda: self.stopRequested.emit(self.stack.currentWidget().name))
        for keys, action in (
            ("Ctrl+T", self.newRequested.emit),
            ("Ctrl+W", lambda: self._close(self.tabs.currentIndex())),
            ("Ctrl+Tab", lambda: self._cycle(1)),
            ("Ctrl+Shift+Tab", lambda: self._cycle(-1)),
        ):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.activated.connect(action)
        self.close_keys = []
        for key in (Qt.Key_Return, Qt.Key_Enter):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda: self._close(self.tabs.currentIndex()))
            self.close_keys.append(shortcut)
        self._select(-1)

    def _empty_state(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(18)
        layout.addStretch()
        icon = QLabel()
        icon.setPixmap(Icon.COMMAND_PROMPT.icon(Theme.DARK, color="#43D7C6").pixmap(48, 48))
        label = QLabel("启动服务后，每个进程会在独立标签页中显示。")
        label.setStyleSheet("color: #BBCDD7; font-size: 15px")
        launch = PrimaryPushButton(Icon.ADD, "新建命令行")
        launch.clicked.connect(self.newRequested)
        for widget in (icon, label, launch):
            layout.addWidget(widget, 0, Qt.AlignHCenter)
        layout.addStretch()
        return page

    def _cycle(self, delta):
        if self.tabs.count():
            self.tabs.setCurrentIndex((self.tabs.currentIndex() + delta) % self.tabs.count())

    def _select(self, index):
        # A tab's visual position changes on drag. Its name is its stable key.
        session = self.sessions.get(self.tabs.tabText(index))
        self.tabs.setVisible(bool(session))
        self.stack.setCurrentWidget(session or self.empty)
        for key in self.close_keys:
            key.setEnabled(bool(session and session.ended))
        if session and session.ended and self.isVisible():
            session.log.setFocus()
        self.copy.setEnabled(bool(session))
        self.clear.setEnabled(bool(session))
        self.stop.setEnabled(bool(session and session.running and not session.closing))
        self.status.setText(self.tabs.tabToolTip(index) if session else "")

    def _copy(self):
        log = self.stack.currentWidget().log
        if log.textCursor().hasSelection():
            log.copy()
        else:
            QApplication.clipboard().setText(log.toPlainText())

    def _index(self, name):
        return next(i for i in range(self.tabs.count()) if self.tabs.tabText(i) == name)

    def set_font_size(self, size):
        self.font_size = size
        for session in self.sessions.values():
            self._apply_font(session)

    def _apply_font(self, session):
        font = terminal_font(self.font_size)
        session.log.setFont(font)
        session.entry.setFont(font)

    def _ensure(self, name: str):
        if name not in self.sessions:
            session = _Session(name)
            self._apply_font(session)
            self.sessions[name] = session
            session.submitted.connect(self.inputSubmitted)
            self.stack.addWidget(session)
            index = self.tabs.addTab(name)
            close = _tool(Icon.CLOSE, f"关闭 {name}", 24)
            close.clicked.connect(lambda: self._close(self._index(name)))
            self.tabs.setTabButton(index, QTabBar.RightSide, close)
            self._refresh(session)
        return self.sessions[name]

    def open_tab(self, name: str):
        self._ensure(name)
        self.tabs.setCurrentIndex(self._index(name))

    def append_output(self, name: str, text: str):
        self._ensure(name).append_output(text)

    def finish(self, name: str, code: int):
        session = self.sessions.get(name)
        if not session:
            return
        if code == 0:
            self._remove(session)
            return
        if not session.closing:
            session.append_output(f"\n{CLOSE_HINT}\n")
        self.set_running(name, False)

    def set_running(self, name: str, running: bool):
        if not running and name not in self.sessions:
            return
        session = self._ensure(name)
        session.set_running(running)
        if session.closing and not running:
            self._remove(session)
        else:
            self._refresh(session)

    def _refresh(self, session):
        index = self._index(session.name)
        color = "#43D7C6" if session.running else "#9AAFBF"
        icon = (service_icon(session.name) if session.name in SERVICE_LOGOS
                else Icon.COMMAND_PROMPT.icon(Theme.DARK, color=color))
        self.tabs.setTabIcon(index, icon)
        state = "运行中" if session.running else "未运行"
        if session.closing:
            state = "正在停止"
        self.tabs.setTabToolTip(index, f"{session.name}  ·  {state}")
        self._select(self.tabs.currentIndex())

    def _close(self, index):
        session = self.sessions.get(self.tabs.tabText(index))
        if not session or session.closing:
            return
        if session.running:
            dialog = MessageBox("停止进程并关闭标签页？", f"「{session.name}」仍在运行。", self.window())
            dialog.yesButton.setText("停止并关闭")
            dialog.cancelButton.setText("取消")
            if not dialog.exec():
                return
        # The process can exit while the confirmation dialog is open.
        if session.running:
            session.closing = True
            self._refresh(session)
            self.stopRequested.emit(session.name)
        else:
            self._remove(session)

    def _remove(self, session):
        self.tabs.removeTab(self._index(session.name))
        self.stack.removeWidget(session)
        del self.sessions[session.name]
        session.deleteLater()
