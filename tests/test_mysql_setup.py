"""Exercise the wizard and offline swaps without touching the bundled database."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QWidget

from app.services import mysql_setup as m
from app.ui.mysql_setup import MySQLDialog


class MySQLSetupTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.write(m.APP_CONFIG, """spring:
  datasource:
    druid:
      url: jdbc:mysql://localhost:3306/xiaozhi_esp32_server?useSSL=false
      username: root
      password: old-password
""")
        self.write(m.INI, '[mysqld]\ndatadir="data/mysql"\n')
        self.write(m.SECRET_MARK)
        self.write(m.CREDENTIALS)
        self.write(m.MARKER)
        self.write(m.DB / "other_db/table.ibd")
        for mock in (patch.object(m.psutil, "process_iter", return_value=[]),
                     patch.object(m, "create_database", side_effect=self.create),
                     patch.object(m.socket, "socket")):
            mock.start()
            self.addCleanup(mock.stop)

    def write(self, path, data="prior"):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(data, encoding="utf8")

    @staticmethod
    def create(base, stage, password, progress):
        (stage / "mysql").mkdir()
        (stage / "mysql/mysql.ibd").touch()

    def test_reset_and_backup(self):
        backup = m.setup(self.root, reset=True)
        self.assertTrue((backup / m.DB / "other_db/table.ibd").exists())
        self.assertTrue((backup / m.SECRET_MARK).exists())
        self.assertFalse((self.root / m.SECRET_MARK).exists())
        self.assertTrue((self.root / m.DB / "mysql.ibd").exists())
        self.assertNotIn("old-password", (self.root / m.APP_CONFIG).read_text())
        self.assertIn("old-password", (backup / m.APP_CONFIG).read_text())
        password = m.read_config(self.root / m.APP_CONFIG)[2]["password"]
        self.assertIn(password, (self.root / m.CREDENTIALS).read_text(encoding="utf8"))
        self.assertTrue((self.root / m.MARKER).is_file())

    def test_failed_publish_restores_every_original(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        rename = Path.rename

        def fail(path, dest):
            if dest == self.root / m.MARKER and path.parent.name.startswith("mysql-setup-"):
                raise PermissionError()
            return rename(path, dest)

        with patch.object(Path, "rename", fail), self.assertRaises(PermissionError):
            m.setup(self.root, reset=True)
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()})

    def test_custom_paths_and_database_names(self):
        self.write(m.INI, "datadir=elsewhere")
        with self.assertRaisesRegex(ValueError, "my.ini"):
            m.setup(self.root, reset=True)
        self.write(m.INI, "datadir=data/mysql")
        config = (self.root / m.APP_CONFIG).read_text()
        self.write(m.APP_CONFIG, config.replace(m.DATABASE, m.DATABASE + "_other"))
        with self.assertRaisesRegex(ValueError, "application-dev.yml"):
            m.setup(self.root, reset=True)
        m.create_database.assert_not_called()

    def test_server_started_during_setup(self):
        from types import SimpleNamespace
        m.psutil.process_iter.side_effect = [[], [SimpleNamespace(info={"name": "mysqld.exe"})]]
        with self.assertRaisesRegex(RuntimeError, "MySQL"):
            m.setup(self.root, reset=True)
        self.assertTrue((self.root / m.DB / "other_db/table.ibd").exists())
        self.assertFalse((self.root / "backup").exists())

    def test_dialog_requires_explicit_confirmation(self):
        parent = QWidget()
        parent.resize(815, 560)
        parent.show()
        self.addCleanup(parent.close)
        dialog = MySQLDialog(parent, self.root)
        dialog.show()
        self.assertFalse(dialog.yesButton.isEnabled())
        self.assertFalse(dialog.validate())
        m.create_database.assert_not_called()
        dialog.confirm.setChecked(True)
        dialog.yesButton.click()
        self.assertTrue(dialog.busy)
        dialog.reject()
        self.assertTrue(dialog.isVisible())
        for _ in range(250):
            time.sleep(0.02)
            self.app.processEvents()
            if not dialog.busy:
                break
        self.assertTrue(dialog.succeeded, dialog.detail.text())
        self.assertIn("backup", dialog.detail.text())
        self.assertNotIn("old-password", dialog.detail.text())
        dialog.yesButton.click()
