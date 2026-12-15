import io
import os
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from app.services import maintenance
from app.ui.server_update import ServerUpdate


class ServerUpdateTests(unittest.TestCase):
    def setUp(self):
        self.app = QApplication.instance() or QApplication([])
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.dialog = ServerUpdate(self.root)
        self.addCleanup(self.dialog.deleteLater)
        self.server = self.root / "src/main/xiaozhi-server"
        self.server.mkdir(parents=True)
        (self.server / "app.py").write_bytes(b"old")
        (self.server / "config.yaml").write_bytes(b"personal")

    def exercise(self, bad=False, cancel=False):
        response = io.BytesIO()
        if not bad:
            with zipfile.ZipFile(response, "w") as archive:
                for name in ("app.py", "requirements.txt", "config.yaml"):
                    archive.writestr("repo/main/xiaozhi-server/" + name, b"new")
        response.headers = {"Content-Length": str(response.tell())}
        response.seek(0)
        dialog = self.dialog
        if cancel:
            dialog.reject()
        with patch.object(maintenance, "urlopen", return_value=response), patch.object(
                maintenance, "install_deps") as deps:
            QTimer.singleShot(0, dialog.worker.start)
            dialog.finished_download.connect(lambda _: dialog.accept())
            dialog.exec()
            dialog.worker.join(3)
            self.assertFalse(dialog.worker.is_alive())
            self.assertEqual(deps.called, not (bad or cancel))
        self.assertFalse(list(self.root.glob(".server-update-*")))
        self.assertEqual((self.server / "config.yaml").read_bytes(), b"personal")

    def test_success(self):
        self.exercise()
        self.assertEqual(self.dialog.bar.value(), 100)
        self.assertEqual(self.dialog.completed, 2)
        self.assertEqual((self.server / "app.py").read_bytes(), b"new")
        self.assertEqual(next((self.root / "backup").rglob("app.py")).read_bytes(), b"old")

    def test_cancel(self):
        self.exercise(cancel=True)
        self.assertEqual((self.server / "app.py").read_bytes(), b"old")

    def test_invalid_zip(self):
        self.exercise(bad=True)
        self.assertEqual(self.dialog.phase.text(), "更新失败")
        self.assertEqual((self.server / "app.py").read_bytes(), b"old")
