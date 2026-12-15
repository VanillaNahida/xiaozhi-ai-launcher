"""Bootstrap a fresh local MySQL instance using only the bundled interpreter."""

import secrets
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

DATABASE = "xiaozhi_esp32_server"
APP_CONFIG = Path("src/main/manager-api/src/main/resources/application-dev.yml")
MARKER = Path("data/.mysql_init_sucess")  # Keep the original on-disk spelling.
CREDENTIALS = Path("MySQL密码.txt")
MYSQL = Path("runtime/mysql-8.4.7")


def prepare_config(root: Path, stage: Path, password: str):
    from ruamel.yaml import YAML

    yaml = YAML()
    yaml.preserve_quotes = True
    config = yaml.load(root / APP_CONFIG)
    connection = config["spring"]["datasource"]["druid"]
    if connection.get("username", "root") != "root" or not str(connection["url"]).startswith(
            (f"jdbc:mysql://127.0.0.1:3306/{DATABASE}", f"jdbc:mysql://localhost:3306/{DATABASE}")):
        raise ValueError("管理 API 使用自定义数据库连接，请先检查 application-dev.yml。")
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


def create_database(base: Path, stage: Path, password: str):
    """Run an isolated instance, verify credentials and shut it down before moving files."""
    import mysql.connector

    files = stage / "mysql"
    command = [str(base / "bin/mysqld.exe"), "--no-defaults", f"--basedir={base}",
               f"--datadir={files}", "--console"]
    print("正在创建 MySQL 系统表…")
    # --initialize prints a temporary root password. Never forward it to the terminal.
    subprocess.run([*command, "--initialize"], check=True, capture_output=True, timeout=180)
    sql = stage / "bootstrap.sql"
    sql.write_text(
        f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{password}';\n"
        f"CREATE DATABASE {DATABASE} CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;\n",
        encoding="ascii")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    print("正在验证数据库和管理 API 的连接凭据…")
    server = subprocess.Popen(
        [*command, "--bind-address=127.0.0.1", f"--port={port}", "--mysqlx=0",
         "--skip-log-bin", f"--init-file={sql}"],
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT)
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


def setup(root: Path):
    data = root / "data"
    data.mkdir(exist_ok=True)
    target = data / "mysql"
    if (root / MARKER).exists() or (root / CREDENTIALS).exists() or (
            target.exists() and any(target.iterdir())):
        raise FileExistsError("已检测到数据库或凭据，已取消操作，不会清空或覆盖现有数据。")
    if data.resolve() != data or target.resolve() != target:
        raise ValueError("数据库目录已重定向，请检查本地 data 目录。")
    with tempfile.TemporaryDirectory(prefix="mysql-setup-", dir=data) as temp:
        stage = Path(temp)
        password = secrets.token_urlsafe(24)
        prepare_config(root, stage, password)
        create_database(root / MYSQL, stage, password)
        # All writes and moves occur on one volume. Publish the success marker last.
        if target.exists():
            target.rmdir()  # Only an empty directory may be removed.
        changed = []
        try:
            for relative in (CREDENTIALS, Path("data/mysql"), MYSQL / "my.ini", APP_CONFIG, MARKER):
                destination = root / relative
                staged = stage / relative.name
                previous = stage / (relative.name + ".previous")
                if relative in (APP_CONFIG, MYSQL / "my.ini") and destination.exists():
                    shutil.copy2(destination, previous)
                    staged.replace(destination)
                else:
                    staged.rename(destination)
                changed.append((destination, staged, previous))
        except OSError:
            for destination, staged, previous in reversed(changed):
                if previous.exists():
                    previous.replace(destination)
                else:
                    destination.rename(staged)
            raise
    print("本地数据库已初始化，管理 API 配置已同步。请妥善保管 MySQL密码.txt。")


if __name__ == "__main__":
    try:
        setup(Path.cwd().resolve())
    except Exception as exc:
        sys.exit(f"MySQL 初始化失败 · {exc}")
