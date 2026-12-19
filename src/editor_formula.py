"""Edit numbered formulas using the same Markdown and styles as the PDF converter."""

import re

from PySide6.QtCore import QBuffer, QIODevice, QTimer, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QPlainTextEdit, QPushButton, QVBoxLayout,
)

from diagrams import FENCES
from references import KEY

MARKER = re.compile(r"^\{:\s+#eq:(" + KEY + r")\s*\}$")


def formulas(text):
    """Yield the line range, expression and key of each numbered formula."""
    lines = text.split("\n")
    examples = set()
    for block in FENCES.finditer(text):
        start = text.count("\n", 0, block.start())
        examples.update(range(start, start + block.group().count("\n") + 1))
    for index, line in enumerate(lines):
        match = MARKER.fullmatch(line)
        if not match or index in examples:
            continue
        start = index
        while start and lines[start - 1].strip() and start - 1 not in examples:
            start -= 1
        if start < index:
            yield start, index + 1, "\n".join(lines[start:index]), match[1]


def block(expression, key):
    return f"{expression.strip()}\n{{: #eq:{key}}}"


class Formula(QDialog):
    def __init__(self, parent, expression, key, existing, keys):
        super().__init__(parent)
        self.setWindowTitle("Редактор формулы")
        self.resize(690, 445)
        self.keys = keys
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.key = QLineEdit(key)
        self.key.setReadOnly(existing)
        form.addRow("Метка формулы", self.key)
        row = QHBoxLayout()
        layout.addLayout(row)
        for label, slot in [
            ("Дробь", self.fraction),
            ("Нижний индекс", lambda: self.wrap("sub", "i")),
            ("Верхний индекс", lambda: self.wrap("sup", "2")),
            ("Перенос", lambda: self.insert("<br>\n")),
        ]:
            row.addWidget(QPushButton(label, clicked=slot, autoDefault=False))
        symbols = QHBoxLayout()
        layout.addLayout(symbols)
        for symbol in "±×÷≠≤≥≈√∑∫∞αβγΔπ":
            button = QPushButton(symbol, autoDefault=False)
            button.clicked.connect(lambda checked=False, s=symbol: self.insert(s))
            button.setFixedWidth(30)
            symbols.addWidget(button)
        symbols.addStretch()
        self.expression = QPlainTextEdit(expression)
        self.expression.setPlaceholderText("Выражение, например S = a × b")
        layout.addWidget(self.expression, 1)
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.PlainText)
        layout.addWidget(self.message)
        self.document = QPdfDocument(self)
        self.buffer = QBuffer(self)
        self.view = QPdfView()
        self.view.setDocument(self.document)
        self.view.setZoomMode(QPdfView.ZoomMode.FitInView)
        self.view.setPageMode(QPdfView.PageMode.MultiPage)
        self.view.setMinimumHeight(120)
        layout.addWidget(self.view, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.save = buttons.button(QDialogButtonBox.Ok)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.timer = QTimer(self, singleShot=True, interval=250)
        self.timer.timeout.connect(self.refresh)
        self.finished.connect(self.timer.stop)
        self.finished.connect(self.document.close)
        self.expression.textChanged.connect(self.changed)
        self.key.textChanged.connect(self.changed)
        self.refresh()
        self.expression.setFocus()
        if not existing:
            self.expression.selectAll()

    def insert(self, text):
        self.expression.insertPlainText(text)
        self.expression.setFocus()

    def wrap(self, tag, default):
        cursor = self.expression.textCursor()
        selected = cursor.selectedText().replace("\u2029", "\n")
        value = selected or default
        cursor.insertText(f"<{tag}>{value}</{tag}>")
        if not selected:
            cursor.movePosition(QTextCursor.Left, QTextCursor.MoveAnchor, len(tag) + 3)
            cursor.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, len(value))
        self.expression.setTextCursor(cursor)
        self.expression.setFocus()

    def fraction(self):
        dialog = QDialog(self)
        dialog.setWindowTitle("Дробь")
        form = QFormLayout(dialog)
        selected = self.expression.textCursor().selectedText().replace("\u2029", " ")
        top, bottom = QLineEdit(selected or "a"), QLineEdit("b")
        form.addRow("Числитель", top)
        form.addRow("Знаменатель", bottom)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        form.addRow(buttons)
        top.selectAll()
        if dialog.exec():
            self.insert(f'<span class="frac"><span>{top.text()}</span><span>{bottom.text()}</span></span>')

    def changed(self):
        self.save.setEnabled(False)
        self.timer.start()

    def refresh(self):
        from main import md_to_html, shared_css, STYLES_DIR
        from weasyprint import CSS, HTML
        from weasyprint.text.fonts import FontConfiguration

        expression = self.expression.toPlainText().strip()
        key = self.key.text().strip()
        self.save.setEnabled(False)
        self.document.close()
        self.buffer.close()
        try:
            if not re.fullmatch(KEY, key):
                raise ValueError("Введите метку из букв, цифр, точки, дефиса или подчёркивания.")
            if key in self.keys:
                raise ValueError("Такая метка формулы уже есть в документе.")
            if not expression or re.search(r"\n[ \t]*\n", expression):
                raise ValueError("Введите выражение без пустых строк. Для переноса используйте кнопку «Перенос».")
            source = block(expression, key)
            html = md_to_html(source)
            if html.count('class="formula"') != 1 or not html.startswith('<div class="formula"'):
                raise ValueError("Выражение должно быть одним абзацем.")
            style = (STYLES_DIR / "tgtu_style_framed.css").read_text(encoding="utf-8")
            # Stylesheets and bundled font URLs are trusted. Formula content has no
            # resource loader, so opening the dialog does not fetch document URLs.
            fonts = FontConfiguration()
            sheet = CSS(string=shared_css() + style + """
                @page {size: 175mm 38mm; margin: 3mm; background: none}
                @page:first {size: 175mm 38mm; margin: 3mm; background: none}
                body {margin: 0}
                .formula {margin: 0}
            """, font_config=fonts)
            pdf = HTML(string=html, url_fetcher=self.no_resources).write_pdf(
                stylesheets=[sheet], font_config=fonts)
            self.buffer.setData(pdf)
            self.buffer.open(QIODevice.ReadOnly)
            self.document.load(self.buffer)
            if self.document.pageCount() == 0:
                raise ValueError("Не удалось открыть предпросмотр формулы.")
        except (ValueError, OSError) as exc:
            self.message.setText(str(exc))
            return
        self.source = source
        self.message.setText(f"Ссылка в тексте [@eq:{key}]. Номер определяется при сборке документа.")
        self.save.setEnabled(True)

    @staticmethod
    def no_resources(url):
        raise ValueError("Загрузка ресурсов в предпросмотре формулы отключена.")
