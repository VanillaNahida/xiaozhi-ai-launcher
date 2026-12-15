"""Separate Windows updater. Keep the desktop closed while staging an update."""

import os
import subprocess
import sys
import threading
import logging
import shutil
import re

from PySide6.QtCore import QLockFile, QTimer, Signal, Qt
from PySide6.QtGui import QIcon, QPixmap, QFontDatabase
from PySide6.QtWidgets import QApplication, QDialog, QVBoxLayout, QLabel, QProgressBar, QPushButton

from app.ui.branding import LOGO
from app.ui.fonts import DIRECTORY, UI
from . import install, replacer, sources
# Import eagerly: Python closes the source/bytecode handles after import.
# Keep using this code object even once the installed updates/ directory moves.
from .replacer import replace as replace_loaded


class Progress(QDialog):
    received = Signal(int, int, float)
    status = Signal(str)
    replaced = Signal(int, int, str)
    finished_download = Signal(object)

    def __init__(self, update, pid):
        super().__init__()
        self.update_info = update
        self.pid = pid
        self.busy = True
        self.setWindowTitle("小智 AI · 软件更新")
        self.setFixedWidth(450)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 24, 26, 24)
        layout.setSpacing(14)
        title = QLabel(f"{update.source}    ·    更新至 {update.tag}")
        title.setStyleSheet("font-size:18px;font-weight:600")
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.bar.setStyleSheet("QProgressBar::chunk{background:#00858b;border-radius:4px}")
        self.label = QLabel("正在等待主程序和服务退出…")
        self.install_bar = QProgressBar()
        self.install_bar.setRange(0, len(replacer.TARGETS))
        self.install_bar.setValue(0)
        self.install_bar.setStyleSheet(self.bar.styleSheet())
        self.install_label = QLabel("等待下载完成")
        self.label.setTextFormat(Qt.PlainText)
        self.label.setWordWrap(True)
        self.restart = QPushButton("返回当前版本")
        self.restart.hide()
        self.restart.clicked.connect(self.restore)
        for widget in (title, QLabel("下载更新包"), self.bar, self.label,
                       QLabel("替换程序文件"), self.install_bar, self.install_label, self.restart):
            layout.addWidget(widget)
        self.received.connect(self.show_progress)
        self.status.connect(self.label.setText)
        self.replaced.connect(self.show_replacement)
        self.finished_download.connect(self.complete)

    def download(self):
        stage = None
        result = None
        try:
            replacer.wait_for_exit(self.pid)
            self.status.emit("正在连接下载源…")
            stage = install.prepare(self.update_info, self.received.emit,
                                    lambda: self.status.emit("正在校验并解压源码…"),
                                    standalone=False)
            self.replaced.emit(0, len(replacer.TARGETS), "")
            replace_loaded(stage, self.replaced.emit, self.unlock)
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

    def show_replacement(self, done, total, name):
        self.bar.setRange(0, 100)
        self.bar.setValue(100)
        self.label.setText("下载与校验完成")
        self.install_bar.setRange(0, total)
        self.install_bar.setValue(done)
        message = f"已替换 {done}/{total}    {name}" if done else "准备替换文件…"
        if done == total:
            message += "    正在启动新版…"
        self.install_label.setText(message)

    def show_progress(self, done, total, speed):
        amount = f"{done / 1048576:.2f} MiB"
        if total:
            self.bar.setRange(0, total)
            self.bar.setValue(done)
            amount += f" / {total / 1048576:.2f} MiB"
        rate = f"{speed / 1048576:.2f} MiB/s" if speed >= 1048576 else f"{speed / 1024:.1f} KiB/s"
        self.label.setText(f"{amount}     ·     {rate}")

    def complete(self, result):
        if result is None:
            self.install_label.setText("更新完成，新版已启动。")
            QTimer.singleShot(900, self.accept)
            return
        self.busy = False
        self.bar.hide()
        self.install_label.setText("请查看 desktop-update.log")
        self.label.setText(f"更新失败：{result}")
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
    window = Progress(sources.Update(sys.argv[1], sys.argv[2]), int(sys.argv[3]))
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
