from qfluentwidgets import BodyLabel, MessageBoxBase, PlainTextEdit, SubtitleLabel
from updates import VERSION


class UpdateDialog(MessageBoxBase):
    def __init__(self, parent, update, notes):
        super().__init__(parent)
        self.widget.setFixedWidth(510)
        self.viewLayout.addWidget(SubtitleLabel(f"发现新版本 {update.tag}"))
        self.viewLayout.addWidget(BodyLabel(f"当前版本 v{VERSION}    ·    {update.source}    ·    更新说明"))
        content = PlainTextEdit()
        content.setReadOnly(True)
        content.setPlainText(notes)
        content.setFixedHeight(185)
        self.viewLayout.addWidget(content)
        self.viewLayout.addWidget(BodyLabel("更新将停止服务和终端，退出主程序，安装完成后自动重启。"))
        self.yesButton.setText("立即更新")
        self.cancelButton.setText("稍后再说")
