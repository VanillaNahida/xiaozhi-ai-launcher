"""Read remote Git tags and download the corresponding source archive."""

import re
import time
import json
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
VERSION = (ROOT / "VERSION").read_text(encoding="utf-8-sig").strip()
REPO = "VanillaNahida/xiaozhi-ai-launcher"
HOSTS = {"CNB": "https://cnb.cool", "GitHub": "https://github.com"}
SOURCES = tuple(HOSTS)
MAX_REFS = 16 * 1024**2
MAX_DOWNLOAD = 512 * 1024**2
STABLE = re.compile(r"[vV]?([0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9})")


@dataclass(frozen=True)
class Update:
    source: str
    tag: str

    @property
    def version(self) -> str:
        match = STABLE.fullmatch(self.tag)
        if not match:
            raise ValueError("版本号必须使用三段数字，例如 v1.2.3")
        return match[1]

    @property
    def url(self) -> str:
        if not STABLE.fullmatch(self.tag):
            raise ValueError("无效的发布标签")
        prefix = "/-/git" if self.source == "CNB" else ""
        return f"{HOSTS[self.source]}/{REPO}{prefix}/archive/refs/tags/{self.tag}.zip"


@dataclass(frozen=True)
class Branch:
    """A repository branch archive used by the manual full-package update."""
    source: str = "CNB"
    name: str = "main"

    @property
    def tag(self) -> str:
        return self.name

    @property
    def url(self) -> str:
        prefix = "/-/git" if self.source == "CNB" else ""
        return f"{HOSTS[self.source]}/{REPO}{prefix}/archive/refs/heads/{self.name}.zip"


def _open(url):
    headers = {"User-Agent": f"XiaozhiDesktop/{VERSION}"}
    if url.startswith("https://api."):
        headers["Accept"] = "application/json"
    request = Request(url, headers=headers)
    try:
        response = urlopen(request, timeout=30)
    except HTTPError as exc:
        if exc.code in (401, 403, 404):
            raise RuntimeError(
                f"无法读取 {url}（HTTP {exc.code}），请检查仓库是否公开、标签是否已发布。"
            ) from exc
        raise
    if not response.url.startswith("https://"):
        response.close()
        raise RuntimeError("更新源重定向到非 HTTPS 地址")
    return response


def _tags(data: bytes):
    # Git smart HTTP v0. Read the advertised refs without cloning or logging in.
    if not data.startswith(b"001e# service=git-upload-pack\n0000") or not data.endswith(b"0000"):
        raise ValueError("更新源未返回完整的 Git 标签列表")
    for name in re.findall(rb" refs/tags/([^\0\n]+)", data):
        tag = name.decode("utf-8", errors="replace")
        if STABLE.fullmatch(tag):
            yield tag


def _number(version):
    return tuple(map(int, version.split(".")))


def check(source: str = "CNB") -> Update | None:
    """Find the greatest stable tag, irrespective of the server's ordering."""
    url = f"{HOSTS[source]}/{REPO}.git/info/refs?service=git-upload-pack"
    with _open(url) as response:
        raw = response.read(MAX_REFS + 1)
    if len(raw) > MAX_REFS:
        raise ValueError("远端 Git 引用列表过大")
    newest = max((Update(source, tag) for tag in _tags(raw)),
                 key=lambda item: _number(item.version), default=None)
    if newest is None:
        if b" refs/tags/" in raw:
            raise ValueError("仓库尚未发布正式版本标签")
        return None
    if _number(newest.version) > _number(Update(source, VERSION).version):
        return newest
    return None


def notes(update):
    for source in dict.fromkeys((update.source, *SOURCES)):
        base = f"{HOSTS[source]}/{REPO}"
        if source == "CNB":
            release = base + "/-/releases"
            api = f"https://api.cnb.cool/{REPO}/-/releases/tags/{update.tag}"
            raw = f"{base}/-/git/raw/{update.tag}/CHANGELOG.md"
        else:
            release = base + "/releases"
            api = f"https://api.github.com/repos/{REPO}/releases/tags/{update.tag}"
            raw = f"https://raw.githubusercontent.com/{REPO}/{update.tag}/CHANGELOG.md"
        for url in (f"{release}/download/{update.tag}/CHANGELOG.md", api, raw):
            try:
                with _open(url) as response:
                    text = response.read(128 * 1024).decode("utf-8-sig").strip()
                if url == api:
                    text = json.loads(text).get("body") or ""
                if text and not text.startswith("<"):
                    return text
            except (OSError, RuntimeError, ValueError, AttributeError):
                continue
    return "此版本暂无更新说明。"


def download(update: Update, target: Path, progress=None) -> None:
    total = 0
    with _open(update.url) as response, target.open("xb") as output:
        size = int(response.headers.get("Content-Length", "0"))
        if size > MAX_DOWNLOAD:
            raise ValueError("更新包超过 512 MiB")
        last, previous = time.monotonic(), 0
        while chunk := response.read(64 * 1024):
            total += len(chunk)
            if total > MAX_DOWNLOAD:
                raise ValueError("更新包超过 512 MiB")
            output.write(chunk)
            now = time.monotonic()
            if progress and (now - last >= .25 or total == size):
                progress(total, size, (total - previous) / max(.001, now - last))
                last, previous = now, total
    if size and size != total:
        raise ValueError("更新包下载不完整")
