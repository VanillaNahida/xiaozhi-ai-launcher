"""Offline imports from the Windows full-module command-line package."""

from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import tempfile

import psutil

from .mysql_setup import APP_CONFIG, CREDENTIALS, MARKER, MYSQL

WELCOME = Path("data/.desktop_welcome")
SECRET_MARK = Path("data/.config_init_success")
SERVER = Path("src/main/xiaozhi-server")
CONFIG = SERVER / "data/.config.yaml"
DB = Path("data/mysql")
INI = MYSQL / "my.ini"
RESOURCES = APP_CONFIG.parent
WEB = Path("src/main/manager-web")
REDIS = Path("runtime/Redis/redis.windows.conf")
GROUPS = {
    "语音服务与密钥": [SERVER / "data", SERVER / "config.yaml", SERVER / "config_from_api.yaml",
                       SERVER / "agent-base-prompt.txt", SERVER / "mcp_server_settings.json"],
    "智控台": [RESOURCES / "application.yml", WEB / ".env", WEB / ".env.development",
               WEB / ".env.production", Path("src/main/manager-api/uploadfile")],
    "Redis": [REDIS, Path("data/dump.rdb"), Path("data/appendonly.aof")],
}


@dataclass(frozen=True)
class Plan:
    source: Path
    root: Path
    paths: tuple[Path, ...]
    groups: tuple[str, ...]
    database: bool

    @property
    def summary(self):
        db = "包含 MySQL 8.4.7 数据库和连接凭据。" if self.database else (
            "未找到旧数据库，仅导入配置。首次初始化时会生成新的本地数据库凭据。")
        return "、".join(self.groups) + "\n" + db + "\n同名配置和数据目录会整体替换，旧内容备份到 archive/migration-*。"


def inspect(source: Path, root: Path) -> Plan:
    source, root = source.resolve(), root.resolve()
    local_archive = (source.parent in (root / "archive", root / "backup")
                     and source.name.startswith("legacy-"))
    if source == root or source in root.parents or (root in source.parents and not local_archive):
        raise ValueError("请选择独立的旧版一键包目录，不能选择当前目录或其上下级目录。")
    entries = ("scripts/main.py", "archive/scripts/main.py", "scripts/migrate_desktop.py")
    if not (any((source / entry).is_file() for entry in entries) and (source / SERVER).is_dir()
            and (source / APP_CONFIG).is_file()):
        raise ValueError("请选择旧包根目录或完整的 legacy-* 归档，需包含旧版脚本和 src/main 下的服务。")
    paths, groups = [], []
    for label, choices in GROUPS.items():
        present = [path for path in choices if (source / path).exists()]
        if present:
            paths.extend(present)
            groups.append(label)
    if (source / SECRET_MARK).exists() and not (source / CONFIG).is_file():
        raise ValueError("旧包缺少 data/.config.yaml，请检查服务器密钥配置。")
    db = (source / DB).is_dir() and any((source / DB).iterdir())
    if db or (source / MARKER).exists():
        if not (source / INI).is_file() or not (root / MYSQL / "bin/mysqld.exe").is_file():
            raise ValueError("只支持同版 MySQL 8.4.7 数据迁移，请检查两边的 MySQL 版本。")
        if not (source / DB / "mysql.ibd").is_file() or not (source / DB / "ibdata1").is_file():
            raise ValueError("旧数据库不完整或位于自定义目录，请检查旧包 data/mysql。")
        paths.extend([DB, INI, APP_CONFIG])
        if (source / CREDENTIALS).is_file():
            paths.append(CREDENTIALS)
    elif not (root / MARKER).exists() and not (root / DB).exists():
        paths.append(APP_CONFIG)
    if not groups and not db:
        raise ValueError("未找到可迁移的配置。")
    return Plan(source, root, tuple(paths), tuple(groups), db)


def _offline(plan):
    for process in psutil.process_iter(["name", "exe", "cwd"]):
        info = process.info
        if info["name"] in ("mysqld.exe", "redis-server.exe"):
            raise RuntimeError("检测到数据库进程，请先关闭 MySQL 和 Redis 再迁移。")
        if any(value and Path(value).is_relative_to(plan.source)
               for value in (info["exe"], info["cwd"])):
            raise RuntimeError("旧包仍有进程运行，请关闭旧版服务和命令行窗口。")


def _copy(source, target):
    if source.resolve() != source or source.is_symlink():
        raise ValueError(f"不支持链接或重定向目录：{source.name}")
    if source.is_dir():
        target.mkdir(parents=True)
        for item in source.iterdir():
            _copy(item, target / item.name)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)


def _prepare(plan, stage):
    for path in plan.paths:
        _copy(plan.source / path, stage / path)
    if plan.database:
        ini = stage / INI
        content = ini.read_bytes()
        datadir = f'datadir="{(plan.root / DB).as_posix()}"'.encode()
        content, count = re.subn(rb"(?im)^[ \t]*datadir\s*=[^\r\n]*", lambda _: datadir, content)
        if count != 1:
            raise ValueError("旧 my.ini 的 datadir 设置缺失或重复。")
        ini.write_bytes(content)
        marker = plan.source / MARKER
        if marker.is_file():
            _copy(marker, stage / MARKER)
        else:
            (stage / MARKER).touch()
    if (stage / CONFIG).is_file():
        (stage / SECRET_MARK).parent.mkdir(exist_ok=True)
        if (plan.source / SECRET_MARK).is_file():
            _copy(plan.source / SECRET_MARK, stage / SECRET_MARK)
        else:
            from ruamel.yaml import YAML
            try:
                config = YAML(typ="safe").load(stage / CONFIG) or {}
                secret = (config.get("manager-api") or {}).get("secret")
            except Exception:
                raise ValueError("无法读取旧版服务器密钥配置，请检查 YAML 格式。") from None
            if secret and secret != "你的server.secret值":
                (stage / SECRET_MARK).touch()


def migrate(plan: Plan) -> Path:
    """Stage first, move old targets into a unique backup, roll back on errors."""
    root = plan.root
    _offline(plan)
    if inspect(plan.source, root) != plan:
        raise ValueError("目录内容已变化，请重新选择旧包。")
    targets = list(plan.paths)
    if plan.database:
        targets.append(MARKER)
        if CREDENTIALS not in targets:
            targets.append(CREDENTIALS)
    if SERVER / "data" in targets:
        targets.append(SECRET_MARK)
    for path in [*targets, Path("archive"), WELCOME]:
        if (root / path).resolve() != root / path:
            raise ValueError(f"目标路径已重定向：{path}")
    with tempfile.TemporaryDirectory(prefix=".migration-", dir=root) as tmp:
        stage = Path(tmp)
        _prepare(plan, stage)
        _offline(plan)
        (root / "archive").mkdir(exist_ok=True)
        backup = Path(tempfile.mkdtemp(prefix="migration-", dir=root / "archive"))
        changed = []
        try:
            for path in targets:
                dest, old = root / path, backup / path
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    old.parent.mkdir(parents=True, exist_ok=True)
                    dest.rename(old)
                changed.append(path)
                if (stage / path).exists():
                    (stage / path).rename(dest)
            (root / WELCOME).parent.mkdir(exist_ok=True)
            (root / WELCOME).touch()
        except OSError:
            for path in reversed(changed):
                if (root / path).exists():
                    (root / path).rename(stage / path)
                if (backup / path).exists():
                    (backup / path).rename(root / path)
            raise
        return backup
