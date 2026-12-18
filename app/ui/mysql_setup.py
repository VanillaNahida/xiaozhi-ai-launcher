"""Local MySQL setup with explicit consent for replacing existing data."""

from threading import Thread

from PySide6.QtCore import Qt, Signal
from qfluentwidgets import BodyLabel, CheckBox, IndeterminateProgressBar, MessageBoxBase, SubtitleLabel

from ..services.mysql_setup import DB, existing, setup


class MySQLDialog(MessageBoxBase):
    progress = Signal(str)
    completed = Signal(object)

    def __init__(self, parent, root):
        super().__init__(parent)
        self.root = root
        self.reset = existing(root)
        self.busy = self.succeeded = False
        self.widget.setFixedWidth(530)
        self.title = SubtitleLabel("重新初始化 MySQL" if self.reset else "初始化 MySQL")
        self.viewLayout.addWidget(self.title)
        self.detail = BodyLabel()
        self.detail.setTextFormat(Qt.PlainText)
        self.detail.setWordWrap(True)
        self.detail.setText(
            f"本地数据目录\n{root / DB}\n\n"
            + ("检测到已有数据、凭据或初始化标记。验证新库后，会把整个旧实例和相关配置移到 backup/mysql-*。"
               "新实例不含原有账号、历史记录和其他业务库。\n\n" if self.reset else "")
            + "将生成新的 root 密码，写入 MySQL密码.txt 并同步管理 API。请先停止本机 MySQL。")
        self.viewLayout.addWidget(self.detail)
        self.confirm = CheckBox("我已了解影响，确认用空白实例替换整个 data/mysql")
        self.confirm.setVisible(self.reset)
        self.viewLayout.addWidget(self.confirm)
        self.bar = IndeterminateProgressBar()
        self.bar.hide()
        self.viewLayout.addWidget(self.bar)
        self.yesButton.setText("备份并重新初始化" if self.reset else "开始初始化")
        self.yesButton.setEnabled(not self.reset)
        self.confirm.toggled.connect(self.yesButton.setEnabled)
        self.cancelButton.setText("取消")
        self.progress.connect(self.detail.setText)
        self.completed.connect(self.finish)

    def validate(self):
        if self.succeeded:
            return True
        if self.busy or (self.reset and not self.confirm.isChecked()):
            return False
        self.busy = True
        self.title.setText("正在初始化 MySQL")
        self.detail.setText("正在检查数据库目录、连接配置和服务状态…")
        self.confirm.hide()
        self.yesButton.setEnabled(False)
        self.cancelButton.setEnabled(False)
        self.bar.show()
        self.bar.start()

        def worker():
            try:
                result = setup(self.root, reset=self.reset, progress=self.progress.emit)
            except Exception as exc:
                result = exc
            self.completed.emit(result)

        Thread(target=worker).start()
        return False

    def finish(self, result):
        self.busy = False
        self.bar.stop()
        self.bar.hide()
        if isinstance(result, Exception):
            self.title.setText("初始化未完成")
            self.detail.setText(f"{result}\n\n请检查后重新打开向导。")
            self.yesButton.hide()
            self.cancelButton.setEnabled(True)
            self.cancelButton.setText("关闭")
            return
        self.succeeded = True
        self.title.setText("MySQL 初始化完成")
        self.detail.setText("新库连接验证通过，管理 API 配置已同步。请妥善保管 MySQL密码.txt。\n"
                            f"原文件备份至\n{result}\n\n请一键启动，并在智控台获取新的 server.secret。")
        self.cancelButton.hide()
        self.yesButton.setText("完成")
        self.yesButton.setEnabled(True)

    def reject(self):
        if not self.busy:
            super().reject()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
        else:
            super().closeEvent(event)
