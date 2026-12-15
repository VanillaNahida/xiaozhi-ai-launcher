"""Separate Windows updater. Keep the desktop closed while staging an update."""

import os
import subprocess
import sys
import threading

from PySide6.QtCore import QLockFile, QTimer, Signal, Qt
from PySide6.QtWidgets import QApplication, QDialog, QVBoxLayout, QLabel, QProgressBar, QPushButton

from app.ui.branding import app_icon
from app.ui.fonts import load_fonts
from . import install, replacer, sources


class Progress(QDialog):
    received = Signal(int, int, float)
    status = Signal(str)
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
        self.label = QLabel("正在连接下载源…")
        self.label.setTextFormat(Qt.PlainText)
        self.label.setWordWrap(True)
        self.restart = QPushButton("返回当前版本")
        self.restart.hide()
        self.restart.clicked.connect(self.restore)
        for widget in (title, self.bar, self.label, self.restart):
            layout.addWidget(widget)
        self.received.connect(self.show_progress)
        self.status.connect(self.label.setText)
        self.finished_download.connect(self.complete)

    def download(self):
        try:
            replacer.wait_for_exit(self.pid)
            result = install.prepare(self.update_info, self.received.emit,
                                     lambda: self.status.emit("正在校验并解压源码…"))
        except Exception as exc:
            result = exc
        self.finished_download.emit(result)

    def show_progress(self, done, total, speed):
        amount = f"{done / 1048576:.2f} MiB"
        if total:
            self.bar.setRange(0, total)
            self.bar.setValue(done)
            amount += f" / {total / 1048576:.2f} MiB"
        rate = f"{speed / 1048576:.2f} MiB/s" if speed >= 1048576 else f"{speed / 1024:.1f} KiB/s"
        self.label.setText(f"{amount}     ·     {rate}")

    def complete(self, result):
        if not isinstance(result, Exception):
            self.bar.setRange(0, 100)
            self.bar.setValue(100)
            self.label.setText("下载完成，正在交给独立安装程序…")
            try:
                install.launch(result)
            except Exception as exc:
                install.discard(result)
                result = exc
            else:
                self.accept()
                return
        self.busy = False
        self.bar.hide()
        self.label.setText(f"更新失败，当前版本未被替换。\n{result}")
        self.restart.show()

    def reject(self):
        if not self.busy:
            self.restore()

    def restore(self):
        root = sources.ROOT
        self.lock.unlock()
        subprocess.Popen([str(root / replacer.PYTHONW), str(root / "main.py")],
                         cwd=root, env=dict(os.environ, XIAOZHI_SKIP_CHECK="1"))
        self.accept()


def main():
    app = QApplication(sys.argv)
    app.setWindowIcon(app_icon())
    load_fonts(app)
    lock = QLockFile(str(sources.ROOT / ".desktop-update.lock"))
    lock.setStaleLockTime(0)
    if not lock.tryLock():
        return
    window = Progress(sources.Update(sys.argv[1], sys.argv[2]), int(sys.argv[3]))
    window.lock = lock
    window.show()
    QTimer.singleShot(0, lambda: threading.Thread(target=window.download).start())
    app.exec()


if __name__ == "__main__":
    main()
