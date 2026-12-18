"""Offline imports from the Windows full-module command-line package."""

from dataclasses import dataclass
from pathlib import Path
import re
import shutil
import tempfile

import psutil

from .mysql_setup import APP_CONFIG, CREDENTIALS, DB, INI, MARKER, MYSQL, SECRET_MARK, read_config

WELCOME = Path("data/.desktop_welcome")
SERVER = Path("src/main/xiaozhi-server")
CONFIG = SERVER / "data/.config.yaml"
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
    secret: bool
    data_files: tuple[str, ...]

    @property
    def summary(self):
        lines = ["、".join(self.groups)] if self.groups else []
        if self.data_files:
            lines.append("根目录 data 下检测到 " + "、".join(self.data_files))
        if self.database:
            lines.append("包含 MySQL 8.4.7 数据及管理 API 连接配置。")
        else:
            lines.append("仅导入配置和已识别的 Redis 文件，不迁移 MySQL。")
        if SERVER / "data" in self.paths:
            lines.append("已检测到服务器密钥。" if self.secret else "未配置有效密钥，启动时需重新设置。")
        lines.append("同名配置和数据目录会整体替换，旧内容备份到 archive/migration-*。")
        return "\n".join(lines)


def _has_secret(path):
    from ruamel.yaml import YAML
    try:
        config = YAML(typ="safe").load(path)
        manager = config.get("manager-api", {})
        secret = manager.get("secret")
    except OSError:
        raise
    except Exception:
        raise ValueError("无法读取语音服务 data/.config.yaml，请检查 YAML 和 manager-api 配置。") from None
    return isinstance(secret, str) and secret.strip() not in ("", "你的server.secret值")


DATADIR = re.compile(rb"(?im)^[ \t]*datadir[ \t]*=([^\r\n]*)")


def _check_datadir(content):
    entries = DATADIR.findall(content)
    if len(entries) != 1:
        raise ValueError("旧 my.ini 的 datadir 设置缺失或重复。")
    value = entries[0].strip().strip(b"\"'").replace(b"\\", b"/")
    if re.sub(b"/+", b"/", value).rstrip(b"/").lower().split(b"/")[-2:] != [b"data", b"mysql"]:
        raise ValueError("旧 my.ini 使用自定义数据目录，请核对旧包 data/mysql。")


def _check_api(path, database):
    _, _, connection = read_config(path)
    if database and not all(isinstance(connection.get(key), str) and connection[key].strip()
                            for key in ("username", "password")):
        raise ValueError("旧数据库缺少管理 API 连接账号或密码，请检查 application-dev.yml。")


def inspect(source: Path, root: Path) -> Plan:
    source, root = source.resolve(), root.resolve()
    local_archive = (source.parent in (root / "archive", root / "backup")
                     and source.name.startswith("legacy-"))
    if source == root or source in root.parents or (root in source.parents and not local_archive):
        raise ValueError("请选择独立的旧版一键包目录，不能选择当前目录或其上下级目录。")
    data = source / "data"
    if data.resolve() != data or (source / DB).resolve() != source / DB:
        raise ValueError("旧包 data 目录已重定向。")
    if (source / DB).exists() and not (source / DB).is_dir():
        raise ValueError("旧包 data/mysql 不是目录，请检查数据库文件。")
    api = (source / APP_CONFIG).is_file()
    voice = (source / CONFIG).is_file()
    db = (source / DB).is_dir() and any((source / DB).iterdir())
    data_files = tuple(path.name for path in (MARKER, SECRET_MARK, Path("data/dump.rdb"),
                       Path("data/appendonly.aof")) if (source / path).is_file())
    if db:
        data_files += ("mysql",)
    if (source / SECRET_MARK).exists() and not voice:
        raise ValueError(f"旧包缺少 {CONFIG.as_posix()}，请检查服务器密钥配置。")
    if db or (source / MARKER).exists():
        if not (source / DB / "mysql.ibd").is_file() or not (source / DB / "ibdata1").is_file():
            raise ValueError("旧数据库不完整或位于自定义目录，请检查旧包 data/mysql。")
        if not (source / INI).is_file() or not (root / MYSQL / "bin/mysqld.exe").is_file():
            raise ValueError("只支持同版 MySQL 8.4.7 数据迁移，请检查两边的 MySQL 版本。")
        if not api:
            raise ValueError("缺少管理 API 的 application-dev.yml，无法迁移数据库。")
        _check_datadir((source / INI).read_bytes())
    service_pair = api and (source / SERVER).is_dir()
    if not service_pair and not (data_files and (voice or api)):
        raise ValueError("请选择旧包根目录或 legacy-* 归档，需包含 data 下的本地数据或标记及 src/main 服务配置。")
    secret = voice and _has_secret(source / CONFIG)
    paths, groups = [], []
    for label, choices in GROUPS.items():
        present = [path for path in choices if (source / path).exists()]
        if present:
            paths.extend(present)
            groups.append(label)
    if db:
        paths.extend([DB, INI, APP_CONFIG])
        if (source / CREDENTIALS).is_file():
            paths.append(CREDENTIALS)
    elif api and not (root / MARKER).exists() and not (root / DB).exists():
        paths.append(APP_CONFIG)
    if APP_CONFIG in paths:
        _check_api(source / APP_CONFIG, db)
        if "智控台" not in groups:
            groups.append("智控台")
    if not paths:
        raise ValueError("未找到可迁移的配置。")
    return Plan(source, root, tuple(paths), tuple(groups), db, secret, data_files)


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
    if APP_CONFIG in plan.paths:
        _check_api(stage / APP_CONFIG, plan.database)
    if plan.database:
        ini = stage / INI
        content = ini.read_bytes()
        datadir = f'datadir="{(plan.root / DB).as_posix()}"'.encode()
        _check_datadir(content)
        content = DATADIR.sub(lambda _: datadir, content)
        ini.write_bytes(content)
        marker = plan.source / MARKER
        if marker.is_file():
            _copy(marker, stage / MARKER)
        else:
            (stage / MARKER).touch()
    if (stage / CONFIG).is_file() and _has_secret(stage / CONFIG):
        (stage / SECRET_MARK).parent.mkdir(exist_ok=True)
        if (plan.source / SECRET_MARK).is_file():
            _copy(plan.source / SECRET_MARK, stage / SECRET_MARK)
        else:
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
    if SERVER / "data" in targets or plan.database:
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
