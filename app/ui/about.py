"""Launcher details and the author's public profile."""

import html
import re
import time
import threading
from urllib.request import urlopen

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout
from qfluentwidgets import (AvatarWidget, BodyLabel, FluentIcon as Icon, HyperlinkButton,
                            PushButton, SubtitleLabel, TitleLabel)

import updates
from ..services.commands import ROOT
from .branding import app_icon
from .fonts import MONO, UI
from .widgets import Page, muted

SITE = "https://www.xcnahida.cn"
AVATAR = "https://q1.qlogo.cn/g?b=qq&nk=3051979160&s=640"
REPO = f"https://github.com/{updates.REPO}"


class AboutPage(Page):
    received = Signal(str, bytes)

    def __init__(self):
        super().__init__("about", "关于本程序")
        logo = QLabel()
        logo.setPixmap(app_icon().pixmap(96, 96))
        info = self.profile(logo)
        info.addWidget(TitleLabel("小智 AI 桌面启动器"))
        fonts = muted(f"版本 v{updates.VERSION}    ·    界面字体 {UI}    ·    终端字体 {MONO}，中文回退至 {UI}")
        fonts.setWordWrap(True)
        info.addWidget(fonts)
        description = BodyLabel("一键启动和停止小智 AI 服务端，查看运行日志，管理本地配置与更新。")
        description.setWordWrap(True)
        info.addWidget(description)
        actions = QHBoxLayout()
        actions.addWidget(HyperlinkButton(REPO, "开源地址 · GitHub", self))
        self.check = PushButton(Icon.SYNC, "检查更新")
        actions.addWidget(self.check)
        actions.addStretch()
        info.addLayout(actions)

        self.content.addSpacing(28)
        self.content.addWidget(SubtitleLabel("作者信息"))
        self.avatar = AvatarWidget(self)
        self.avatar.setRadius(48)
        self.avatar.setText("V")
        author = self.profile(self.avatar)
        author.addWidget(SubtitleLabel("香草味的纳西妲喵（VanillaNahida）"))
        self.motto = BodyLabel("与你的日常，就是奇迹！")
        self.motto.setTextFormat(Qt.PlainText)
        self.motto.setWordWrap(True)
        author.addWidget(self.motto)
        links = QHBoxLayout()
        for title, url in (("哔哩哔哩主页", "https://space.bilibili.com/1347891621"),
                           ("个人网站", SITE), ("交流社群", SITE + "/contact"),
                           ("反馈 Bug", REPO + "/issues")):
            links.addWidget(HyperlinkButton(url, title, self))
        links.addStretch()
        author.addLayout(links)
        self.content.addStretch()
        self.loaded = False
        self.received.connect(self.apply_profile)

    def profile(self, image):
        row = QHBoxLayout()
        row.setContentsMargins(0, 12, 0, 0)
        row.setSpacing(18)
        row.addWidget(image, 0, Qt.AlignVCenter)
        details = QVBoxLayout()
        details.setSpacing(7)
        row.addLayout(details, 1)
        self.content.addLayout(row)
        return details

    def showEvent(self, event):
        super().showEvent(event)
        if self.loaded:
            return
        self.loaded = True
        for url in (AVATAR, SITE):
            path = self.cache_path(url)
            try:
                if self.apply_profile(url, path.read_bytes(), cached=True) and time.time() - path.stat().st_mtime < 86400:
                    continue
            except OSError:
                pass
            threading.Thread(target=self.download, args=(url,), daemon=True).start()

    @staticmethod
    def cache_path(url):
        return ROOT / "data" / ("author_avatar.png" if url == AVATAR else "author_motto.txt")

    def download(self, url):
        try:
            with urlopen(url, timeout=10) as response:
                self.received.emit(url, response.read(2_000_000))
        except (OSError, RuntimeError):
            pass

    def apply_profile(self, url, data, cached=False):
        path = self.cache_path(url)
        if url == AVATAR:
            image = QPixmap()
            if not image.loadFromData(data):
                return False
            self.avatar.setImage(image)
        else:
            text = data.decode("utf8", "replace").strip()
            if not cached:
                match = re.search(r'<p\s+class="[^"]*\bmotto\b[^"]*">(.*?)</p>', text, re.S)
                if not match:
                    return False
                text = html.unescape(re.sub(r"<[^>]+>", "", match[1])).strip()
            if not text:
                return False
            self.motto.setText(text)
        if not cached:
            try:
                path.parent.mkdir(exist_ok=True)
                if url == AVATAR:
                    image.save(str(path), "PNG")
                else:
                    path.write_text(text, encoding="utf8")
            except OSError:
                pass
        return True
