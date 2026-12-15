"""Modal server update using the desktop updater's progress and file list."""

import threading
from pathlib import Path

from PySide6.QtCore import QTimer, Signal

from updates.progress import Progress
from updates.sources import Update
from ..services import maintenance


class ServerUpdate(Progress):
    phase_changed = Signal(str, int, str)

    def __init__(self, root: Path, parent=None):
        super().__init__(Update("GitHub", "main"), None, parent=parent, title="更新服务端代码")
        self.root = root
        self.cancelled = threading.Event()
        self.quit_requested = False
        self.setWindowTitle("小智 AI · 服务端更新")
        self.label.setText("正在连接 xinnan-tech/xiaozhi-esp32-server · main")
        self.phase.setText("准备下载")
        self.populate({})
        self.restart.setText("取消下载")
        self.restart.show()
        self.phase_changed.connect(self.set_phase)
        self.worker = threading.Thread(target=self.download)

    def set_phase(self, phase, percent, message):
        self.advance(phase, percent)
        self.label.setText(message)
        self.restart.hide()

    def verify(self):
        self.set_phase("校验与解压", 70, "正在比对服务端文件，保留本地配置和模型…")

    def show_replacement(self, done, total, name):
        self.mark_files(name)
        self.advance("正在替换服务端文件", 75 + 19 * done // total)
        self.label.setText(name or "正在备份原文件…")

    def download(self):
        error = None
        try:
            maintenance.update_server(self.root, self)
        except Exception as exc:
            error = exc
        self.finished_download.emit(error)

    def complete(self, result):
        self.busy = False
        if self.quit_requested or isinstance(result, maintenance.Cancelled):
            self.reject()
        elif result is None:
            self.advance("更新完成", 100)
            self.label.setText(f"已更新 {self.completed} 个文件，服务端依赖已就绪。")
            QTimer.singleShot(1600, self.accept)
        else:
            self.phase.setText("更新失败")
            self.label.setText(str(result))
            if self.bar.maximum() == 0:
                self.bar.setRange(0, 100)
                self.bar.setValue(0)
            self.restart.setText("关闭")
            self.restart.setEnabled(True)
            self.restart.show()

    def restore(self):
        self.reject()

    def reject(self):
        if not self.busy:
            self.done(0)
        elif not self.restart.isHidden():
            self.cancelled.set()
            self.restart.setEnabled(False)
            self.restart.setText("正在取消并清理…")
