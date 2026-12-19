"""Edit embedded sources using the converter's bibliography rules."""
import re
from xml.etree.ElementTree import Element

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout, QLabel,
    QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton, QVBoxLayout,
)

from bibliography import format_entry

TYPES = {
    "book": ("Книга", "authors title edition city publisher year pages"),
    "article": ("Статья", "authors title journal year volume issue pages"),
    "standard": ("Стандарт", "code title city publisher year pages"),
    "web": ("Сайт", "authors title"),
    "text": ("Готовая запись", "text"),
}
LABELS = dict(authors="Авторы", title="Название", journal="Журнал", volume="Том",
              issue="Номер", year="Год", pages="Страницы", city="Город",
              publisher="Издательство", edition="Издание", code="Обозначение",
              url="URL", accessed="Дата обращения", text="Текст записи")


class Record(QDialog):
    def __init__(self, parent, key, record):
        super().__init__(parent)
        self.setWindowTitle("Карточка источника")
        self.setMinimumWidth(530)
        form = self.form = QFormLayout(self)
        self.key = QLineEdit(key)
        self.key.setReadOnly(bool(key))
        self.key.setPlaceholderText("Например, ivanov2026")
        form.addRow("Ключ", self.key)
        self.kind = QComboBox()
        for value, (label, _) in TYPES.items():
            self.kind.addItem(label, value)
        form.addRow("Вид", self.kind)
        self.original = record if isinstance(record, dict) else {"type": "text", "text": record}
        self.fields = {}
        for name, label in LABELS.items():
            field = self.fields[name] = QLineEdit(str(self.original.get(name, "")))
            form.addRow(label, field)
        self.fields["accessed"].setPlaceholderText("ДД.ММ.ГГГГ")
        self.kind.setCurrentIndex(max(0, self.kind.findData(self.original.get("type"))))
        self.kind.currentIndexChanged.connect(self.refresh)
        self.refresh()
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        buttons.accepted.connect(self.validate)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)

    def refresh(self):
        kind = self.kind.currentData()
        self.names = TYPES[kind][1].split()
        if kind != "text":
            self.names += ["url", "accessed"]
        for name, field in self.fields.items():
            self.form.setRowVisible(field, name in self.names)

    def validate(self):
        key = self.key.text().strip()
        if not re.fullmatch(r"[\w.-]+", key) or (
                not self.key.isReadOnly() and key in self.parent().sources):
            return QMessageBox.warning(self, "Ключ", "Нужен уникальный ключ из букв, цифр, . _ -")
        kind = self.kind.currentData()
        data = dict(self.original) if self.original.get("type") == kind else {}
        data["type"] = kind
        for name in self.names:
            value = self.fields[name].text().strip()
            if not value:
                data.pop(name, None)
            elif str(data.get(name, "")) != value:
                data[name] = value
        self.result_record = data.get("text", "") if kind == "text" else data
        node = Element("p")
        node.text = ""
        try:
            format_entry(node, self.result_record)
        except ValueError as exc:
            return QMessageBox.warning(self, "Проверьте реквизиты", str(exc))
        self.accept()


class Sources(QDialog):
    def __init__(self, parent, sources, body):
        super().__init__(parent)
        self.setWindowTitle("Источники документа")
        self.resize(750, 470)
        self.sources = sources.copy()
        self.body = body
        self.citation = ""
        layout = QVBoxLayout(self)
        search = QLineEdit()
        search.setPlaceholderText("Поиск по ключу, названию или автору")
        layout.addWidget(search)
        self.items = QListWidget()
        self.items.setSelectionMode(QListWidget.ExtendedSelection)
        self.items.itemDoubleClicked.connect(self.cite)
        layout.addWidget(self.items)
        search.textChanged.connect(self.filter)
        row = QHBoxLayout()
        layout.addLayout(row)
        for label, slot in [("Добавить", lambda: self.record(None)),
                            ("Изменить", lambda: self.record(self.current())),
                            ("Удалить", self.remove)]:
            row.addWidget(QPushButton(label, clicked=slot, autoDefault=False))
        row.addStretch()
        self.hint = QLabel("Выберите один или несколько источников (Ctrl). Двойной щелчок вставляет ссылку.")
        layout.addWidget(self.hint)
        self.locator = QLineEdit()
        self.locator.setPlaceholderText("Страницы для ссылки, например 12–15 (необязательно)")
        layout.addWidget(self.locator)
        buttons = QDialogButtonBox(QDialogButtonBox.Cancel)
        buttons.rejected.connect(self.reject)
        buttons.addButton("Сохранить список", QDialogButtonBox.ActionRole).clicked.connect(self.accept)
        self.insert = buttons.addButton("Вставить ссылку", QDialogButtonBox.ActionRole)
        self.insert.clicked.connect(self.cite)
        layout.addWidget(buttons)
        self.search = search
        self.refresh()

    def disable_citation(self):
        self.hint.setText("Для вставки ссылки откройте источники из основного текста.")
        self.locator.hide()
        self.insert.setEnabled(False)
        self.items.itemDoubleClicked.disconnect(self.cite)
        self.items.itemDoubleClicked.connect(lambda: self.record(self.current()))

    def refresh(self, selected=None):
        self.items.clear()
        self.search.clear()
        for key, record in self.sources.items():
            title = (f"{record.get('authors', '')}  {record.get('title', '')}"
                     if isinstance(record, dict) else str(record))
            item = QListWidgetItem(f"{key}    {title}", self.items)
            item.setData(Qt.UserRole, key)
            if selected == key:
                self.items.setCurrentItem(item)

    def filter(self, text):
        for i in range(self.items.count()):
            item = self.items.item(i)
            item.setHidden(text.casefold() not in item.text().casefold())
            if item.isHidden():
                item.setSelected(False)

    def current(self):
        item = self.items.currentItem()
        return item.data(Qt.UserRole) if item and item.isSelected() else ""

    def record(self, key):
        if key == "":
            return
        dialog = Record(self, key or "", self.sources.get(key, {}))
        if dialog.exec():
            key = dialog.key.text().strip()
            self.sources[key] = dialog.result_record
            self.refresh(key)

    def remove(self):
        key = self.current()
        if not key:
            return
        if re.search(r"@" + re.escape(key) + r"(?=\s*[,;\]])", self.body):
            return QMessageBox.warning(self, "Источник используется", "Сначала удалите ссылки на него.")
        del self.sources[key]
        self.refresh()

    def cite(self):
        keys = [item.data(Qt.UserRole) for item in self.items.selectedItems()]
        if not keys:
            return QMessageBox.information(self, "Ссылка", "Добавьте или выберите источник.")
        pages = self.locator.text().strip()
        if pages and (len(keys) != 1 or re.search(r"[;\[\]]", pages)):
            return QMessageBox.warning(self, "Страницы", "Укажите страницы для одного источника.")
        suffix = ", с. " + pages.removeprefix("с. ").strip() if pages else ""
        self.citation = "[@" + "; @".join(keys) + suffix + "]"
        self.accept()
