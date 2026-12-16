"""Check the management frontend workflow without network or a real Node install."""

import hashlib
import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from app.services import web
from app.services.commands import WEB, services, web_command


class WebTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent, prefix="web test ")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.project = self.root / "src/main/manager-web"
        self.modules = self.project / "node_modules"
        self.node = self.root / "runtime" / web.NODE_DIR
        self.write(self.project / "package.json")
        self.write(self.project / ".env", b"local config")
        for name in ("node.exe", "npm.cmd", web.NPM_CLI, "node_modules/npm/bin/npm-prefix.js"):
            self.write(self.node / name)
        process = patch.object(web.subprocess, "run", side_effect=self.process)
        self.called = process.start()
        self.addCleanup(process.stop)
        network = patch.object(web, "urlopen", side_effect=AssertionError("unexpected download"))
        self.download = network.start()
        self.addCleanup(network.stop)

    @staticmethod
    def write(path, content=b""):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)

    def process(self, args, **kwargs):
        if args[2] == "--version":
            return subprocess.CompletedProcess(args, 0, b"11.6.1")
        self.assertEqual(args[:2], [self.node / "node.exe", self.node / web.NPM_CLI])
        self.assertEqual(kwargs["cwd"], self.project)
        self.assertTrue(kwargs["check"])
        if args[2] == "install":
            self.write(self.modules / ".bin/vue-cli-service.cmd")
            self.write(self.modules / "@vue/cli-service/bin/vue-cli-service.js")

    def actions(self):
        return [call.args[0][2] for call in self.called.call_args_list]

    def test_serve_installs_every_time_even_when_vue_is_present(self):
        self.assertEqual(services(self.root)[WEB].args[-1], "serve")
        for _ in range(2):
            web.run(self.root, repair=False)
        self.assertEqual(self.actions(), ["--version", "install", "run"] * 2)
        self.assertEqual(self.called.call_args.args[0][-2:], ["run", "serve"])

    def test_missing_npm_is_recoverable_before_startup(self):
        (self.node / web.NPM_CLI).unlink()
        self.write(self.node / "node_modules/other/index.js", b"unrelated")
        self.write(self.root / "runtime/conda_env/python.exe")
        self.write(self.root / "app/services/web.py")
        self.assertFalse(services(self.root)[WEB].missing())
        data = io.BytesIO()
        with ZipFile(data, "w") as archive:
            for name in ("node.exe", "npm.cmd", web.NPM_CLI, "node_modules/npm/bin/npm-prefix.js"):
                archive.writestr(f"{web.NODE_PACKAGE}/{name}", b"restored")
        data.seek(0)
        self.download.side_effect = [TimeoutError(), data]
        with patch.object(web, "NODE_SHA256", hashlib.sha256(data.getvalue()).hexdigest()):
            web.run(self.root, repair=False)
        self.assertEqual((self.node / web.NPM_CLI).read_bytes(), b"restored")
        self.assertEqual((self.node / "node_modules/other/index.js").read_bytes(), b"unrelated")
        self.assertEqual(self.actions()[-2:], ["install", "run"])

    def test_corrupt_download_does_not_replace_runtime_or_install(self):
        (self.node / web.NPM_CLI).unlink()
        self.download.side_effect = [io.BytesIO(b"bad"), io.BytesIO(b"bad")]
        with self.assertRaisesRegex(ValueError, "校验失败"):
            web.run(self.root, repair=True)
        self.assertEqual((self.node / "node.exe").read_bytes(), b"")
        self.called.assert_not_called()

    def test_repair_replaces_modules_only_and_does_not_launch(self):
        self.assertEqual(web_command(self.root, repair=True).args[-1], "repair")
        self.write(self.modules / "damaged")
        web.run(self.root, repair=True)
        self.assertEqual(self.actions(), ["--version", "install"])
        self.assertFalse((self.modules / "damaged").exists())
        self.assertEqual((self.project / ".env").read_bytes(), b"local config")
        self.assertFalse(list(self.root.glob(".maintenance-*")))

    def test_failed_install_stops_startup_and_repair_restores_old_modules(self):
        self.write(self.modules / "original", b"keep")

        def fail(args, **kwargs):
            if args[2] == "install":
                self.write(self.modules / "partial")
                raise subprocess.CalledProcessError(1, args)
            return self.process(args, **kwargs)

        self.called.side_effect = fail
        for repair in (True, False):
            with self.assertRaises(subprocess.CalledProcessError):
                web.run(self.root, repair=repair)
            self.assertEqual((self.modules / "original").read_bytes(), b"keep")
            if repair:
                self.assertFalse((self.modules / "partial").exists())
        self.assertNotIn("run", self.actions())
