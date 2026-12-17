"""Offline tag, archive, rollback and real Windows updater-process tests."""

from io import BytesIO
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
import zipfile

import updates
from updates import install, replacer, sources


def archive(prefix="", **overrides):
    files = {
        "main.py": "print('new')",
        "VERSION": "0.10.2",
        "requirements.txt": "test",
        "Start.bat": "@echo off",
        "app/__init__.py": "",
        "updates/__init__.py": "",
        "updates/replacer.py": "# candidate",
        "scripts/init_config_pyside6.py": "# wizard",
        "scripts/mysql_config_tool.py": "# mysql",
        "scripts/requirements.txt": "# deps",
        "docs/tools.md": "docs",
        "LICENSE": "MIT",
        "CHANGELOG.md": "notes",
        "data/user.txt": "never install this",
        "runtime/VERSION": "untouched",
        "src/service.py": "untouched",
        "scripts/maintenance.py": "untouched",
        **overrides,
    }
    buf = BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, content in files.items():
            if content is not None:
                z.writestr(prefix + name, content)
    return buf.getvalue()


def git_response(*tags):
    refs = "".join(f"003f{'a' * 40} refs/tags/{tag}\n" for tag in tags)
    return BytesIO(f"001e# service=git-upload-pack\n0000{refs}0000".encode())


