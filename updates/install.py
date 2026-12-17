"""Validate a source ZIP and stage the managed application files on the same volume."""

import os
from pathlib import Path, PureWindowsPath
import shutil
import stat
import subprocess
import tempfile
import zipfile

from . import sources
from .replacer import PREFIX, PROTECTED, PYTHONW, ROLLBACK, STARTUP, TARGETS
from .sources import ROOT, Update

RECOVERED = os.environ.pop(ROLLBACK, "") == "1"
_STARTUP_STAGE = os.environ.pop(STARTUP, "")
_HELPER = Path(__file__).with_name("replacer.py")
FULL_REQUIRED = (
    "main.py", "Start.bat", "requirements.txt", "VERSION",
    "app/__init__.py", "updates/__init__.py", "updates/replacer.py",
    "scripts/init_config_pyside6.py", "scripts/mysql_config_tool.py",
    "scripts/requirements.txt",
)


def confirm_startup():
    """Call once the new UI is ready. The helper retains the old copy until then."""
    if _STARTUP_STAGE.startswith(PREFIX) and Path(_STARTUP_STAGE).name == _STARTUP_STAGE:
        stage = ROOT / _STARTUP_STAGE
        if (stage / "previous/main.py").is_file():
            (stage / "ready").touch()


def _runtime(*, require_helper=True) -> Path:
    pythonw = ROOT / PYTHONW
    for file in ((pythonw, _HELPER) if require_helper else (pythonw,)):
        if not file.is_file():
            raise FileNotFoundError(f"缺少更新组件 {file}")
    return pythonw


def _member_path(info: zipfile.ZipInfo, prefix: str, full: bool = False) -> Path | None:
    # CNB serves files at the archive root. GitHub adds a repository directory.
    name = info.orig_filename
    if not name.startswith(prefix):
        raise ValueError("源码包根目录不一致")
    name = name.removeprefix(prefix)
    if not name and info.is_dir():
        return None
    parts = name.removesuffix("/").split("/")
    if (any(c in name for c in '\\:*?"<>|') or any(ord(c) < 32 for c in name)
            or any(not p or p.endswith((".", " ")) or PureWindowsPath(p).is_reserved() for p in parts)):
        raise ValueError(f"更新包包含不安全路径 {name!r}")
    if stat.S_ISLNK(info.external_attr >> 16):
        raise ValueError(f"更新包不能包含链接 {name!r}")
    if not full:
        if parts[0] not in TARGETS or info.is_dir():
            return None
    elif info.is_dir() or parts[0].casefold() in {name.casefold() for name in PROTECTED}:
        return None
    if parts[0] in ("app", "updates") and len(parts) < 2:
        raise ValueError(f"更新包路径错误 {name!r}")
    if "__pycache__" in parts or parts[-1].endswith((".pyc", ".pyo")):
        return None
    return Path(*parts)


def _extract(archive: Path, candidate: Path, version: str | None, full: bool = False):
    with zipfile.ZipFile(archive) as package:
        files = package.namelist()
        roots = [""] if "VERSION" in files else [
            n.removesuffix("VERSION") for n in files if n.endswith("/VERSION") and n.count("/") == 1
        ]
        if len(roots) != 1 or roots[0] in ("/", "./", "../"):
            raise ValueError("无法确定源码包根目录，请检查 VERSION")
        seen = set()
        size = 0
        for info in package.filelist:
            path = _member_path(info, roots[0], full)
            if path is None:
                continue
            key = str(path).casefold()
            if key in seen:
                raise ValueError(f"更新包包含重复文件 {path}")
            seen.add(key)
            size += info.file_size
            if len(seen) > 10000 or size > 256 * 1024**2:
                raise ValueError("更新包文件数量或体积超过上限")
            target = candidate / path
            target.parent.mkdir(parents=True, exist_ok=True)
            with package.open(info) as src, target.open("xb") as dest:
                shutil.copyfileobj(src, dest)
            if path.suffix == ".py":
                compile(target.read_bytes(), str(path), "exec")
    required = FULL_REQUIRED if full else (*TARGETS, "app/__init__.py", "updates/__init__.py",
                                           "updates/replacer.py")
    for name in required:
        if not (candidate / name).exists():
            raise ValueError(f"更新包缺少 {name}")
    if not full and (candidate / "VERSION").read_text(encoding="utf-8-sig").strip() != version:
        raise ValueError("更新包内的 VERSION 与远端标签不一致")


def prepare(update: Update, progress=None, verifying=None, *, standalone=True, full=False) -> Path:
    _runtime(require_helper=standalone)
    stage = Path(tempfile.mkdtemp(prefix=PREFIX, dir=ROOT))
    try:
        archive = stage / "source.zip"
        sources.download(update, archive, progress)
        if verifying:
            verifying()
        _extract(archive, stage / "candidate", getattr(update, "version", None), full=full)
        archive.unlink()
        # Use the current installation's trusted helper, never the one from the ZIP.
        if standalone:
            shutil.copyfile(_HELPER, stage / "replacer.py")
        return stage
    except Exception:
        discard(stage)
        raise


def _check_stage(stage):
    if (stage.resolve().parent != ROOT.resolve() or not stage.name.startswith(PREFIX)
            or stage.resolve().name != stage.name or (stage / "previous").exists()):
        raise ValueError("无效的临时目录")


def discard(stage: Path):
    _check_stage(stage)
    shutil.rmtree(stage, ignore_errors=True)


def launch(stage: Path):
    """Call only after stopping services. Exit the app as soon as this returns."""
    pythonw = _runtime()
    _check_stage(stage)
    script = stage / "replacer.py"
    if script.read_bytes() != _HELPER.read_bytes() or not (stage / "candidate/main.py").is_file():
        raise ValueError("更新临时文件损坏")
    subprocess.Popen([str(pythonw), "-I", "-S", str(script), str(os.getpid())],
                     cwd=ROOT, close_fds=True)
