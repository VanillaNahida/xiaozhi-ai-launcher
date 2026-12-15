"""Runner for the embedded server environment. Desktop upgrades live in updates/."""

import filecmp
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import zipfile
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path, PureWindowsPath
from urllib.request import urlopen


REPOS = {
    "pack": "VanillaNahida/xiaozhi-server-full-module-onekey",
    "server": "xinnan-tech/xiaozhi-esp32-server",
}
PACK_FILES = {
    "scripts/init_config_pyside6.py", "scripts/mysql_config_tool.py",
    "scripts/requirements.txt", "scripts/assets/server_secret_config.gif", "version.json",
}
MODULES = {"xiaozhi-server", "manager-api", "manager-web", "manager-mobile", "digital-human"}
PRESERVE = {
    ".git", "node_modules", "target", "models", "music", "logs", "uploadfile",
    "audio_ref", "asr-models", "__pycache__", ".secrets.yaml", ".config.yaml",
}
MAX_DOWNLOAD = 512 * 1024 * 1024
MAX_EXTRACT = 2 * 1024 * 1024 * 1024
MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple/"
UI_PACKAGES = ("PySide6", "PySide6-Addons", "PySide6-Essentials", "PySide6-Pdf",
               "PySide6-WebEngine", "shiboken6", "PySide6-Fluent-Widgets",
               "PySideSix-Frameless-Window", "darkdetect", "pywin32", "psutil")


def download(repo: str, path: Path):
    url = f"https://codeload.github.com/{repo}/zip/refs/heads/main"
    print(f"从 {repo} 获取 main 分支…")
    with urlopen(url, timeout=60) as response, path.open("xb") as out:
        while block := response.read(1024 * 1024):
            if out.tell() + len(block) > MAX_DOWNLOAD:
                raise ValueError("下载包过大。")
            out.write(block)
            if out.tell() % (16 * 1024 * 1024) == 0:
                print(f"已下载 {out.tell() // 1048576} MB")


def destination(mode: str, member: zipfile.ZipInfo) -> Path | None:
    """Map only known upstream modules. Never unpack archives into the project."""
    parts = member.filename.rstrip("/").split("/")
    if (stat.S_ISLNK(member.external_attr >> 16)
            or any(not s or s.endswith((" ", ".")) or PureWindowsPath(s).is_reserved()
                   or any(c in s for c in '\\:*?"<>|') for s in parts)):
        raise ValueError(f"无效压缩包路径 {member.filename}")
    if member.is_dir():
        return None
    relative = parts[1:]  # GitHub's repository-branch/ directory
    if mode == "pack":
        return Path(*relative) if "/".join(relative) in PACK_FILES else None
    if len(relative) < 3 or relative[0] != "main" or relative[1] not in MODULES:
        return None
    lowered = [part.lower() for part in relative]
    if set(lowered) & PRESERVE or lowered[2] in {"data", "mysql"}:
        return None
    if lowered[-1].startswith(".env") or lowered[-1].endswith((".log", ".pem", ".key")):
        return None
    return Path("src", *relative)


def extract(archive: Path, stage: Path, root: Path, mode: str):
    seen = set()
    changes = []
    size = 0
    with zipfile.ZipFile(archive) as source:
        for member in source.infolist():
            relative = destination(mode, member)
            if relative is None:
                continue
            target = root / relative
            if target.resolve() != target or relative in seen:
                raise ValueError(f"目标路径重复或被重定向 {relative}")
            seen.add(relative)
            if target.exists() and target.name.lower().endswith((".yml", ".yaml", ".properties",
                    ".ini", ".toml", "config.json", "settings.json", "agent-base-prompt.txt")):
                continue
            size += member.file_size
            if size > MAX_EXTRACT:
                raise ValueError("解压内容过大。")
            staged = stage / relative
            staged.parent.mkdir(parents=True, exist_ok=True)
            with source.open(member) as src, staged.open("xb") as dst:
                shutil.copyfileobj(src, dst)
            if not target.exists() or not filecmp.cmp(staged, target, shallow=False):
                changes.append(relative)
    expected = ({"scripts/requirements.txt", "scripts/init_config_pyside6.py",
                 "scripts/mysql_config_tool.py"} if mode == "pack" else
                {"src/main/xiaozhi-server/app.py", "src/main/xiaozhi-server/requirements.txt"})
    if not all(Path(name) in seen for name in expected):
        raise ValueError("上游目录结构不匹配，已取消替换。")
    return changes


def install(root: Path, stage: Path, changes: list[Path], mode: str):
    if not changes:
        print("没有需要替换的文件。")
        return
    backups = root / "backup"
    if backups.resolve() != backups:
        raise ValueError("备份目录已重定向。")
    backups.mkdir(exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix=f"{mode}-", dir=backups))
    print(f"正在更新 {len(changes)} 个文件。旧文件备份目录为 {backup}")
    changed = []
    try:
        for relative in changes:
            target, previous = root / relative, backup / relative
            if target.exists():
                previous.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(target, previous)
            target.parent.mkdir(parents=True, exist_ok=True)
            (stage / relative).replace(target)
            changed.append(relative)
    except (OSError, KeyboardInterrupt):
        for relative in reversed(changed):
            previous = backup / relative
            if previous.exists():
                previous.replace(root / relative)
            else:
                (root / relative).rename(stage / relative)
        raise


def install_deps(requirements: Path, stage: Path):
    # Never let a server-side upgrade replace Qt while the desktop UI is running.
    pins = []
    for package in UI_PACKAGES:
        try:
            pins.append(f"{package}=={version(package)}")
        except PackageNotFoundError:
            continue
    constraints = stage / "desktop-constraints.txt"
    constraints.write_text("\n".join(pins) + "\n", encoding="utf-8")
    subprocess.run([sys.executable, "-m", "pip", "install", "-c", str(constraints),
                    "-r", str(requirements), "-i", MIRROR], cwd=requirements.parent, check=True)


def repair_opus(root: Path, stage: Path):
    requirements = root / "src/main/xiaozhi-server/requirements.txt"
    pin = re.search(r"^opuslib[-_]next==[\w.]+", requirements.read_text(encoding="utf-8"), re.I | re.M)
    if not pin:
        raise ValueError("未在服务端 requirements.txt 中找到 opuslib_next 版本。")
    subprocess.run([sys.executable, "-m", "pip", "install", "--force-reinstall", "--no-deps",
                    pin.group(), "-i", MIRROR], check=True)
    target = Path("runtime/conda_env/opus.dll")
    dll = root / target.parent / "Lib/site-packages/opuslib_next/libs/opus.dll"
    subprocess.run([sys.executable, "-c", "import ctypes,sys; ctypes.CDLL(sys.argv[1]).opus_get_version_string",
                    str(dll)], check=True)
    (stage / target.parent).mkdir(parents=True)
    shutil.copy2(dll, stage / target)
    install(root, stage, [target], "opus")


def run(root: Path, mode: str):
    with tempfile.TemporaryDirectory(dir=root, prefix=".maintenance-") as tmp:
        stage = Path(tmp)
        if mode == "opus":
            repair_opus(root, stage)
            return
        if mode == "deps":
            install_deps(Path(sys.argv[2]), stage)
            return
        archive = stage / "upstream.zip"
        download(REPOS[mode], archive)
        changes = extract(archive, stage, root, mode)
        install(root, stage, changes, mode)


if __name__ == "__main__":
    try:
        run(Path.cwd().resolve(), sys.argv[1])
    except Exception as exc:
        sys.exit(f"维护失败 · {exc}")
