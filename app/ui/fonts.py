"""Application-local fonts for the desktop and standalone setup dialogs."""

from pathlib import Path

from PySide6.QtGui import QFont, QFontDatabase

DIRECTORY = Path(__file__).resolve().parents[1] / "assets/fonts"
UI = "MiSans"
MONO = "JetBrains Mono"


def load_fonts(app):
    for path in sorted(DIRECTORY.glob("*.ttf")):
        if QFontDatabase.addApplicationFont(str(path)) < 0:
            raise RuntimeError(f"字体加载失败：{path.name}")
    font = app.font()
    font.setFamilies([UI])
    app.setFont(font)


def terminal_font(size=12):
    font = QFont()
    font.setFamilies([MONO, UI])
    font.setPixelSize(size)
    return font
