"""Bootstrap a fresh local MySQL instance using only the bundled interpreter."""

import re
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil

DATABASE = "xiaozhi_esp32_server"
APP_CONFIG = Path("src/main/manager-api/src/main/resources/application-dev.yml")
MARKER = Path("data/.mysql_init_sucess")  # Keep the original on-disk spelling.
CREDENTIALS = Path("MySQL密码.txt")
MYSQL = Path("runtime/mysql-8.4.7")
DB = Path("data/mysql")
INI = MYSQL / "my.ini"
SECRET_MARK = Path("data/.config_init_success")
TARGETS = (CREDENTIALS, DB, INI, APP_CONFIG, SECRET_MARK, MARKER)


def existing(root: Path) -> bool:
    target = root / DB
    return ((root / MARKER).exists() or (root / CREDENTIALS).exists()
            or (target.exists() and (not target.is_dir() or any(target.iterdir()))))


def read_config(path: Path):
    from ruamel.yaml import YAML, YAMLError

    yaml = YAML()
    yaml.preserve_quotes = True
    try:
        config = yaml.load(path)
        connection = config["spring"]["datasource"]["druid"]
        url = connection["url"].partition("?")[0]
    except (KeyError, AttributeError, TypeError, ValueError, YAMLError):
        raise ValueError("请检查 application-dev.yml 中的 spring.datasource.druid 连接配置。") from None
    if url not in (f"jdbc:mysql://127.0.0.1:3306/{DATABASE}", f"jdbc:mysql://localhost:3306/{DATABASE}"):
        raise ValueError("管理 API 使用自定义数据库连接，请先检查 application-dev.yml。")
    return yaml, config, connection


def prepare_config(root: Path, stage: Path, password: str):
    yaml, config, connection = read_config(root / APP_CONFIG)
    if connection.get("username", "root") != "root":
        raise ValueError("管理 API 使用自定义数据库账号，请检查 application-dev.yml。")
    connection["username"] = "root"
    connection["password"] = password
    yaml.dump(config, stage / APP_CONFIG.name)
    (stage / CREDENTIALS).write_text(f"用户名: root\n密码: {password}\n", encoding="utf-8")
    (stage / MARKER.name).write_text(".sucess", encoding="utf-8")
    (stage / "my.ini").write_text(f"""[mysqld]
datadir="{(root / 'data/mysql').as_posix()}"
bind-address=127.0.0.1
mysqlx=0
port=3306
character-set-server=utf8mb4
collation-server=utf8mb4_unicode_ci

[client]
default-character-set=utf8mb4
port=3306
""", encoding="utf-8")


