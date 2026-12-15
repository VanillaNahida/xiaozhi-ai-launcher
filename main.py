"""Desktop entry point for the bundled Windows Python interpreter."""

import os
import sys
from app.ui.branding import app_icon
from PySide6.QtWidgets import QApplication, QMessageBox
from app.instance import SingleInstance


def main():
    installing = bool(os.environ.get("XIAOZHI_UPDATE_STAGE"))
    if sys.platform == "win32":
        from ctypes import windll
        windll.shell32.SetCurrentProcessExplicitAppUserModelID("VanillaNahida.XiaozhiDesktop")
    app = QApplication(sys.argv)
    app.setWindowIcon(app_icon())
    app.setApplicationName("XiaozhiDesktop")
    app.setOrganizationName("VanillaNahida")
    app.setQuitOnLastWindowClosed(False)
    instance = SingleInstance()
    try:
        if not instance.acquire():
            return 0
        from app.ui.fonts import UI, load_fonts
        load_fonts(app)
        from qfluentwidgets import Theme, setTheme, setThemeColor, setFontFamilies
        setFontFamilies([UI], save=False)
        from app.ui.window import Window
        from app.services.commands import ROOT
        (ROOT / "data").mkdir(exist_ok=True)
        setTheme(Theme.AUTO, save=False)
        setThemeColor("#007F86", save=False)
        window = Window()
        instance.activate.connect(window.restore)
        window.show()
        import updates
        updates.confirm_startup()
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, window.welcome)
        return app.exec()
    except Exception as exc:
        import traceback
        traceback.print_exc()
        if not installing:
            QMessageBox.critical(None, "小智 AI 启动失败", str(exc))
        return 1


if __name__ == "__main__":
    sys.exit(main())
