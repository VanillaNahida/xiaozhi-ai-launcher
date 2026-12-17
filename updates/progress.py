"""Separate Windows updater. Keep the desktop closed while staging an update."""

import os
import subprocess
import sys
import threading
import logging
import shutil
import re

from PySide6.QtCore import QLockFile, QTimer, Signal, Qt
from PySide6.QtGui import QColor, QIcon, QPixmap, QFontDatabase
from PySide6.QtWidgets import QApplication, QDialog, QVBoxLayout, QLabel, QProgressBar, QPushButton

from PySide6.QtWidgets import QHBoxLayout, QTreeWidget, QTreeWidgetItem, QHeaderView

from app.ui.branding import LOGO
from app.ui.fonts import DIRECTORY, UI
from . import install, replacer, sources
# Import eagerly: Python closes the source/bytecode handles after import.
# Keep using this code object even once the installed updates/ directory moves.
from .replacer import replace as replace_loaded


class Progress(QDialog):
    received = Signal(int, int, float)
    status = Signal(str)
    verifying = Signal()
    manifest = Signal(object)
    replaced = Signal(int, int, str)
    finished_download = Signal(object)

    def __init__(self, update, pid, *, parent=None, title=None, full=False):
        super().__init__(parent)
        self.update_info = update
        self.pid = pid
        self.full = full
        self.busy = True
        self.setWindowTitle("小智 AI · 软件更新")
        self.setFixedWidth(520)
        self.setStyleSheet("""
            QDialog {background:#f5f8fb}
            QLabel {color:#172c40;font-size:13px}
            QLabel[role="title"] {font-size:21px;font-weight:600}
            QLabel[role="heading"] {font-size:15px;font-weight:600}
            QLabel[role="muted"] {color:#586d81}
            QLabel[role="percent"] {color:#007e80;font-size:23px;font-weight:600}
            QLabel[role="badge"] {background:#d9f3f1;color:#006d71;padding:5px 12px;border-radius:12px}
            QProgressBar {background:#dce8ec;border:0;border-radius:4px}
            QProgressBar::chunk {background:#00878a;border-radius:4px}
            QTreeWidget {background:white; border:1px solid #dfe7ee;border-radius:12px;
                         padding:6px;color:#32495f;font-size:13px;outline:none}
            QTreeWidget::item {height:32px;padding:0 6px}
            QTreeWidget::item:hover {background:#eef7f8}
            QPushButton {background:#007e80;color:white;border:0;border-radius:7px;padding:10px}
            QPushButton:hover {background:#006d71}
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 24)
        layout.setSpacing(10)

        def label(text, role):
            widget = QLabel(text)
            widget.setTextFormat(Qt.PlainText)
            widget.setProperty("role", role)
            return widget

        def row(left, right):
            line = QHBoxLayout()
            line.addWidget(left)
            line.addStretch()
            line.addWidget(right)
            layout.addLayout(line)
            return line

        header = row(label(title or f"更新至 {update.tag}", "title"), label(f"更新源：{update.source}", "badge"))
        logo = QLabel()
        logo.setPixmap(self.windowIcon().pixmap(48, 48))
        header.insertWidget(0, logo)
        header.setSpacing(12)
        layout.addSpacing(6)
        self.phase = label("准备更新", "heading")
        self.percent = label("0%", "percent")
        row(self.phase, self.percent)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(8)
        self.bar.setTextVisible(False)
        self.bar.setValue(0)
        layout.addWidget(self.bar)
        self.label = label("正在等待主程序和服务退出…", "muted")
        self.label.setWordWrap(True)
        layout.addWidget(self.label)
        layout.addSpacing(12)
        self.count = label("", "muted")
        row(label("文件替换", "heading"), self.count)
        self.files = QTreeWidget()
        self.files.setColumnCount(2)
        self.files.setHeaderHidden(True)
        self.files.setRootIsDecorated(False)
        self.files.setSelectionMode(QTreeWidget.NoSelection)
        self.files.setTextElideMode(Qt.ElideMiddle)
        self.files.header().setStretchLastSection(False)
        self.files.header().setSectionResizeMode(0, QHeaderView.Stretch)
        self.files.header().setSectionResizeMode(1, QHeaderView.Fixed)
        self.files.setColumnWidth(1, 82)
        self.files.setFixedHeight(206)
        layout.addWidget(self.files)
        self.populate({name: [name] for name in replacer.TARGETS})
        self.restart = QPushButton("返回当前版本")
        self.restart.hide()
        self.restart.clicked.connect(self.restore)
        layout.addWidget(self.restart)
        self.received.connect(self.show_progress)
        self.status.connect(self.label.setText)
        self.verifying.connect(self.verify)
        self.manifest.connect(self.populate)
        self.replaced.connect(self.show_replacement)
        self.finished_download.connect(self.complete)

    def populate(self, groups):
        self.files.clear()
        self.groups = {}
        self.completed = 0
        for name, paths in groups.items():
            items = self.groups[name] = []
            for path in paths:
                item = QTreeWidgetItem(self.files, [path, "待替换"])
                item.setToolTip(0, path)
                item.setTextAlignment(1, Qt.AlignCenter)
                item.setForeground(1, QColor("#738497"))
                items.append(item)
        self.show_count()

    def show_count(self):
        self.count.setText(f"{self.completed} / {self.files.topLevelItemCount()}")

    def advance(self, phase, value):
        self.phase.setText(phase)
        self.bar.setRange(0, 100)
        self.bar.setValue(value)
        self.percent.setText(f"{value}%")

    def verify(self):
        self.advance("校验与解压", 70)
        self.label.setText("正在检查更新包并准备文件列表…")


    def download(self):
        stage = None
        result = None
        try:
            replacer.wait_for_exit(self.pid)
            self.status.emit("正在连接下载源…")
            stage = install.prepare(self.update_info, self.received.emit,
                                    self.verifying.emit, standalone=False, full=self.full)
            candidate = stage / "candidate"
            names = replacer.targets(candidate, full=self.full)
            groups = {}
            for name in names:
                target = candidate / name
                groups[name] = sorted(
                    path.relative_to(candidate).as_posix()
                    for path in target.rglob("*") if path.is_file()
                ) if target.is_dir() else [name]
            self.manifest.emit(groups)
            self.replaced.emit(0, len(names), "")
            replace_loaded(stage, self.replaced.emit, self.unlock, full=self.full)
            logging.info("新版已启动，更新完成")
        except Exception as exc:
            logging.exception("更新失败")
            result = exc
        finally:
            if stage and (result is None or not (stage / "previous").exists()):
                shutil.rmtree(stage, ignore_errors=True)
        self.finished_download.emit(result)

    def unlock(self):
        if self.lock.isLocked():
            self.lock.unlock()

    def mark_files(self, name):
        items = self.groups.get(name, [])
        for item in items:
            item.setText(1, "已替换")
            item.setForeground(1, QColor("#007e80"))
        if items:
            self.files.scrollToItem(items[-1])
        self.completed += len(items)
        self.show_count()

    def show_replacement(self, done, total, name):
        self.mark_files(name)
        self.advance("正在替换文件", 75 + 23 * done // total)
        self.label.setText(f"已替换 {name}" if done else "正在安装新版文件…")
        if done == total:
            self.phase.setText("正在启动新版")
            self.label.setText("文件已替换，正在等待主窗口启动…")

    def show_progress(self, done, total, speed):
        amount = f"{done / 1048576:.2f} MiB"
        if total > 0:
            self.advance("正在下载更新包", min(70, done * 70 // total))
            amount += f" / {total / 1048576:.2f} MiB"
        else:
            self.phase.setText("正在下载更新包")
            self.bar.setRange(0, 0)
            self.percent.clear()
        rate = f"{speed / 1048576:.2f} MiB/s" if speed >= 1048576 else f"{speed / 1024:.1f} KiB/s"
        self.label.setText(f"{amount}     ·     {rate}")

    def complete(self, result):
        if result is None:
            self.advance("更新完成", 100)
            self.label.setText("新版已启动，此窗口即将关闭。")
            QTimer.singleShot(1800, self.accept)
            return
        self.busy = False
        self.bar.hide()
        self.percent.clear()
        self.phase.setText("更新失败")
        self.count.setText("更新未完成")
        for items in self.groups.values():
            for item in items:
                item.setText(1, "未更新")
                item.setForeground(1, QColor("#a74a32"))
        self.label.setText(f"{result}\n详情请查看 desktop-update.log")
        self.restart.show()


    def reject(self):
        if not self.busy:
            self.restore()

    def restore(self):
        root = sources.ROOT
        self.unlock()
        subprocess.Popen([str(root / replacer.PYTHONW), str(root / "main.py")],
                         cwd=root, env=dict(os.environ, XIAOZHI_SKIP_CHECK="1"))
        self.accept()


def main():
    logging.basicConfig(filename=sources.ROOT / "desktop-update.log", encoding="utf-8",
                        format="%(asctime)s %(message)s", level=logging.INFO)
    app = QApplication(sys.argv)
    # No lazy QIcon file engine or Windows font mapping in the directories being moved.
    pixmap = QPixmap()
    pixmap.loadFromData(LOGO.read_bytes())
    app.setWindowIcon(QIcon(pixmap))
    for weight in ("Regular", "Semibold"):
        QFontDatabase.addApplicationFontFromData((DIRECTORY / f"MiSans-{weight}.ttf").read_bytes())
    font = app.font()
    font.setFamily(UI)
    app.setFont(font)
    lock = QLockFile(str(sources.ROOT / ".desktop-update.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock(0):
        logging.error("已存在运行中的更新器")
        return
    full = "--full" in sys.argv[5:]
    if full:
        update = sources.Branch(sys.argv[1], sys.argv[2])
        title = "更新一键包"
    else:
        update = sources.Update(sys.argv[1], sys.argv[2])
        title = None
    window = Progress(update, int(sys.argv[3]), title=title, full=full)
    window.lock = lock
    window.show()
    window.raise_()
    window.activateWindow()

    def begin():
        logging.info("更新器已显示，目标版本 %s", window.update_info.tag)
        if len(sys.argv) > 4 and re.fullmatch(r"\.updater-[0-9a-f]{32}", sys.argv[4]):
            (sources.ROOT / "data" / sys.argv[4]).touch()
        threading.Thread(target=window.download).start()

    QTimer.singleShot(100, begin)
    app.exec()


if __name__ == "__main__":
    main()
