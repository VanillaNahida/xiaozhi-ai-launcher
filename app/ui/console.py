"""Line-oriented process terminal with an editable tail and streaming ANSI output."""

import re

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QApplication, QPlainTextEdit

_CONTROL = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\].*?(?:\x07|\x1b\\)|[^\[\]])|\r\n|[\r\b\x1b]", re.S)
_BASE = "#0c0c0c #cd3131 #13a10e #c19c00 #387bed #bc3fbc #3a96dd #cccccc " \
        "#767676 #f14c4c #23d18b #f5f543 #609fff #d670d6 #29b8db #ffffff"


def indexed(n):
    if n < 16:
        return QColor(_BASE.split()[n])
    if n < 232:
        levels = (0, 95, 135, 175, 215, 255)
        return QColor(*(levels[(n - 16) // d % 6] for d in (36, 6, 1)))
    return QColor(*([8 + 10 * (n - 232)] * 3))


class Console(QPlainTextEdit):
    submitted = Signal(str)

    def __init__(self):
        super().__init__()
        self.setReadOnly(True)
        self.setUndoRedoEnabled(False)
        self.setAcceptDrops(False)
        self.setContextMenuPolicy(Qt.NoContextMenu)
        self.setMaximumBlockCount(5000)
        self.history = []
        self.clear()

    def clear(self):
        super().clear()
        self.tail = self.textCursor()
        self.tail.setKeepPositionOnInsert(True)
        self.pending = ""
        self.style = QTextCharFormat()
        self.index = len(self.history)

    def draft(self):
        cursor = QTextCursor(self.tail)
        cursor.clearSelection()
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        return cursor.selectedText()

    def replace_input(self, text):
        cursor = QTextCursor(self.tail)
        cursor.clearSelection()
        cursor.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        cursor.removeSelectedText()
        cursor.setKeepPositionOnInsert(False)
        cursor.insertText(text, QTextCharFormat())
        self.setTextCursor(cursor)

    def reset_input(self):
        self.replace_input("")
        self.history.clear()
        self.index = 0
        self.pending = ""
        self.style = QTextCharFormat()

    def editable_cursor(self):
        cursor = self.textCursor()
        if cursor.selectionStart() < self.tail.position():
            cursor.movePosition(QTextCursor.End)
        return cursor

    def insert(self, text):
        cursor = self.editable_cursor()
        cursor.insertText(" ".join(text.splitlines()), QTextCharFormat())
        self.setTextCursor(cursor)
        self.ensureCursorVisible()

    def inputMethodEvent(self, event):
        if not self.isReadOnly():
            self.setTextCursor(self.editable_cursor())
            if event.commitString():
                self.insert(event.commitString())
            else:
                super().inputMethodEvent(event)

    def keyPressEvent(self, event):
        if self.isReadOnly() or event.matches(QKeySequence.Copy) or event.matches(QKeySequence.SelectAll):
            return super().keyPressEvent(event)
        key = event.key()
        if event.matches(QKeySequence.Paste):
            self.insert(QApplication.clipboard().text())
        elif key in (Qt.Key_Return, Qt.Key_Enter):
            text = self.draft()
            if text and self.history[-1:] != [text]:
                self.history.append(text)
                self.history = self.history[-100:]
            self.index = len(self.history)
            self.replace_input("")
            self.output(text + "\n")
            self.submitted.emit(text)
        elif key in (Qt.Key_Up, Qt.Key_Down):
            if self.index == len(self.history):
                self.saved = self.draft()
            self.index = max(0, min(len(self.history), self.index + (-1 if key == Qt.Key_Up else 1)))
            self.replace_input((self.history + [self.saved])[self.index])
        elif key in (Qt.Key_Backspace, Qt.Key_Delete, Qt.Key_Home, Qt.Key_End, Qt.Key_Left, Qt.Key_Right):
            c = self.editable_cursor()
            start = self.tail.position()
            if key in (Qt.Key_Backspace, Qt.Key_Delete):
                if c.hasSelection():
                    c.removeSelectedText()
                elif key == Qt.Key_Delete:
                    c.deleteChar()
                elif c.position() > start:
                    c.deletePreviousChar()
            else:
                mode = QTextCursor.KeepAnchor if event.modifiers() & Qt.ShiftModifier else QTextCursor.MoveAnchor
                if key == Qt.Key_Home:
                    c.setPosition(start, mode)
                elif key == Qt.Key_End:
                    c.movePosition(QTextCursor.End, mode)
                elif key == Qt.Key_Right or c.position() > start:
                    c.movePosition(QTextCursor.NextCharacter if key == Qt.Key_Right else QTextCursor.PreviousCharacter, mode)
            self.setTextCursor(c)
        elif event.text() and event.text()[0] >= " ":
            self.insert(event.text())
        elif key in (Qt.Key_PageUp, Qt.Key_PageDown):
            super().keyPressEvent(event)

    def sgr(self, params):
        if not re.fullmatch(r"[0-9;]*", params):
            return
        codes = iter(int(x or 0) if len(x) <= 3 else 999 for x in params.split(";"))
        for n in codes:
            if n == 0:
                self.style = QTextCharFormat()
            elif n in (1, 22):
                self.style.setFontWeight(QFont.Bold if n == 1 else QFont.Normal)
            elif n in (3, 23):
                self.style.setFontItalic(n == 3)
            elif n in (4, 24):
                self.style.setFontUnderline(n == 4)
            elif n == 39:
                self.style.clearForeground()
            elif n == 49:
                self.style.clearBackground()
            elif n in (38, 48):
                mode = next(codes, None)
                if mode not in (2, 5):
                    return
                values = [next(codes, 999) for _ in range(3 if mode == 2 else 1)]
                if max(values) <= 255:
                    color = QColor(*values) if mode == 2 else indexed(values[0])
                    (self.style.setForeground if n == 38 else self.style.setBackground)(color)
            elif n // 10 in (3, 4, 9, 10) and n % 10 < 8:
                color = indexed(n % 10 + (8 if n >= 90 else 0))
                (self.style.setForeground if n // 10 in (3, 9) else self.style.setBackground)(color)

    def output(self, text):
        bar = self.verticalScrollBar()
        follow = bar.maximum() - bar.value() <= 1
        cursor = QTextCursor(self.tail)
        cursor.clearSelection()
        cursor.setKeepPositionOnInsert(False)
        text, self.pending = self.pending + text, ""
        pos = 0
        cursor.beginEditBlock()
        for m in _CONTROL.finditer(text):
            if m.start() > pos:
                cursor.insertText(text[pos:m.start()], self.style)
            token = m.group()
            pos = m.end()
            if token == "\x1b" or (token == "\r" and pos == len(text)):
                self.pending = text[m.start():][:2048]
                pos = len(text)
                break
            if token == "\r\n":
                cursor.insertText("\n", self.style)
            elif token in ("\r", "\x1b[2K", "\x1b[2J"):
                cursor.movePosition(QTextCursor.Start if token.endswith("J") else QTextCursor.StartOfBlock,
                                    QTextCursor.KeepAnchor)
                cursor.removeSelectedText()
            elif token == "\b" and cursor.positionInBlock():
                cursor.deletePreviousChar()
            elif token.startswith("\x1b[") and token.endswith("m"):
                self.sgr(token[2:-1])
        if pos < len(text):
            cursor.insertText(text[pos:], self.style)
        cursor.endEditBlock()
        self.tail.setPosition(cursor.position())
        if follow:
            bar.setValue(bar.maximum())


