"""Standalone helper copied out of the running app. Keep compatible with Python 3.10."""

import logging
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

TARGETS = ("app", "updates", "main.py", "requirements.txt", "Start.bat", "VERSION")
# Local runtime, data and legacy directories must never come from the archive.
PROTECTED = {
    ".git", ".venv", ".preview", ".desktop-update.lock",
    "__pycache__", "node_modules", "runtime", "src", "data", "logs",
    "backup", "archive", "migration-assets", "MySQL密码.txt", "desktop-update.log",
}
PYTHONW = "runtime/conda_env/pythonw.exe"
PREFIX = ".xiaozhi-update-"
STARTUP = "XIAOZHI_UPDATE_STAGE"
ROLLBACK = "XIAOZHI_UPDATE_RECOVERED"


def targets(candidate: Path, full: bool = False):
    """Return the top-level entries swapped into the package for this update mode."""
    if not full:
        return TARGETS
    protected = {name.casefold() for name in PROTECTED}
    return sorted((path.name for path in candidate.iterdir()
                   if path.name.casefold() not in protected), key=str.casefold)


def wait_for_exit(pid: int):
    import _winapi

    try:
        handle = _winapi.OpenProcess(_winapi.SYNCHRONIZE, False, pid)
    except OSError as error:
        if error.winerror == 87:  # ERROR_INVALID_PARAMETER when PID already exited
            return
        raise
    try:
        if _winapi.WaitForSingleObject(handle, 60000) != _winapi.WAIT_OBJECT_0:
            raise TimeoutError("桌面端未退出，已取消安装")
    finally:
        _winapi.CloseHandle(handle)


def _move(source: Path, target: Path):
    # Windows sometimes holds the executable briefly after process termination.
    deadline = time.monotonic() + 10
    while True:
        try:
            source.rename(target)
            return
        except PermissionError:
            if time.monotonic() > deadline or target.exists():
                raise
            time.sleep(0.25)


def _start(root, **flags):
    return subprocess.Popen([str(root / PYTHONW), str(root / "main.py")],
                            env=dict(os.environ, **flags), cwd=root)


def _verify_startup(proc, stage):
    deadline = time.monotonic() + 90
    while not (stage / "ready").is_file():
        if proc.poll() is not None:
            raise RuntimeError(f"新版启动失败，退出码 {proc.returncode}")
        if time.monotonic() > deadline:
            # Never take files from underneath a process that may still be running.
            raise TimeoutError("新版未确认启动，保留旧版备份供手动恢复")
        time.sleep(0.2)


def replace(stage: Path, progress=None, before_start=None, full: bool = False):
    root = stage.parent
    previous = stage / "previous"
    candidate = stage / "candidate"
    names = targets(candidate, full=full)
    if not names:
        raise ValueError("更新包没有可替换的文件")
    previous.mkdir()
    moved = []
    proc = None
    try:
        for name in names:
            old = root / name
            existed = old.exists() or old.is_symlink()
            if existed:
                _move(old, previous / name)
            moved.append((name, existed))
            _move(candidate / name, root / name)
            if progress:
                progress(len(moved), len(names), name)
        if before_start:
            before_start()
        proc = _start(root, **{STARTUP: stage.name})
        _verify_startup(proc, stage)
    except Exception:
        if proc is not None and proc.poll() is None:
            raise
        for name, existed in reversed(moved):
            current = root / name
            if current.exists() or current.is_symlink():
                _move(current, candidate / name)
            if existed:
                _move(previous / name, current)
        try:
            previous.rmdir()
        except OSError:
            # Keep the backup directory if a rollback step failed so it can be
            # restored manually from the temporary update directory.
            pass
        if before_start:
            before_start()
        _start(root, **{ROLLBACK: "1"})
        raise


def main(stage: Path, pid: int):
    if not stage.name.startswith(PREFIX) or not (stage / "candidate/main.py").is_file():
        return 1
    if (stage / "previous").exists() or (stage / "ready").exists():
        return 1
    logging.basicConfig(filename=stage.parent / "desktop-update.log", encoding="utf-8",
                        format="%(asctime)s %(message)s", level=logging.INFO)
    try:
        wait_for_exit(pid)
        replace(stage)
    except Exception:
        logging.exception("更新失败，临时目录 %s", stage)
        if not (stage / "previous").exists():
            shutil.rmtree(stage, ignore_errors=True)
        return 1
    logging.info("更新成功，已收到桌面端启动确认")
    shutil.rmtree(stage, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(__file__).resolve().parent, int(sys.argv[1])))
