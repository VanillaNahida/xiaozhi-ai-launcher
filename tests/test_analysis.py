"""Exercise the local diagnostic handoff without contacting any AI tool."""

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.services.commands import Command, PORTS, ROOT, WEB
from app.services.launcher import Launcher
from app.services.logs import FILES, ServiceLogs
from app.services.processes import Processes
from app.services.tools import SHELL
from app.ui.analysis import AnalysisPage, SKILL


class AnalysisTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="xiaozhi logs ")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.folder = self.root / "logs"

    def read(self, name):
        return (self.folder / name).read_text(encoding="utf8")

    def test_service_streams_survive_terminal_exit(self):
        jobs = Processes(self.root)
        self.assertTrue((self.folder / "launcher.log").exists())
        for name, port in PORTS.items():
            script = f"import sys; print('启动 {port}'); sys.stderr.write('错误 {port}'); sys.exit(2)"
            jobs.start(name, (Command(self.root, Path(sys.executable), ("-u", "-c", script)),))
            for _ in range(300):
                QTest.qWait(50)
                if name not in jobs.active:
                    break
            self.assertNotIn(name, jobs.active)
            log = self.read(FILES[name])
            self.assertIn(f"启动 {port}", log)
            self.assertIn(f"错误 {port}", log)
            self.assertIn("退出码 2", log)
            self.assertIn(f"结束 {name} · 返回码 2", self.read("launcher.log"))
        self.assertEqual(len(list(self.folder.glob("*.log"))), 6)

    def test_preflight_and_missing_command(self):
        jobs = Processes(self.root)
        Launcher(self.root, jobs).begin()
        self.assertIn("缺少运行文件", self.read("launcher.log"))
        jobs.start(WEB, (Command(self.root, self.root / "missing.exe", ()),))
        self.assertIn("missing.exe", self.read(FILES[WEB]))
        self.assertIn("返回码 -1", self.read("launcher.log"))

    def test_redaction_rotation_and_shell_exclusion(self):
        logs = ServiceLogs(self.root)
        logs.output(SHELL, "private shell output\n")
        logs.output(WEB, "\033[3")
        logs.output(WEB, '1mERROR\033[0m {"api_key": "priv')
        logs.output(WEB, 'ate"}\r\nAuthorization: Bearer private\nhttps://user:private@localhost/\n')
        logs.output(WEB, "OPENAI_API_KEY=private\naccess_token=private\n")
        logs.output(WEB, "server.secret=private")
        logs.finished(WEB, 1)
        text = self.read(FILES[WEB])
        self.assertIn("ERROR", text)
        self.assertIn("server.secret=***", text)
        self.assertNotIn("private", text)
        self.assertNotIn("\033", text)
        self.assertEqual(len(list(self.folder.iterdir())), 2)
        with patch("app.services.logs.MAX_BYTES", 1):
            logs.output(WEB, "next attempt\n")
        self.assertEqual(self.read(FILES[WEB] + ".1"), text)
        self.assertIn("next attempt", self.read(FILES[WEB]))

    def test_logging_failure_does_not_break_terminal(self):
        self.folder.touch()
        jobs = Processes(self.root)
        received = []
        jobs.output.connect(lambda _, text: received.append(text))
        jobs.output.emit(WEB, "visible\n")
        self.assertEqual(received, ["visible\n"])
        self.assertTrue(jobs.logs.error)

    def test_clipboard_contains_preview_and_routes_to_bundled_skill(self):
        logs = ServiceLogs(self.root)
        logs.output(WEB, "private service output\n")
        page = AnalysisPage(self.root, logs)
        self.addCleanup(page.deleteLater)
        guide = (ROOT / SKILL).read_text(encoding="utf8")
        with patch("app.ui.analysis.QApplication.clipboard") as clipboard, \
                patch("app.ui.analysis.InfoBar.success"):
            page.copy_path.click()
            clipboard.return_value.setText.assert_called_once_with(str(self.root))
            for index in range(page.scope.count()):
                page.scope.setCurrentIndex(index)
                page.copy.click()
                copied = clipboard.return_value.setText.call_args.args[0]
                self.assertEqual(copied, page.preview.toPlainText())
                self.assertIn(str(self.root), copied)
                self.assertIn(SKILL.as_posix(), copied)
                self.assertIn("logs/launcher.log", copied)
                self.assertNotIn("private service output", copied)
                if index:
                    filename = FILES[page.scope.currentText()]
                    self.assertIn(filename, copied)
                    self.assertIn(filename, guide)
