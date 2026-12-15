"""Widget interactions against Qt's event loop without starting real services."""

import os
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTabBar

from app.ui.terminal import TerminalPage
from app.ui.home import HomePage
from app.services.tools import CONFIG, MYSQL_INIT
from types import SimpleNamespace


class TerminalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.page = TerminalPage()
        self.page.resize(750, 470)
        self.page.show()
        self.app.processEvents()
        self.addCleanup(self.page.deleteLater)
        self.addCleanup(self.page.close)

    def test_service_buttons_follow_each_process(self):
        home = HomePage()
        self.addCleanup(home.deleteLater)
        jobs = SimpleNamespace(active={}, stopping=set())
        launcher = SimpleNamespace(phase="", initialized=True)
        for active in [None, *home.rows, None]:
            jobs.active = {active: True} if active else {}
            home.refresh(jobs, launcher)
            for name, (_, _, logs) in home.rows.items():
                self.assertEqual(logs.isEnabled(), name == active)

    def test_successful_background_init_closes_but_failure_stays(self):
        page = self.page
        for code in (0, 1):
            page.open_tab(MYSQL_INIT)
            page.set_running(MYSQL_INIT, True)
            page.open_tab("MySQL")
            page.set_running("MySQL", True)
            page.finish(MYSQL_INIT, code)
            self.assertEqual(MYSQL_INIT in page.sessions, code != 0)
            self.assertIs(page.stack.currentWidget(), page.sessions["MySQL"])

    def test_config_hint_and_enter_after_exit(self):
        page = self.page
        for key in (Qt.Key_Return, Qt.Key_Enter):
            page.open_tab(CONFIG)
            page.set_running(CONFIG, True)
            session = page.sessions[CONFIG]
            self.assertFalse(session.entry.isEnabled())
            self.assertEqual(session.entry.placeholderText(), "请在弹出的窗口中完成密钥配置")
            page.finish(CONFIG, 1)
            self.assertIn("按回车键关闭终端", session.log.toPlainText())
            QTest.keyClick(session.log, key)
            self.assertNotIn(CONFIG, page.sessions)

    def test_success_closes_foreground_and_font_updates(self):
        page = self.page
        page.open_tab("A")
        self.assertEqual(page.sessions["A"].log.font().pixelSize(), 12)
        page.set_font_size(17)
        page.open_tab("B")
        for tab in page.sessions.values():
            self.assertEqual(tab.entry.font().pixelSize(), 17)
            self.assertEqual(tab.log.font().pixelSize(), 17)
        page.finish("B", 0)
        self.assertNotIn("B", page.sessions)

    def test_update_windows(self):
        from updates import Update
        from updates.progress import Progress
        from app.ui.update_dialog import UpdateDialog
        from app.ui.settings import SettingsPage
        update = Update("CNB", "v9.0.0")
        settings = SettingsPage()
        events = []
        settings.ready.connect(lambda: events.append(settings.notes))
        settings.handle(None)
        settings.handle(OSError())
        self.assertFalse(events)
        settings.handle((update, "更新说明内容"))
        self.assertEqual(events, ["更新说明内容"])
        dialog = UpdateDialog(self.page, update, settings.notes)
        self.assertEqual(dialog.yesButton.text(), "立即更新")
        progress = Progress(update, 1)
        progress.show_progress(512, 1024, 1048576)
        self.assertEqual(len(progress.findChildren(type(progress.bar))), 1)
        self.assertEqual(progress.bar.value(), 35)
        self.assertIn("1.00 MiB/s", progress.label.text())
        progress.show_progress(512, 0, 512)
        self.assertIn("KiB/s", progress.label.text())
        progress.verify()
        self.assertEqual(progress.bar.value(), 70)
        progress.populate({"app": ["app/main.py", "app/ui/home.py"], "VERSION": ["VERSION"]})
        progress.show_replacement(1, 2, "app")
        self.assertEqual(progress.count.text(), "2 / 3")
        self.assertEqual(progress.files.topLevelItem(1).text(1), "已替换")
        self.assertEqual(progress.files.topLevelItem(2).text(1), "待替换")
        progress.show_replacement(2, 2, "VERSION")
        self.assertEqual(progress.bar.value(), 98)
        progress.complete(None)
        self.assertEqual(progress.bar.value(), 100)
        settings.deleteLater()
        progress.deleteLater()

    def test_order_and_drafts_survive_reordering(self):
        page = self.page
        page.open_tab("一")
        page.set_running("一", True)
        page.sessions["一"].entry.setText("draft")
        page.open_tab("二")
        page.set_running("二", True)
        page.append_output("一", "background")
        self.assertIs(page.stack.currentWidget(), page.sessions["二"])
        page.tabs.moveTab(1, 0)
        self.app.processEvents()
        self.assertIs(page.stack.currentWidget(), page.sessions["二"])
        QTest.mouseClick(page.tabs, Qt.LeftButton, pos=page.tabs.tabRect(1).center())
        self.assertIs(page.stack.currentWidget(), page.sessions["一"])
        sent = []
        page.inputSubmitted.connect(lambda name, text: sent.append((name, text)))
        QTest.keyClick(page.sessions["一"].entry, Qt.Key_Return)
        self.assertEqual(sent, [("一", "draft")])
        page.open_tab("二")
        self.assertEqual(page.tabs.count(), 2)
        page.sessions["二"].send.click()
        self.assertEqual(sent[-1], ("二", ""))

    def test_overflow_plus_and_middle_click(self):
        page = self.page
        new = []
        page.newRequested.connect(lambda: new.append(True))
        page.add.click()
        self.assertEqual(new, [True])
        for i in range(12):
            page.open_tab(str(i))
        self.app.processEvents()
        self.assertTrue(page.tabs.rect().contains(page.tabs.tabRect(11).center()))
        self.assertTrue(page.rect().contains(page.add.mapTo(page, page.add.rect().center())))
        QTest.mouseClick(page.tabs, Qt.MiddleButton, pos=page.tabs.tabRect(11).center())
        self.assertNotIn("11", page.sessions)
        self.assertIs(page.stack.currentWidget(), page.sessions["10"])

    def test_keyboard_tab_controls(self):
        page = self.page
        page.open_tab("A")
        page.newRequested.connect(lambda: page.open_tab("B"))
        QTest.keyClick(page, Qt.Key_T, Qt.ControlModifier)
        self.assertIs(page.stack.currentWidget(), page.sessions["B"])
        QTest.keyClick(page, Qt.Key_Tab, Qt.ControlModifier)
        self.assertIs(page.stack.currentWidget(), page.sessions["A"])
        QTest.keyClick(page, Qt.Key_Tab, Qt.ControlModifier | Qt.ShiftModifier)
        self.assertIs(page.stack.currentWidget(), page.sessions["B"])
        QTest.keyClick(page, Qt.Key_W, Qt.ControlModifier)
        self.assertNotIn("B", page.sessions)

    def test_running_tab_close_waits_for_process(self):
        page = self.page
        stopped = []
        page.stopRequested.connect(stopped.append)
        page.set_running("MySQL", True)
        page.open_tab("Redis")
        close = page.tabs.tabButton(0, QTabBar.RightSide)
        with patch("app.ui.terminal.MessageBox") as box:
            box.return_value.exec.return_value = False
            close.click()
            self.assertEqual(stopped, [])
            box.return_value.exec.return_value = True
            close.click()
            close.click()
            self.assertEqual(stopped, ["MySQL"])
        self.assertEqual(page.tabs.count(), 2)
        self.assertIs(page.stack.currentWidget(), page.sessions["Redis"])
        page.set_running("MySQL", False)
        self.assertEqual(page.tabs.count(), 1)
        self.assertNotIn("MySQL", page.sessions)
        page.tabs.tabButton(0, QTabBar.RightSide).click()
        self.assertIs(page.stack.currentWidget(), page.empty)
        self.assertFalse(page.stop.isEnabled())

    def test_logs_strip_ansi_and_keep_selection(self):
        page = self.page
        page.append_output("A", "\033[1;3")
        page.append_output("A", "2mOK\033[0m\r")
        page.append_output("A", "\n\033]0;title\007中文\n")
        log = page.sessions["A"].log
        self.assertEqual(log.toPlainText(), "OK\n中文\n")
        log.selectAll()
        page.append_output("A", "more")
        self.assertTrue(log.textCursor().hasSelection())
        page.clear.click()
        self.assertEqual(log.toPlainText(), "")
        page.append_output("A", "line\n" * 6000)
        self.assertEqual(log.blockCount(), 5000)


if __name__ == "__main__":
    unittest.main()