class TagTests(unittest.TestCase):
    def test_release_notes_and_fallback(self):
        update = updates.Update("CNB", "v0.10.2")
        responses = [OSError(), BytesIO(b'{"body":"Release notes"}')]
        with patch.object(sources, "_open", side_effect=responses):
            self.assertEqual(sources.notes(update), "Release notes")
        with patch.object(sources, "_open", side_effect=OSError()):
            self.assertIn("暂无", sources.notes(update))

    def test_download_progress(self):
        response = BytesIO(b"zip")
        response.headers = {"Content-Length": "3"}
        events = []
        with tempfile.TemporaryDirectory() as tmp, patch.object(sources, "_open", return_value=response):
            sources.download(updates.Update("CNB", "v0.10.2"), Path(tmp) / "test.zip",
                             lambda *args: events.append(args))
        self.assertEqual(events[-1][:2], (3, 3))
        self.assertGreater(events[-1][2], 0)

    def test_cnb_default_numeric_order_and_github_url(self):
        raw = git_response("v0.10.2", "v0.9.3", "v1.0.0-rc.1", "v0.10.2^{}")
        with patch.object(sources, "_open", return_value=raw) as request, patch.object(sources, "VERSION", "0.9.9"):
            update = updates.check()
        self.assertEqual(update.tag, "v0.10.2")
        self.assertEqual(update.version, "0.10.2")
        request.assert_called_once_with(f"https://cnb.cool/{updates.REPO}.git/info/refs?service=git-upload-pack")
        self.assertEqual(update.url, f"https://cnb.cool/{updates.REPO}/-/git/archive/refs/tags/v0.10.2.zip")
        with patch.object(sources, "_open", return_value=git_response("9.1.2")):
            update = updates.check("GitHub")
        self.assertEqual(update.url, f"https://github.com/{updates.REPO}/archive/refs/tags/9.1.2.zip")

    def test_ignore_old_equal_and_reject_invalid(self):
        with patch.object(sources, "_open", return_value=git_response("v0.0.0", updates.VERSION)):
            self.assertIsNone(updates.check())
        for raw in (BytesIO(b"login"), git_response("invalid")):
            with patch.object(sources, "_open", return_value=raw), self.assertRaises(ValueError):
                updates.check()

    def test_manual_package_update_uses_main_branch_of_selected_source(self):
        self.assertEqual(
            updates.Branch("CNB").url,
            f"https://cnb.cool/{updates.REPO}/-/git/archive/refs/heads/main.zip")
        self.assertEqual(
            updates.Branch("GitHub", "main").url,
            f"https://github.com/{updates.REPO}/archive/refs/heads/main.zip")


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        root_patch = patch.object(install, "ROOT", self.root)
        root_patch.start()
        self.addCleanup(root_patch.stop)
        self.pythonw = self.root / replacer.PYTHONW
        self.pythonw.parent.mkdir(parents=True)
        self.pythonw.touch()
        for name in replacer.TARGETS:
            file = self.root / name
            if name in ("app", "updates"):
                file.mkdir()
                file = file / "old.txt"
            file.write_text("old")
        (self.root / "data").mkdir()
        (self.root / "data/user.txt").write_text("mine")

    def prepare(self, data):
        response = BytesIO(data)
        response.headers = {"Content-Length": str(len(data))}
        with patch.object(sources, "_open", return_value=response):
            return updates.prepare(updates.Update("CNB", "v0.10.2"))

    def prepare_full(self, data, source="CNB"):
        response = BytesIO(data)
        response.headers = {"Content-Length": str(len(data))}
        with patch.object(sources, "_open", return_value=response):
            return install.prepare(updates.Branch(source, "main"), full=True)

    def test_full_package_prepare_stages_whole_repo_and_skips_local_data(self):
        stage = self.prepare_full(archive(**{"scripts/maintenance.py": "print('new')"}))
        candidate = stage / "candidate"
        self.assertEqual((candidate / "scripts/maintenance.py").read_text(), "print('new')")
        self.assertEqual((candidate / "docs/tools.md").read_text(), "docs")
        self.assertEqual((candidate / "LICENSE").read_text(), "MIT")
        for protected in ("data", "runtime", "src"):
            self.assertFalse((candidate / protected).exists())
        with patch.object(replacer, "_start"), patch.object(replacer, "_verify_startup"):
            replacer.replace(stage, full=True)
        self.assertEqual((self.root / "scripts/maintenance.py").read_text(), "print('new')")
        self.assertEqual((self.root / "docs/tools.md").read_text(), "docs")
        self.assertEqual((self.root / "LICENSE").read_text(), "MIT")
        self.assertTrue((self.root / "scripts/init_config_pyside6.py").exists())
        self.assertEqual((self.root / "data/user.txt").read_text(), "mine")
        shutil.rmtree(stage)

    def test_full_package_does_not_compare_branch_version_to_tag(self):
        stage = self.prepare_full(archive(VERSION="9.9.9"))
        self.assertEqual((stage / "candidate/VERSION").read_text(), "9.9.9")
        shutil.rmtree(stage)

    def test_flat_and_wrapped_archives(self):
        for prefix in ("", "xiaozhi-ai-launcher-0.10.2/"):
            stage = self.prepare(archive(prefix))
            self.assertEqual({p.name for p in (stage / "candidate").iterdir()}, set(replacer.TARGETS))
            self.assertEqual((stage / "replacer.py").read_bytes(), install._HELPER.read_bytes())
            self.assertFalse((stage / "source.zip").exists())
            with patch.object(subprocess, "Popen") as spawn:
                updates.launch(stage)
                self.assertEqual(spawn.call_args.args[0], [
                    str(self.pythonw), "-I", "-S", str(stage / "replacer.py"), str(os.getpid())])
            updates.discard(stage)
            self.assertFalse(stage.exists())

    def test_reject_before_replacement(self):
        for changes in ({"VERSION": "0.1.0"}, {"app/../../data/user.txt": "bad"},
                        {"app/NUL.py": ""}, {"main.py": "if !"}, {"Start.bat": None},
                        {"app/x.py": "", "app/X.py": ""}, {"app/x:ads": ""}):
            with self.subTest(changes=changes), self.assertRaises((ValueError, SyntaxError)):
                self.prepare(archive(**changes))
            self.assertFalse(list(self.root.glob(replacer.PREFIX + "*")))
            self.assertEqual((self.root / "data/user.txt").read_text(), "mine")
            self.assertEqual((self.root / "VERSION").read_text(), "old")

    def test_rollback_after_partial_swap(self):
        stage = self.prepare(archive())
        (stage / "candidate/main.py").unlink()
        with patch.object(replacer, "_start") as start, self.assertRaises(FileNotFoundError):
            replacer.replace(stage)
        start.assert_called_once_with(self.root, XIAOZHI_UPDATE_RECOVERED="1")
        self.assertTrue((self.root / "app/old.txt").exists())
        self.assertEqual((self.root / "main.py").read_text(), "old")

    def test_rollback_after_startup_failure(self):
        stage = self.prepare(archive())
        with patch.object(replacer, "_start") as start, self.assertRaises(RuntimeError):
            start.return_value.poll.return_value = 1
            replacer.replace(stage)
        self.assertEqual(start.call_count, 2)
        self.assertEqual((self.root / "VERSION").read_text(), "old")
        self.assertEqual((self.root / "data/user.txt").read_text(), "mine")

    @unittest.skipUnless(os.name == "nt", "Windows process handles")
    def test_visible_updater_waits_before_installing(self):
        home = sources.ROOT / "runtime/conda_env"
        launcher = home / "Lib/venv/scripts/nt/pythonw.exe"
        if not launcher.exists():
            self.skipTest("Requires bundled Windows Python")
        shutil.copyfile(launcher, self.pythonw)
        (self.pythonw.parent / "pyvenv.cfg").write_text(
            f"home = {home}\ninclude-system-site-packages = true\n", encoding="utf8")
        for folder in ("app", "updates"):
            shutil.copytree(sources.ROOT / folder, self.root / folder, dirs_exist_ok=True,
                            ignore=shutil.ignore_patterns("__pycache__"))
        # Only the isolated test copy uses a local download fixture.
        with (self.root / "updates/sources.py").open("a", encoding="utf8") as f:
            f.write("\ndef _open(url):\n    return urlopen((ROOT / 'fixture.zip').as_uri())\n")
        code = "import os, pathlib\npathlib.Path(os.environ['XIAOZHI_UPDATE_STAGE'], 'ready').touch()"
        (self.root / "fixture.zip").write_bytes(archive(**{"main.py": code}))
        signal = self.root / "data" / (".updater-" + "a" * 32)
        log = self.root / "desktop-update.log"
        with subprocess.Popen([sys.executable, "-c", "import sys;sys.stdin.read()"],
                              stdin=subprocess.PIPE) as parent, log.open("ab") as stream:
            helper = subprocess.Popen([str(self.pythonw), "-m", "updates.progress", "CNB",
                                       "v0.10.2", str(parent.pid), signal.name],
                                      cwd=self.root, stdout=stream, stderr=stream)
            try:
                for _ in range(150):
                    if signal.exists() or helper.poll() is not None:
                        break
                    time.sleep(.1)
                self.assertTrue(signal.exists(), log.read_text(errors="replace"))
                # Windows must allow moving the running updater's sources and assets
                # before the parent exits and the download starts.
                for path in ("updates/replacer.py", "updates/progress.py", "app/assets"):
                    file = self.root / path
                    file.rename(file.with_suffix(".moved"))
                self.assertEqual((self.root / "VERSION").read_text(), "old")
                parent.communicate(timeout=10)
                helper.wait(timeout=15)
                self.assertEqual((self.root / "VERSION").read_text(), "0.10.2")
                self.assertEqual((self.root / "data/user.txt").read_text(), "mine")
            finally:
                if helper.poll() is None:
                    helper.terminate()
                    helper.wait()

    @unittest.skipUnless(os.name == "nt", "Windows process handles")
    def test_real_wait_swap_restart_and_cleanup(self):
        # Recreate the embedded Python layout with a small CPython venv launcher.
        home = sources.ROOT / "runtime/conda_env"
        launcher = home / "Lib/venv/scripts/nt/pythonw.exe"
        if not launcher.exists():
            self.skipTest("Requires the one-click package's Windows Python")
        shutil.copyfile(launcher, self.pythonw)
        (self.pythonw.parent / "pyvenv.cfg").write_text(f"home = {home}\n", encoding="utf-8")
        code = "import os, pathlib\npathlib.Path(os.environ['XIAOZHI_UPDATE_STAGE'], 'ready').touch()"
        stage = self.prepare(archive(**{"main.py": code}))
        with subprocess.Popen([sys.executable, "-c", "import sys;sys.stdin.read()"],
                              stdin=subprocess.PIPE) as parent:
            with subprocess.Popen([str(self.pythonw), "-I", "-S", str(stage / "replacer.py"),
                                   str(parent.pid)], cwd=self.root) as helper:
                try:
                    with self.assertRaises(subprocess.TimeoutExpired):
                        helper.wait(timeout=0.5)
                    self.assertEqual((self.root / "VERSION").read_text(), "old")
                finally:
                    parent.communicate(timeout=10)
                result = helper.wait(timeout=20)
                self.assertEqual(result, 0, (self.root / "desktop-update.log").read_text(encoding="utf-8"))
        self.assertFalse(stage.exists())
        self.assertEqual((self.root / "VERSION").read_text(), "0.10.2")
        self.assertEqual((self.root / "data/user.txt").read_text(), "mine")
        self.assertFalse((self.root / "app/old.txt").exists())


if __name__ == "__main__":
    unittest.main()
