"""Exercise the tool catalogue and staging logic without network or live data."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from app.services import maintenance, mysql_setup
from app.services.tools import CONFIG, MYSQL_INIT, SHELL, TEST_PAGE, tools


class ToolTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent, prefix="tools test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.stage = self.root / "stage"
        self.stage.mkdir()
        self.menu = {item.name: item for item in tools(self.root)}

    def write(self, relative: str | Path, data: bytes):
        path = self.root / relative
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)
        return path

    def test_tools_are_local_and_use_bundled_environment(self):
        self.assertEqual(set(self.menu), {CONFIG, MYSQL_INIT, "MySQL 改密", TEST_PAGE, SHELL,
            "服务端性能测试", "更新一键包", "更新服务端代码", "更新依赖", "重装 Opus"})
        for name, item in self.menu.items():
            for command in item.commands:
                self.assertTrue(command.cwd.is_relative_to(self.root))
                if name != SHELL:
                    self.assertEqual(command.exe, self.root / "runtime/conda_env/python.exe")
                else:
                    self.assertIn("activate.bat", command.args[-1])
            if item.group == "维护与更新" or name == MYSQL_INIT:
                self.assertTrue(item.requires_idle)
                self.assertTrue(item.warning)
        self.assertEqual(self.menu[TEST_PAGE].url, "http://127.0.0.1:8006/index.html")
        self.assertEqual(len(self.menu["更新依赖"].commands), 1)
        music = self.write("src/main/music-xiaozhi-server/requirements.txt", b"")
        deps = next(t for t in tools(self.root) if t.name == "更新依赖")
        self.assertEqual(len(deps.commands), 2)
        self.assertIn(str(music), deps.commands[1].args)

    def test_dependency_install_locks_active_desktop_packages(self):
        requirements = self.write("scripts/requirements.txt", b"PySide6\n")
        with patch.object(maintenance, "version", return_value="1.2.3"), \
                patch.object(maintenance.subprocess, "run") as run:
            maintenance.install_deps(requirements, self.stage)
        args = run.call_args.args[0]
        pins = Path(args[args.index("-c") + 1]).read_text()
        self.assertIn("PySide6==1.2.3", pins)
        self.assertIn("PySide6-Fluent-Widgets==1.2.3", pins)
        self.assertIn("shiboken6==1.2.3", pins)
        self.assertNotIn("--upgrade", args)

    def test_mysql_will_not_reinitialize_existing_data(self):
        target = self.write("data/mysql/mysql.ibd", b"existing db")
        with self.assertRaises(FileExistsError):
            mysql_setup.setup(self.root)
        self.assertEqual(target.read_bytes(), b"existing db")
        self.assertFalse((self.root / mysql_setup.MARKER).exists())

    def test_mysql_failure_does_not_publish_credentials(self):
        with patch.object(mysql_setup, "prepare_config"), \
                patch.object(mysql_setup, "create_database", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                mysql_setup.setup(self.root)
        self.assertFalse((self.root / mysql_setup.CREDENTIALS).exists())
        self.assertEqual(list((self.root / "data").iterdir()), [])

    def test_source_update_preserves_config_and_backs_up_code(self):
        prefix = "main/xiaozhi-server/"
        app = self.write("src/" + prefix + "app.py", b"old")
        secret = self.write("src/" + prefix + "data/.config.yaml", b"local")
        config = self.write(mysql_setup.APP_CONFIG, b"local config")
        archive = self.stage / "upstream.zip"
        with ZipFile(archive, "w") as z:
            for item in ("main.py", prefix + "app.py", prefix + "requirements.txt",
                         prefix + "data/.config.yaml", mysql_setup.APP_CONFIG.as_posix()[4:]):
                z.writestr("upstream-main/" + item, b"upstream")
        changes = maintenance.extract(archive, self.stage, self.root, "server")
        maintenance.install(self.root, self.stage, changes, "server")
        self.assertEqual(app.read_bytes(), b"upstream")
        self.assertEqual(secret.read_bytes(), b"local")
        self.assertEqual(config.read_bytes(), b"local config")
        self.assertFalse((self.root / "main.py").exists())
        self.assertEqual(next((self.root / "backup").rglob("app.py")).read_bytes(), b"old")

    def test_pack_does_not_modify_runtime_or_desktop(self):
        archive = self.stage / "pack.zip"
        with ZipFile(archive, "w") as z:
            for item in (*maintenance.PACK_FILES, "main.py", "runtime/conda_env/python.exe",
                         "data/mysql/data", "scripts/init_mysql.py"):
                z.writestr("pack-main/" + item, b"upstream")
        changes = maintenance.extract(archive, self.stage, self.root, "pack")
        self.assertEqual(set(changes), {Path(x) for x in maintenance.PACK_FILES})

    def test_zip_traversal_rejected(self):
        archive = self.stage / "invalid.zip"
        with ZipFile(archive, "w") as z:
            z.writestr("repo/main/xiaozhi-server/../../main.py", b"wrong")
        with self.assertRaises(ValueError):
            maintenance.extract(archive, self.stage, self.root, "server")
        self.assertFalse((self.root / "main.py").exists())

    def test_failed_file_replacement_rolls_back(self):
        existing = self.write("scripts/existing.py", b"old")
        self.write("stage/scripts/existing.py", b"new")
        self.write("stage/scripts/new.py", b"new")
        with self.assertRaises(FileNotFoundError):
            maintenance.install(self.root, self.stage,
                                [Path("scripts/existing.py"), Path("scripts/new.py"),
                                 Path("scripts/missing.py")], "pack")
        self.assertEqual(existing.read_bytes(), b"old")
        self.assertFalse((self.root / "scripts/new.py").exists())
