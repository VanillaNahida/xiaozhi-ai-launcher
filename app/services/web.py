"""Install and run the management frontend with the package's own Node.js."""

import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen
from zipfile import ZipFile


NODE_VERSION = "v24.11.0"
NODE_DIR = f"nodejs-{NODE_VERSION}"
NODE_PACKAGE = f"node-{NODE_VERSION}-win-x64"
# https://nodejs.org/en/blog/release/v24.11.0#shasums
NODE_SHA256 = "1054540bce22b54ec7e50ebc078ec5d090700a77657607a58f6a64df21f49fdd"
NPM_CLI = "node_modules/npm/bin/npm-cli.js"


def npm_works(node: Path) -> bool:
    files = ("node.exe", "npm.cmd", NPM_CLI, "node_modules/npm/bin/npm-prefix.js")
    if not all((node / name).is_file() for name in files):
        return False
    try:
        result = subprocess.run([node / "node.exe", node / NPM_CLI, "--version"],
                                capture_output=True, timeout=15)
        return result.returncode == 0 and bool(result.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        return False


def download_archive(base: str, archive: Path):
    url = f"{base}/{NODE_VERSION}/{NODE_PACKAGE}.zip"
    print(f"正在下载 Node.js 和 npm · {url}")
    digest = hashlib.sha256()
    with urlopen(url, timeout=30) as response, archive.open("wb") as output:
        while block := response.read(256 * 1024):
            if output.tell() + len(block) > 64 * 1024 * 1024:
                raise ValueError("Node.js 下载包过大。")
            digest.update(block)
            output.write(block)
            if output.tell() % (8 * 1024 * 1024) == 0:
                print(f"已下载 {output.tell() // (1024 * 1024)} MB")
    if digest.hexdigest() != NODE_SHA256:
        raise ValueError("Node.js 下载包校验失败，请检查网络后重试。")


def download_node(stage: Path) -> Path:
    archive = stage / "node.zip"
    try:
        download_archive("https://npmmirror.com/mirrors/node", archive)
    except (OSError, HTTPException, ValueError) as exc:
        print(f"镜像下载失败，改用 Node.js 官网 · {exc}")
        download_archive("https://nodejs.org/dist", archive)
    with ZipFile(archive) as package:
        package.extractall(stage)
    candidate = stage / NODE_PACKAGE
    if not npm_works(candidate):
        raise RuntimeError("下载的 Node.js 或 npm 无法运行。")
    return candidate


def ensure_node(root: Path, node: Path):
    print("正在检查内置 Node.js 和 npm…")
    if npm_works(node):
        return
    print("内置 Node.js 或 npm 缺失或损坏，正在修复…")
    with tempfile.TemporaryDirectory(dir=root, prefix=".maintenance-") as tmp:
        stage = Path(tmp)
        candidate = download_node(stage)
        # Leave unrelated global packages and user configuration in place.
        npm = node / "node_modules/npm"
        npm.parent.mkdir(parents=True, exist_ok=True)
        for name in ("node.exe", "npm.cmd"):
            (candidate / name).replace(node / name)
        previous = stage / "previous-npm"
        if npm.exists():
            npm.rename(previous)
        try:
            (candidate / "node_modules/npm").rename(npm)
        except OSError:
            if previous.exists():
                previous.rename(npm)
            raise
    print("内置 Node.js 和 npm 已修复。")


def run_npm(web: Path, node: Path, *args: str):
    # npm scripts must find the bundled node.exe before any system Node.
    env = os.environ.copy()
    env["PATH"] = str(node) + os.pathsep + env.get("PATH", "")
    subprocess.run([node / "node.exe", node / NPM_CLI, *args], cwd=web, env=env, check=True)


def install(web: Path, node: Path):
    print("正在安装管理前端依赖（npm install）…")
    run_npm(web, node, "install", "--include=dev", "--prefer-offline", "--no-audit", "--no-fund")
    for name in (".bin/vue-cli-service.cmd", "@vue/cli-service/bin/vue-cli-service.js"):
        if not (web / "node_modules" / name).is_file():
            raise RuntimeError(f"安装后仍缺少 {name}。")


def reinstall(root: Path, web: Path, node: Path):
    modules = web / "node_modules"
    if not modules.exists():
        install(web, node)
        return
    # A plain npm install can skip damaged files in an already installed package.
    stage = Path(tempfile.mkdtemp(dir=root, prefix=".maintenance-"))
    previous = stage / "node_modules"
    print(f"正在暂存原有依赖到 {previous}")
    try:
        modules.rename(previous)
    except OSError:
        stage.rmdir()
        raise
    try:
        install(web, node)
    except Exception:
        if modules.exists():
            modules.rename(stage / "incomplete")
        previous.rename(modules)
        print("已恢复原有前端依赖。")
        shutil.rmtree(stage, ignore_errors=True)
        raise
    print("正在清理旧依赖…")
    shutil.rmtree(stage, ignore_errors=True)


def run(root: Path, *, repair: bool):
    web = root / "src/main/manager-web"
    node = root / "runtime" / NODE_DIR
    for path in (web / "node_modules", node / "node_modules/npm"):
        if path.resolve() != path:
            raise ValueError(f"依赖目录已重定向，无法安全修复 {path}")
    if not (web / "package.json").is_file():
        raise FileNotFoundError(f"缺少前端清单 {web / 'package.json'}")
    ensure_node(root, node)
    if repair:
        reinstall(root, web, node)
        print("管理前端依赖修复完成。")
    else:
        install(web, node)
        print("正在启动管理前端…")
        run_npm(web, node, "run", "serve")


if __name__ == "__main__":
    try:
        run(Path(__file__).resolve().parents[2], repair=sys.argv[1] == "repair")
    except Exception as exc:
        sys.exit(f"管理前端操作失败 · {exc}\n请检查上方日志，可在「设置与更新」中修复依赖。")
