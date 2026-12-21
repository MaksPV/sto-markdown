"""Bidirectional scrolling between wrapped Markdown and a multipage PDF."""
from bisect import bisect_right
import json

from PySide6.QtCore import QEvent, QTimer, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QCheckBox


def interpolate(x, xs, ys):
    index = bisect_right(xs, x)
    if index == 0:
        return ys[0]
    if index == len(xs):
        return ys[-1]
    left = index - 1
    fraction = (x - xs[left]) / (xs[index] - xs[left])
    return ys[left] + fraction * (ys[index] - ys[left])


class ScrollSync(QCheckBox):
    def __init__(self, editor):
        super().__init__("Синхронизация", editor)
        self.setToolTip("Связать прокрутку Markdown и PDF • двойной щелчок по PDF открывает строку в тексте")
        self.setChecked(True)
        self.editor = editor
        self.source = editor.edit.verticalScrollBar()
        self.preview = editor.view.verticalScrollBar()
        self.active = self.busy = self.restoring = False
        self.follow_cursor = False
        self.saved_fraction = 0
        self.anchors = []
        self.layout_timer = QTimer(self, singleShot=True, interval=35)
        self.layout_timer.timeout.connect(self.layout_changed)
        for widget in (editor.edit, editor.view):
            widget.viewport().installEventFilter(self)
        self.source.valueChanged.connect(self.from_source)
        self.preview.valueChanged.connect(self.from_preview)
        editor.edit.cursorPositionChanged.connect(self.cursor_changed)
        editor.edit.zoomChanged.connect(self.schedule_layout)
        self.toggled.connect(self.toggle)

    def eventFilter(self, obj, event):
        if event.type() == QEvent.Resize:
            self.schedule_layout()
        if (event.type() == QEvent.MouseButtonDblClick and event.button() == Qt.LeftButton
                and obj == self.editor.view.viewport() and self.available()):
            self.go_to_source(event.position().y())
            return True
        return False

    def schedule_layout(self):
        if self.active and self.isChecked():
            self.layout_timer.start(35)

    def go_to_source(self, y):
        page = (self.preview.value() + y) / self.page_height()
        line = int(interpolate(page, self.pages, self.lines))
        edit = self.editor.edit
        doc = edit.document()
        block = doc.findBlockByLineNumber(min(line, doc.lineCount()-1))
        if not block.isValid():
            return
        cursor = QTextCursor(block)
        row = block.layout().lineAt(line - block.firstLineNumber())
        if row.isValid():
            cursor.setPosition(block.position() + row.textStart())
        self.busy = True
        try:
            edit.setTextCursor(cursor)
            edit.centerCursor()
            edit.setFocus()
        finally:
            self.busy = False
        self.follow_cursor = True

    def toggle(self, checked):
        self.follow_cursor = False
        if checked and self.active:
            self.layout_changed()

    def pause(self):
        if self.active:
            self.saved_fraction = self.preview.value() / max(1, self.preview.maximum())
        self.active = False
        self.layout_timer.stop()

    def loaded(self, map_path):
        try:
            self.anchors = json.loads(map_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self.anchors = []
        self.active = self.restoring = True
        self.layout_timer.start(0)

    def layout_changed(self):
        if not self.active:
            return
        restoring, self.restoring = self.restoring, False
        if not self.isChecked():
            if restoring:
                self.preview.setValue(round(self.saved_fraction * self.preview.maximum()))
            return
        self.busy = True
        try:
            doc = self.editor.edit.document()
            layout = doc.documentLayout()
            # QPlainTextEdit otherwise computes wrapped line counts lazily on scroll.
            block = doc.begin()
            while block.isValid():
                layout.ensureBlockLayout(block)
                block = block.next()
            self.lines, self.pages = [0.0], [0.0]
            for line, page in self.anchors:
                block = doc.findBlockByNumber(int(line))
                if block.isValid():
                    visual = block.firstLineNumber() + (line % 1) * block.lineCount()
                    if visual > self.lines[-1] and page > self.pages[-1]:
                        self.lines.append(visual)
                        self.pages.append(page)
            self.lines.append(doc.lineCount())
            self.pages.append(self.editor.pdf.pageCount())
        finally:
            self.busy = False
        if self.follow_cursor:
            self.show_cursor()
        else:
            self.from_source()

    def available(self):
        return self.active and self.isChecked() and not self.busy and not self.layout_timer.isActive()

    def set_position(self, bar, value):
        self.busy = True
        try:
            bar.setValue(round(value))
        finally:
            self.busy = False

    def page_height(self):
        return (self.preview.maximum() + self.editor.view.viewport().height()) / self.pages[-1]

    def show_line(self, line):
        page = interpolate(line, self.lines, self.pages)
        self.set_position(self.preview, page * self.page_height() - self.editor.view.viewport().height()/2)

    def cursor_changed(self):
        if not self.editor.edit.hasFocus() or self.busy:
            return
        self.follow_cursor = True
        if self.available():
            self.show_cursor()

    def show_cursor(self):
        cursor = self.editor.edit.textCursor()
        block = cursor.block()
        self.show_line(block.firstLineNumber() +
                       block.lineCount() * cursor.positionInBlock() / block.length())

    def from_source(self):
        if not self.busy and not self.active:
            self.follow_cursor = False
        if not self.available():
            return
        self.follow_cursor = False
        if self.source.value() == 0:
            self.set_position(self.preview, 0)
        elif self.source.value() == self.source.maximum():
            self.set_position(self.preview, self.preview.maximum())
        else:
            self.show_line(self.source.value() + self.source.pageStep()/2)

    def from_preview(self):
        if not self.available():
            return
        self.follow_cursor = False
        if self.preview.value() == 0:
            self.set_position(self.source, 0)
        elif self.preview.value() == self.preview.maximum():
            self.set_position(self.source, self.source.maximum())
        else:
            page = (self.preview.value() + self.editor.view.viewport().height()/2) / self.page_height()
            line = interpolate(page, self.pages, self.lines)
            self.set_position(self.source, line - self.source.pageStep()/2)
