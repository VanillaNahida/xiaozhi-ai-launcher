"""Native Windows smoke test. Run with runtime\conda_env\python.exe -m tests.smoke_window."""

import subprocess
from unittest.mock import patch

from PySide6.QtCore import QSettings
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from qfluentwidgets import Theme, setTheme, setThemeColor, setFontFamilies
from app.ui.fonts import UI, load_fonts

from app.instance import SingleInstance
from app.services.commands import ROOT
from app.ui.window import Window


def run():
    app = QApplication([])
    load_fonts(app)
    setFontFamilies([UI], save=False)
    app.setApplicationName("XiaozhiSmoke")
    instance = SingleInstance("Xiaozhi.TestInstance")
    assert instance.acquire()
    with patch.object(QSettings, "value", lambda self, key, default=None, **kw: default):
        setTheme(Theme.LIGHT)
        setThemeColor("#007F86")
        window = Window()
    instance.activate.connect(window.restore)
    preview = ROOT / ".preview"
    preview.mkdir(exist_ok=True)
    window.show()
    QTest.qWait(500)
    for icon in (window.windowIcon(), window.tray.icon()):
        assert not icon.pixmap(32, 32).isNull()
        assert {16, 32, 48, 256} <= {size.width() for size in icon.availableSizes()}
    window.grab().save(str(preview / "home.png"))
    assert not window.home.banner.logo.isNull()
    window.menu.adjustSize()
    window.menu.grab().save(str(preview / "tray-menu.png"))
    window.terminal.open_tab("小智 AI")
    assert not window.terminal.tabs.tabIcon(0).isNull()
    window.close()
    QTest.qWait(150)
    assert not window.isVisible() or window.isMinimized()
    other = subprocess.Popen([str(ROOT / "runtime/conda_env/pythonw.exe"), "-c",
        "from PySide6.QtCore import QCoreApplication; from app.instance import SingleInstance; "
        "app=QCoreApplication([]);app.setApplicationName('XiaozhiSmoke');"
        "raise SystemExit(int(SingleInstance('Xiaozhi.TestInstance').acquire()))"], cwd=ROOT)
    assert other.wait(timeout=10) == 0
    QTest.qWait(300)
    assert window.isVisible() and not window.isMinimized()
    try:
        exercise(window, preview)
    finally:
        window.stop_all()
        for _ in range(60):
            if not window.jobs.active:
                break
            QTest.qWait(100)
        assert not window.jobs.active
        window.quit_app()
    print("Window smoke PASS")


def exercise(window, preview):
    window.switchTo(window.terminal)
    from app.services.commands import Command
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QInputMethodEvent
    command = Command(ROOT, ROOT / "runtime/conda_env/python.exe",
                      ("-u", "-c", "print('收到' + input()); input()"))
    window.jobs.start("输入测试", (command,))
    QTest.qWait(500)
    log = window.terminal.sessions["输入测试"].log
    event = QInputMethodEvent()
    event.setCommitString("你好小智")
    QApplication.sendEvent(log, event)
    QTest.keyClick(log, Qt.Key_Return)
    QTest.qWait(400)
    assert "收到你好小智" in log.toPlainText(), repr(log.toPlainText())
    for page in [window.terminal, window.tools, window.settings]:
        window.switchTo(page)
        QTest.qWait(400)
        window.grab().save(str(preview / (page.objectName() + ".png")))


if __name__ == "__main__":
    run()
