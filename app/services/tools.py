"""Tool catalogue shared by the configuration page and the terminal."""

from dataclasses import dataclass
from pathlib import Path

from .commands import CMD, Command, runtime_path

CONFIG = "服务器密钥"
CONFIG_HINT = "请在弹出的窗口中完成密钥配置"
MYSQL_INIT = "初始化 MySQL"
SHELL = "虚拟环境终端"
SERVER_UPDATE = "更新服务端代码"
PACK_UPDATE = "更新一键包"
TEST_PAGE = "服务器测试页"

_CONFIG = "配置与初始化"
_TEST = "测试与调试"
_MAINTAIN = "维护与更新"


@dataclass(frozen=True)
class Tool:
    name: str
    group: str
    description: str
    commands: tuple[Command, ...]
    warning: str = ""
    url: str = ""
    requires_idle: bool = False


def tools(root: Path) -> list[Tool]:
    """Resolve paths again on each request, including optional music support."""
    python = runtime_path(root, "conda_env/python.exe")
    mysql = runtime_path(root, "mysql-8.4.7")
    scripts = root / "scripts"
    main = root / "src/main"
    server = main / "xiaozhi-server"
    music = main / "music-xiaozhi-server"
    database_config = main / "manager-api/src/main/resources/application-dev.yml"
    maintenance = Path(__file__).with_name("maintenance.py")

    def script(path: Path, *args: str, cwd=root, required=()) -> Command:
        return Command(cwd, python, ("-u", str(path), *args), (path, *required))

    def dependencies(folder: Path) -> Command:
        requirements = folder / "requirements.txt"
        return script(maintenance, "deps", str(requirements), required=(requirements,))

    installs = [dependencies(server)]
    if music.is_dir():
        installs.append(dependencies(music))

    activate = runtime_path(root, "conda_env/Scripts/activate.bat")
    shell = Command(root, CMD,
                    ("/d", "/k", r"chcp 936 >nul & call runtime\conda_env\Scripts\activate.bat"),
                    (python, activate), encoding="gbk")
    return [
        Tool(CONFIG, _CONFIG, "在配置向导中设置或更换智控台的 server.secret。",
             (script(scripts / "init_config_pyside6.py",
                     required=(server / "config_from_api.yaml",)),)),
        Tool(MYSQL_INIT, _CONFIG, "打开向导首次建库，或备份现有实例后重新初始化 MySQL。",
             (script(Path(__file__).with_name("mysql_setup.py"),
                     required=(mysql / "bin/mysqld.exe", database_config)),),
             warning="重新初始化会替换整个本地实例。旧数据和配置将备份到 backup/mysql-*。",
             requires_idle=True),
        Tool("MySQL 改密", _CONFIG, "设置管理 API 的连接账号、密码与本地数据库目录。",
             (script(scripts / "mysql_config_tool.py",
                     required=(database_config, mysql / "my.ini")),),
             warning="修改的是连接配置。请填写数据库中已有的账号和密码。更改目录不会迁移数据。",
             requires_idle=True),
        Tool(TEST_PAGE, _TEST, "在浏览器测试语音交互。端口 8006 可供局域网访问，唤醒词检测会使用麦克风。",
             (script(main / "digital-human/start.py",
                     required=(main / "digital-human/index.html",)),),
             url="http://127.0.0.1:8006/index.html"),
        Tool("服务端性能测试", _TEST, "配置密钥并启动管理 API 后，在终端输入测试编号。",
             (script(server / "performance_tester.py", cwd=server,
                     required=(server / "data/.config.yaml",)),)),
        Tool(SHELL, _TEST, "打开已激活内置 Python 环境的命令提示符。", (shell,)),
        Tool(PACK_UPDATE, _MAINTAIN, "手动从当前下载源（CNB 或 GitHub）下载 main 分支完整仓库 ZIP，热更新替换一键包文件。",
             (),
             warning="将下载当前仓库 main 分支的完整 ZIP，替换仓库跟踪的全部文件并重启控制端；运行环境、服务端源码、配置与用户数据会保留。",
             requires_idle=True),
        Tool(SERVER_UPDATE, _MAINTAIN, "同步上游小智服务端代码并安装主服务依赖。",
             (),
             warning="将从 GitHub 更新 src/main 下的服务代码。覆盖前会备份旧文件，请先保存本地修改。",
             requires_idle=True),
        Tool("更新依赖", _MAINTAIN, "安装主服务和已检测到的音乐服务依赖。",
             tuple(installs), warning="将用清华镜像更新内置 Python 环境中的软件包。",
             requires_idle=True),
        Tool("重装 Opus", _MAINTAIN, "重装 opuslib_next 并修复内置环境的 opus.dll。",
             (script(maintenance, "opus", required=(server / "requirements.txt",)),
              dependencies(server)),
             warning="将重新安装 Opus 库、替换动态链接库并检查服务端依赖。",
             requires_idle=True),
    ]
