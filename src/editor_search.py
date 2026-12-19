"""Find and replace literal text in the Markdown editor."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QCheckBox, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextEdit,
    QToolButton, QVBoxLayout, QWidget,
)


class SearchBar(QWidget):
    def __init__(self, edit):
        super().__init__()
        self.edit = edit
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 4, 6, 4)
        find_row = QHBoxLayout()
        layout.addLayout(find_row)
        self.query = QLineEdit(placeholderText="Найти в Markdown")
        self.query.setAccessibleName("Текст для поиска")
        self.query.textEdited.connect(self.search_from_cursor)
        self.query.returnPressed.connect(self.navigate)
        QShortcut(QKeySequence("Escape"), self, self.close_bar)
        QShortcut(QKeySequence("Shift+Return"), self.query, self.previous,
                  context=Qt.ShortcutContext.WidgetShortcut)
        QShortcut(QKeySequence("Shift+Enter"), self.query, self.previous,
                  context=Qt.ShortcutContext.WidgetShortcut)
        find_row.addWidget(self.query, 1)
        for label, hint, action in [
            ("↑", "Предыдущее совпадение (Shift+F3)", self.previous),
            ("↓", "Следующее совпадение (F3)", self.navigate),
            ("×", "Закрыть поиск (Esc)", self.close_bar),
        ]:
            button = QToolButton(text=label, toolTip=hint, accessibleName=hint)
            button.clicked.connect(action)
            find_row.addWidget(button)
        options = QHBoxLayout()
        layout.addLayout(options)
        self.match_case = QCheckBox("Учитывать регистр")
        self.match_case.toggled.connect(self.search_from_cursor)
        options.addWidget(self.match_case)
        self.status = QLabel()
        options.addWidget(self.status, 1)

        self.replacement_row = QWidget()
        layout.addWidget(self.replacement_row)
        replace_row = QHBoxLayout(self.replacement_row)
        replace_row.setContentsMargins(0, 0, 0, 0)
        self.replacement = QLineEdit(placeholderText="Заменить на")
        self.replacement.setAccessibleName("Новый текст")
        self.replacement.returnPressed.connect(self.replace_one)
        replace_row.addWidget(self.replacement, 1)
        replace_row.addWidget(QPushButton("Заменить", clicked=self.replace_one))
        replace_row.addWidget(QPushButton("Заменить всё", clicked=self.replace_all))
        self.edit.selectionChanged.connect(self.update_highlight)
        self.edit.textChanged.connect(self.update_highlight)
        self.hide()

    def open_find(self):
        self.open_bar(False)

    def open_replace(self):
        self.open_bar(True)

    def open_bar(self, replace):
        selected = self.edit.textCursor().selectedText()
        if self.edit.hasFocus() and selected and "\u2029" not in selected and "\u2028" not in selected:
            self.query.setText(selected)
        self.replacement_row.setVisible(replace)
        self.show()
        self.query.setFocus()
        self.query.selectAll()
        self.search_from_cursor()

    def close_bar(self):
        self.hide()
        self.edit.setExtraSelections([])
        self.edit.setFocus()

    def flags(self, backward=False):
        result = QTextDocument.FindFlag(0)
        if backward:
            result |= QTextDocument.FindFlag.FindBackward
        if self.match_case.isChecked():
            result |= QTextDocument.FindFlag.FindCaseSensitively
        return result

    def find(self, start, backward=False):
        doc = self.edit.document()
        flags = self.flags(backward)
        match = doc.find(self.query.text(), start, flags)
        if match.isNull():
            boundary = doc.characterCount() - 1 if backward else 0
            match = doc.find(self.query.text(), boundary, flags)
        return match

    def current_match(self):
        cursor = self.edit.textCursor()
        if not cursor.hasSelection() or not self.query.text():
            return False
        match = self.edit.document().find(self.query.text(), cursor.selectionStart(), self.flags())
        return (not match.isNull() and match.selectionStart() == cursor.selectionStart()
                and match.selectionEnd() == cursor.selectionEnd())

    def update_highlight(self):
        selections = []
        if not self.isHidden() and self.current_match():
            selection = QTextEdit.ExtraSelection()
            selection.cursor = self.edit.textCursor()
            selection.format.setBackground(self.edit.palette().highlight())
            selection.format.setForeground(self.edit.palette().highlightedText())
            selections.append(selection)
        self.edit.setExtraSelections(selections)

    def use_match(self, match):
        if match.isNull():
            self.status.setText("Совпадений нет")
            self.update_highlight()
            return
        self.edit.setTextCursor(match)
        self.edit.ensureCursorVisible()
        self.status.clear()
        self.update_highlight()

    def search_from_cursor(self):
        if self.query.text():
            self.use_match(self.find(self.edit.textCursor().selectionStart()))
        else:
            self.status.clear()
            self.update_highlight()

    def navigate(self):
        self.move_match(False)

    def previous(self):
        self.move_match(True)

    def move_match(self, backward):
        if not self.query.text():
            self.open_find()
            return
        cursor = self.edit.textCursor()
        start = cursor.selectionStart() if backward else cursor.selectionEnd()
        self.use_match(self.find(start, backward))

    def replace_one(self):
        if not self.query.text():
            return
        if not self.current_match():
            self.search_from_cursor()
        if not self.current_match():
            return
        cursor = self.edit.textCursor()
        cursor.insertText(self.replacement.text())
        self.edit.setTextCursor(cursor)
        self.navigate()

    def replace_all(self):
        query = self.query.text()
        if not query:
            return
        doc = self.edit.document()
        flags = self.flags()
        matches = []
        start = 0
        while True:
            match = doc.find(query, start, flags)
            if match.isNull():
                break
            matches.append((match.selectionStart(), match.selectionEnd()))
            start = match.selectionEnd()
        if not matches:
            self.status.setText("Совпадений нет")
            return
        replacement = self.replacement.text()
        cursor = QTextCursor(doc)
        cursor.beginEditBlock()
        for start, end in reversed(matches):
            cursor.setPosition(start)
            cursor.setPosition(end, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(replacement)
        cursor.endEditBlock()
        self.status.setText(f"Заменено: {len(matches)}")
