"""Exercise startup transitions without writing credentials or launching services."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from app.services.commands import AI, API, MYSQL, REDIS, WEB, Command, services
from app.services.launcher import Launcher
from app.services.processes import Processes
from app.services.mysql_setup import INI
from app.services.tools import CONFIG, MYSQL_INIT


class LauncherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        (self.root / "data").mkdir()
        self.jobs = Processes(self.root)
        self.launcher = Launcher(self.root, self.jobs)
        self.addCleanup(self.launcher.cancel)
        self.order = []
        self.jobs.start = lambda name, commands: self.order.append(name)
        ports = patch("app.services.launcher.listening", return_value=False)
        self.port = ports.start()
        self.addCleanup(ports.stop)
        files = patch.object(Command, "missing", return_value=[])
        files.start()
        self.addCleanup(files.stop)

    def test_first_run(self):
        with patch.object(Command, "missing", return_value=[self.root / INI]):
            self.launcher.begin()
        self.launcher.begin()
        self.assertEqual(self.order, [MYSQL_INIT])
        (self.root / "data/.mysql_init_sucess").touch()
        (self.root / INI).parent.mkdir(parents=True)
        (self.root / INI).touch()
        self.assertFalse(self.launcher.initialized)
        (self.root / "data/mysql").mkdir()
        for filename in ("mysql.ibd", "ibdata1"):
            (self.root / "data/mysql" / filename).touch()
        self.jobs.finished.emit(MYSQL_INIT, 0)
        self.launcher.tick()
        self.assertEqual(self.order, [MYSQL_INIT, MYSQL, REDIS, WEB])
        self.port.return_value = True
        self.launcher.tick()
        self.launcher.tick()
        self.assertEqual(self.order[-2:], [API, CONFIG])
        (self.root / "data/.config_init_success").touch()
        config = self.root / "src/main/xiaozhi-server/data/.config.yaml"
        config.parent.mkdir(parents=True)
        config.touch()
        self.jobs.finished.emit(CONFIG, 0)
        self.assertEqual(self.order[-1], AI)
        self.assertFalse(self.launcher.phase)
        self.assertFalse(self.launcher.timer.isActive())

    def test_occupied_port_and_failed_init(self):
        self.port.side_effect = lambda port: port == 3306
        self.launcher.begin()
        self.assertFalse(self.order)
        self.port.side_effect = None
        self.launcher.begin()
        self.jobs.finished.emit(MYSQL_INIT, 1)
        self.assertEqual(self.order, [MYSQL_INIT])
        self.assertFalse(self.launcher.phase)

    def test_stop_cancels_followup(self):
        self.launcher.begin()
        self.launcher.cancel()
        (self.root / "data/.mysql_init_sucess").touch()
        self.jobs.finished.emit(MYSQL_INIT, 0)
        self.assertEqual(self.order, [MYSQL_INIT])

    def test_paths_relative_to_current_package(self):
        commands = services(self.root)
        self.assertEqual(commands[AI].exe, self.root / "runtime/conda_env/python.exe")
        self.assertEqual(commands[MYSQL].args[0], f"--defaults-file={self.root / 'runtime/mysql-8.4.7/my.ini'}")
        self.assertTrue(all(cmd.cwd.is_relative_to(self.root) for cmd in commands.values()))
