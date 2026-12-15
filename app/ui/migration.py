"""First-run setup and repeatable manual migration."""

from pathlib import Path
from threading import Thread

from PySide6.QtCore import Signal, Qt
from PySide6.QtWidgets import QFileDialog
from qfluentwidgets import BodyLabel, FluentIcon, MessageBoxBase, PushButton, SubtitleLabel

from ..services.commands import ROOT
from ..services.migration import WELCOME, inspect, migrate


class MigrationDialog(MessageBoxBase):
    completed = Signal(object)

    def __init__(self, parent, first=False):
        super().__init__(parent)
        self.first = first
        self.plan = None
        self.busy = self.done_import = False
        self.widget.setFixedWidth(530)
        self.title = SubtitleLabel("欢迎使用小智 AI" if first else "迁移旧版配置")
        self.viewLayout.addWidget(self.title)
        intro = BodyLabel("请关闭全部服务，选择旧包根目录，或在 archive、backup 中选择完整的 legacy-* 归档。原目录将保留。")
        intro.setWordWrap(True)
        self.viewLayout.addWidget(intro)
        self.choose = PushButton(FluentIcon.FOLDER, "选择旧包或归档目录")
        self.choose.clicked.connect(self.pick)
        self.viewLayout.addWidget(self.choose)
        self.detail = BodyLabel()
        self.detail.setTextFormat(Qt.PlainText)
        self.detail.setWordWrap(True)
        self.viewLayout.addWidget(self.detail)
        self.yesButton.setText("开始迁移")
        self.yesButton.setEnabled(False)
        self.cancelButton.setText("全新使用" if first else "取消")
        self.completed.connect(self.finish)

    def pick(self):
        folder = QFileDialog.getExistingDirectory(self, "选择旧版全模块一键包根目录", str(ROOT.parent))
        if not folder:
            return
        self.plan = None
        try:
            self.plan = inspect(Path(folder), ROOT)
            self.detail.setText(f"{folder}\n\n{self.plan.summary}")
        except (OSError, ValueError) as exc:
            self.detail.setText(str(exc))
        self.yesButton.setEnabled(bool(self.plan))

    def validate(self):
        if self.done_import:
            return True
        if self.busy or not self.plan:
            return False
        self.busy = True
        self.choose.setEnabled(False)
        self.cancelButton.setEnabled(False)
        self.yesButton.setEnabled(False)
        self.detail.setText("正在复制并备份配置，数据库较大时需要一些时间。请勿启动旧版。")

        def worker():
            try:
                result = migrate(self.plan)
            except Exception as exc:
                result = exc
            self.completed.emit(result)
        Thread(target=worker).start()
        return False

    def finish(self, result):
        self.busy = False
        if isinstance(result, Exception):
            self.detail.setText(f"迁移失败，请检查后重试。\n{result}")
            self.choose.setEnabled(True)
            self.cancelButton.setEnabled(True)
        else:
            self.done_import = True
            self.title.setText("迁移完成")
            self.detail.setText(f"现在可以一键启动。原有配置已备份至\n{result}")
            self.choose.hide()
            self.cancelButton.hide()
            self.yesButton.setText("完成")
        self.yesButton.setEnabled(True)

    def reject(self):
        if not self.busy:
            if self.first:
                (ROOT / WELCOME).touch()
            super().reject()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
        else:
            super().closeEvent(event)