def create_database(base: Path, stage: Path, password: str, progress=print):
    """Run an isolated instance, verify credentials and shut it down before moving files."""
    import mysql.connector

    files = stage / "mysql"
    command = [str(base / "bin/mysqld.exe"), "--no-defaults", f"--basedir={base}",
               f"--datadir={files}", "--console"]
    progress("正在创建 MySQL 系统表…")
    # --initialize prints a temporary root password. Never forward it to the terminal.
    result = subprocess.run([*command, "--initialize"], capture_output=True, timeout=180,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError(f"MySQL 系统表创建失败（退出码 {result.returncode}），请检查路径、写入权限和磁盘空间。")
    sql = stage / "bootstrap.sql"
    sql.write_text(
        f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{password}';\n"
        f"CREATE DATABASE {DATABASE} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n",
        encoding="ascii")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    progress("正在验证数据库和管理 API 的连接凭据…")
    server = subprocess.Popen(
        [*command, "--bind-address=127.0.0.1", f"--port={port}", "--mysqlx=0",
         "--skip-log-bin", f"--init-file={sql}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        deadline = time.monotonic() + 60
        while server.poll() is None and time.monotonic() < deadline:
            try:
                conn = mysql.connector.connect(user="root", password=password,
                    host="127.0.0.1", port=port, database=DATABASE, connection_timeout=2)
            except mysql.connector.Error:
                time.sleep(0.5)
                continue
            with conn, conn.cursor() as cursor:
                cursor.execute("SELECT @@datadir")
                if not files.samefile(cursor.fetchone()[0]):
                    raise RuntimeError("验证数据库目录失败。")
                cursor.execute("SHUTDOWN")
            if server.wait(timeout=60) != 0:
                raise RuntimeError("临时 MySQL 进程未正常退出。")
            return
        raise RuntimeError("本地临时 MySQL 启动或凭据验证失败，未写入初始化标记。")
    finally:
        if server.poll() is None:
            server.kill()
            server.wait()


def datadir(root: Path) -> Path:
    text = (root / INI).read_text(encoding="utf-8-sig")
    dirs = re.findall(r"(?im)^[ \t]*datadir[ \t]*=([^\r\n]*)", text)
    if len(dirs) > 1:
        raise ValueError("my.ini 中有多个 datadir，请先检查数据库配置。")
    if not dirs:
        return root / DB
    path = dirs[0].strip().strip('"\'').replace("\\\\", "\\")
    return (root / path).resolve()


def initialized(root: Path) -> bool:
    if not (root / MARKER).is_file() or not (root / INI).is_file():
        return False
    try:
        folder = datadir(root)
        return all((folder / name).is_file() for name in ("mysql.ibd", "ibdata1"))
    except (OSError, ValueError):
        return False


def check_local(root: Path, reset: bool):
    for relative in (*TARGETS, Path("backup")):
        path = root / relative
        if path.resolve() != path or path.is_symlink():
            raise ValueError(f"路径已重定向，请检查 {relative}。")
        if path.exists() and path.is_dir() != (relative in (DB, Path("backup"))):
            raise ValueError(f"路径类型异常，请检查 {relative}。")
    if not reset and existing(root):
        raise FileExistsError("已检测到数据库、凭据或标记。请在「配置与工具」打开 MySQL 初始化向导。")
    if (root / INI).is_file() and datadir(root) != root / DB:
        raise ValueError("my.ini 指向自定义数据目录。请先核对数据位置，向导只支持本包 data/mysql。")
    if any((p.info["name"] or "").lower() in ("mysqld", "mysqld.exe")
           for p in psutil.process_iter(["name"])):
        raise RuntimeError("请先关闭本机 MySQL 服务，再重试。")
    with socket.socket() as sock:
        sock.settimeout(0.2)
        if sock.connect_ex(("127.0.0.1", 3306)) == 0:
            raise RuntimeError("本机 3306 端口被占用，请停止相关服务后重试。")


def publish(root: Path, stage: Path) -> Path:
    # Keep originals outside TemporaryDirectory even if rollback itself fails.
    (root / "backup").mkdir(exist_ok=True)
    backup = Path(tempfile.mkdtemp(prefix="mysql-", dir=root / "backup"))
    changed = []
    try:
        for relative in TARGETS:
            dest, old = root / relative, backup / relative
            if dest.exists():
                old.parent.mkdir(parents=True, exist_ok=True)
                dest.rename(old)
            changed.append(relative)
            # A new management database needs a new server.secret.
            if relative != SECRET_MARK:
                (stage / relative.name).rename(dest)
    except OSError as exc:
        failures = []
        for relative in reversed(changed):
            dest, old = root / relative, backup / relative
            try:
                if dest.exists():
                    dest.rename(stage / relative.name)
                if old.exists():
                    old.rename(dest)
            except OSError:
                failures.append(str(relative))
        if failures:
            raise RuntimeError(f"恢复失败，请停止操作并检查备份 {backup} 和 {', '.join(failures)}") from exc
        raise
    return backup


def setup(root: Path, *, reset=False, progress=print) -> Path:
    root = root.resolve()
    data = root / "data"
    data.mkdir(exist_ok=True)
    check_local(root, reset)
    with tempfile.TemporaryDirectory(prefix="mysql-setup-", dir=data) as temp:
        stage = Path(temp)
        password = secrets.token_urlsafe(24)
        prepare_config(root, stage, password)
        create_database(root / MYSQL, stage, password, progress)
        progress("正在备份原有文件并同步管理 API 配置…")
        check_local(root, reset)
        backup = publish(root, stage)
    progress(f"本地数据库已初始化，原配置备份至 {backup}。请妥善保管 MySQL密码.txt。")
    return backup


if __name__ == "__main__":
    try:
        setup(Path.cwd().resolve())
    except Exception as exc:
        sys.exit(f"MySQL 初始化失败 · {exc}")
