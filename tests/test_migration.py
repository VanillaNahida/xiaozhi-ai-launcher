import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QWidget
from PySide6.QtTest import QTest

from app.services import migration as m
from app.ui.migration import MigrationDialog


API = b"""spring:
  datasource:
    druid:
      url: jdbc:mysql://127.0.0.1:3306/xiaozhi_esp32_server?useSSL=false
      username: root
      password: test-password
"""


def put(path, content=b"test"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


class MigrationTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(tmp.cleanup)
        self.old = Path(tmp.name).resolve() / "legacy"
        self.new = self.old.parent / "desktop"
        put(self.old / "scripts/main.py")
        put(self.old / m.APP_CONFIG, API)
        put(self.old / m.CONFIG, b"manager-api:\r\n  secret: example\r\n")
        put(self.new / m.CONFIG, b"current")
        put(self.new / m.APP_CONFIG, b"current")
        (self.new / "data").mkdir()
        processes = patch.object(m.psutil, "process_iter", return_value=[])
        processes.start()
        self.addCleanup(processes.stop)

    def test_scriptless_package_and_stale_secret_marker(self):
        (self.old / "scripts/main.py").unlink()
        put(self.old / "data/dump.rdb")
        put(self.old / m.SECRET_MARK)
        put(self.old / m.CONFIG, b"manager-api: {secret: ''}")
        put(self.new / m.SECRET_MARK)
        put(self.new / m.MARKER)
        plan = m.inspect(self.old, self.new)
        self.assertIn("dump.rdb", plan.summary)
        self.assertIn("未配置有效密钥", plan.summary)
        self.assertNotIn("test-password", plan.summary)
        backup = m.migrate(plan)
        self.assertFalse((self.new / m.SECRET_MARK).exists())
        self.assertTrue((backup / m.SECRET_MARK).exists())
        self.assertEqual((self.new / m.APP_CONFIG).read_bytes(), b"current")

    def test_bad_key_config_rejected_before_copy(self):
        put(self.old / m.SECRET_MARK)
        put(self.old / m.CONFIG, b"manager-api: [sensitive")
        with self.assertRaisesRegex(ValueError, "manager-api") as caught:
            m.inspect(self.old, self.new)
        self.assertNotIn("sensitive", str(caught.exception))
        put(self.old / m.CONFIG, b"manager-api: {}")
        put(self.old / m.APP_CONFIG, API.replace(b"127.0.0.1", b"remote"))
        with self.assertRaisesRegex(ValueError, "application-dev.yml"):
            m.inspect(self.old, self.new)

    def test_database_without_scripts_or_marker(self):
        (self.old / "scripts/main.py").unlink()
        put(self.new / m.MYSQL / "bin/mysqld.exe")
        put(self.old / m.DB / "mysql.ibd")
        put(self.old / m.DB / "ibdata1")
        put(self.old / m.INI, b"[mysqld]\ndatadir=D:/external")
        with self.assertRaisesRegex(ValueError, "datadir|自定义"):
            m.inspect(self.old, self.new)
        put(self.old / m.INI, b"[mysqld]\ndatadir=D:/legacy/data/mysql")
        put(self.old / m.APP_CONFIG, API.replace(b"test-password", b""))
        with self.assertRaisesRegex(ValueError, "密码"):
            m.inspect(self.old, self.new)
        put(self.old / m.APP_CONFIG, API)
        plan = m.inspect(self.old, self.new)
        self.assertTrue(plan.database)
        m.migrate(plan)
        self.assertTrue((self.new / m.MARKER).exists())

    def test_full_copy(self):
        put(self.old / m.INI, b"[mysqld]\r\ndatadir=D:/legacy/data/mysql\r\nport=3306\r\n")
        put(self.new / m.MYSQL / "bin/mysqld.exe")
        for path in (m.MARKER, m.CREDENTIALS, m.SECRET_MARK, m.DB / "mysql.ibd",
                     m.DB / "ibdata1", Path("data/dump.rdb")):
            put(self.old / path)
        put(self.new / m.DB / "prior")
        backup = m.migrate(m.inspect(self.old, self.new))
        for path in (m.CONFIG, m.APP_CONFIG, m.MARKER, m.CREDENTIALS, m.SECRET_MARK,
                     m.DB / "ibdata1", Path("data/dump.rdb")):
            self.assertEqual((self.new / path).read_bytes(), (self.old / path).read_bytes())
        self.assertIn((self.new / m.DB).as_posix(), (self.new / m.INI).read_text())
        self.assertTrue((backup / m.DB / "prior").exists())
        self.assertEqual((backup / m.CONFIG).read_bytes(), b"current")

    def test_invalid_source_and_incomplete_database(self):
        for source in [self.new, self.old.parent, self.old / "scripts"]:
            with self.assertRaises(ValueError):
                m.inspect(source, self.new)
        put(self.old / m.MARKER)
        with self.assertRaises(ValueError):
            m.inspect(self.old, self.new)

    def test_local_legacy_archives(self):
        for folder, entry in (("archive", "archive/scripts/main.py"), ("backup", "scripts/main.py")):
            source = self.new / folder / "legacy-example"
            put(source / entry)
            put(source / m.APP_CONFIG, API)
            put(source / m.CONFIG, b"manager-api: {}")
            backup = m.migrate(m.inspect(source, self.new))
            self.assertEqual(backup.parent, self.new / "archive")
            self.assertTrue((source / m.CONFIG).exists())
            self.assertEqual((self.new / m.CONFIG).read_bytes(), b"manager-api: {}")
        with self.assertRaises(ValueError):
            m.inspect(self.new / "archive", self.new)

    def test_offline(self):
        from types import SimpleNamespace
        m.psutil.process_iter.return_value = [SimpleNamespace(info={"name": "mysqld.exe"})]
        with self.assertRaises(RuntimeError):
            m.migrate(m.inspect(self.old, self.new))
        self.assertFalse((self.new / m.WELCOME).exists())

    def test_rollback(self):
        original = Path.rename
        def fail(path, dest):
            if dest == self.new / m.APP_CONFIG and ".migration-" in str(path):
                raise PermissionError()
            return original(path, dest)
        with patch.object(Path, "rename", fail), self.assertRaises(PermissionError):
            m.migrate(m.inspect(self.old, self.new))
        self.assertEqual((self.new / m.CONFIG).read_bytes(), b"current")
        self.assertEqual((self.new / m.APP_CONFIG).read_bytes(), b"current")
        self.assertFalse((self.new / m.WELCOME).exists())

    def test_dialog(self):
        app = QApplication.instance() or QApplication([])
        parent = QWidget()
        parent.resize(900, 650)
        parent.show()
        self.addCleanup(parent.close)
        with patch("app.ui.migration.ROOT", self.new), patch(
                "app.ui.migration.QFileDialog.getExistingDirectory", return_value=str(self.old)):
            dialog = MigrationDialog(parent, True)
            dialog.show()
            self.assertFalse(dialog.yesButton.isEnabled())
            dialog.choose.click()
            self.assertIn("仅导入配置", dialog.detail.text())
            dialog.yesButton.click()
            for _ in range(500):
                time.sleep(0.02)
                app.processEvents()
                if not dialog.busy:
                    break
            self.assertTrue(dialog.done_import, dialog.detail.text())
            self.assertTrue((self.new / m.WELCOME).exists())
            self.assertTrue((self.new / m.SECRET_MARK).exists())
            self.assertFalse((self.new / m.MARKER).exists())
            dialog.yesButton.click()
            QTest.qWait(250)
            self.assertFalse(dialog.isVisible())
            app.processEvents()
