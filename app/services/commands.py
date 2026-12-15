"""Executable paths and environment shared by service and maintenance commands."""

import os
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QProcessEnvironment

ROOT = Path(__file__).resolve().parents[2]

MYSQL, REDIS, WEB, API, AI = "MySQL", "Redis", "管理前端", "管理 API", "小智 AI"
PORTS = {MYSQL: 3306, REDIS: 6379, WEB: 8001, API: 8002, AI: 8000}
CMD = Path(os.environ.get("COMSPEC", r"C:\Windows\System32\cmd.exe"))


@dataclass(frozen=True)
class Command:
    cwd: Path
    exe: Path
    args: tuple[str, ...]
    required: tuple[Path, ...] = ()
    encoding: str = "utf8"

    def missing(self):
        return [p for p in (self.cwd, self.exe, *self.required) if not p.exists()]


def runtime_path(root: Path, relative: str) -> Path:
    return root / "runtime" / relative


def services(root: Path) -> dict[str, Command]:
    rt, src = root / "runtime", root / "src/main"
    mysql = rt / "mysql-8.4.7"
    redis = rt / "Redis"
    web, api = src / "manager-web", src / "manager-api"
    ai = src / "xiaozhi-server"
    npm = "npm run serve" if (web / "node_modules/.bin/vue-cli-service.cmd").exists() else "npm install && npm run serve"
    return {
        MYSQL: Command(root, mysql / "bin/mysqld.exe",
                       (f"--defaults-file={mysql / 'my.ini'}", "--console"), (mysql / "my.ini",)),
        REDIS: Command(root / "data", redis / "redis-server.exe",
                       (str(redis / "redis.windows.conf"),), (redis / "redis.windows.conf",)),
        WEB: Command(web, CMD, ("/d", "/c", "chcp 65001 >nul & " + npm),
                     (web / "package.json", rt / "nodejs-v24.11.0/npm.cmd", rt / "nodejs-v24.11.0/node.exe")),
        API: Command(api, CMD, ("/d", "/c", "chcp 65001 >nul & mvn spring-boot:run"),
                     (api / "pom.xml", rt / "jdk-21.0.9/bin/java.exe", rt / "maven-3.9.11/bin/mvn.cmd")),
        AI: Command(ai, rt / "conda_env/python.exe", ("-u", "app.py"),
                    (ai / "app.py", rt / "ffmpeg/ffmpeg.exe")),
    }


def shell(root: Path):
    # Redirected cmd.exe reads a byte at a time and corrupts CP65001 input.
    return Command(root, CMD, ("/d", "/k", "chcp 936 >nul"), encoding="gbk")


def environment(root: Path):
    rt = root / "runtime"
    env = QProcessEnvironment.systemEnvironment()
    paths = {
        "JAVA_HOME": "jdk-21.0.9", "M2_HOME": "maven-3.9.11", "JDK_PATH": "jdk-21.0.9/bin",
        "MAVEN_PATH": "maven-3.9.11/bin", "PYTHON_PATH": "conda_env", "NODE_PATH": "nodejs-v24.11.0",
        "MYSQL_PATH": "mysql-8.4.7/bin", "REDIS_PATH": "Redis", "RUNTIME_PATH": "",
    }
    for key, value in paths.items():
        env.insert(key, str(rt / value))
    bins = ["conda_env", "conda_env/Scripts", "conda_env/Library/bin", "ffmpeg",
            "git-2.48.1/cmd", "git-2.48.1/bin", paths["JDK_PATH"], paths["MAVEN_PATH"],
            paths["MYSQL_PATH"], paths["REDIS_PATH"], paths["NODE_PATH"]]
    search = [str(rt / name) for name in bins]
    search.extend((str(root / "src/main/xiaozhi-server"), env.value("PATH")))
    env.insert("PATH", os.pathsep.join(search))
    for key in ("PYTHONHOME", "PYTHONPATH", "VIRTUAL_ENV", "QT_PLUGIN_PATH", "QT_QPA_PLATFORM_PLUGIN_PATH", "QML2_IMPORT_PATH"):
        env.remove(key)
    env.insert("PYTHONUTF8", "1")
    env.insert("PYTHONIOENCODING", "utf-8")
    return env
