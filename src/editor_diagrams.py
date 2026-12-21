"""Structured editor for the three STO diagram formats."""
import json

from PySide6.QtCore import Qt
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QHBoxLayout,
    QInputDialog, QLabel, QLineEdit, QMessageBox, QPushButton, QSplitter,
    QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget,
)

from diagrams import KINDS, prepare_diagrams
from project_sheets import extract_sheets
from work_types import WORKS

SAMPLES = {
    "flow": {"steps": ["Получить данные", {"if": "Всё верно?", "yes": ["Сохранить"], "no": []}]},
    "structure": {"title": "Система", "subsystems": {"Подсистема": {"Группа": ["Элемент"]}}},
    "db": {"tables": {"Users": ["PK id bigint", "name varchar"]}},
}
ROOTS = {"steps": "Шаги", "tables": "Таблицы", "subsystems": "Подсистемы",
         "shared": "Общее обеспечение", "yes": "Да", "no": "Нет"}


def fenced(kind, spec):
    return f"```sto-{kind}\n" + json.dumps(spec, ensure_ascii=False, indent=2) + "\n```"


class Diagram(QDialog):
    def __init__(self, parent, kind, spec):
        super().__init__(parent)
        self.kind, self.spec = kind, spec
        self.setWindowTitle(KINDS[kind][1])
        self.resize(1060, 710)
        layout = QVBoxLayout(self)
        split = QSplitter()
        layout.addWidget(split)
        panel = QWidget()
        left = QVBoxLayout(panel)
        split.addWidget(panel)
        form = QFormLayout()
        left.addLayout(form)
        labels = dict(caption="Подпись", id="Метка рисунка", appendix="Приложение")
        current = getattr(parent, "kind", None)
        self.project = bool(current and current.currentData() in WORKS and WORKS[current.currentData()].project)
        if self.project or "sheet" in spec:
            labels["sheet"] = "Код листа (например, 01)"
        if kind == "flow":
            labels.update(start="Начало", end="Конец")
        if kind == "structure":
            labels.update(title="Название")
            spec.setdefault("shared", {})
            self.color = QCheckBox("Цветные заголовки")
            self.color.setChecked(bool(spec.get("color")))
            self.color.toggled.connect(self.preview)
            form.addRow(self.color)
            self.rotation = QComboBox()
            self.rotation.addItems(["Автоматически", "Повернуть", "Без поворота"])
            self.rotation.setCurrentIndex(0 if "rotate" not in spec else 1 if spec["rotate"] else 2)
            self.rotation.currentIndexChanged.connect(self.preview)
            form.addRow("Поворот", self.rotation)
        self.fields = {}
        for key, label in labels.items():
            field = self.fields[key] = QLineEdit(str(spec.get(key, "")))
            field.textChanged.connect(self.preview)
            form.addRow(label, field)
        self.status = QComboBox()
        self.status.addItems(["По умолчанию", "обязательное", "справочное"])
        self.status.setCurrentText(str(spec.get("status", "")).strip("()"))
        self.status.currentIndexChanged.connect(self.preview)
        form.addRow("Статус", self.status)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabel("Элементы • двойной щелчок для изменения")
        self.tree.itemDoubleClicked.connect(self.edit)
        left.addWidget(self.tree)
        row = QHBoxLayout()
        left.addLayout(row)
        actions = [("+ Добавить", lambda: self.add(False))]
        if kind == "flow":
            actions.append(("+ Условие", lambda: self.add(True)))
        actions.extend([("Изменить", self.edit), ("↑", lambda: self.move(-1)),
                        ("↓", lambda: self.move(1)), ("Удалить", self.remove)])
        for label, fn in actions:
            row.addWidget(QPushButton(label, clicked=fn, autoDefault=False))
        self.svg = QSvgWidget()
        self.svg.setStyleSheet("background:white")
        split.addWidget(self.svg)
        split.setSizes([480, 560])
        self.message = QLabel()
        self.message.setWordWrap(True)
        self.message.setTextFormat(Qt.PlainText)
        layout.addWidget(self.message)
        buttons = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        self.save = buttons.button(QDialogButtonBox.Save)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.refresh()

    def node(self, path):
        obj = self.spec
        for key in path:
            obj = obj[key]
        return obj

    def refresh(self, selected=None):
        self.tree.clear()

        def branch(parent, path):
            key, obj = path[-1], self.node(path)
            if len(path) == 1 or self.kind == "flow" and isinstance(key, str):
                label = ROOTS[key]
            elif isinstance(key, str):
                label = key
            elif isinstance(obj, dict):
                label = "Если • " + obj["if"]
            else:
                label = str(obj)
            item = QTreeWidgetItem(parent, [label])
            item.setData(0, Qt.UserRole, path)
            if path == selected:
                self.tree.setCurrentItem(item)
            if isinstance(obj, (dict, list)):
                keys = range(len(obj)) if isinstance(obj, list) else (
                    ["yes", "no"] if self.kind == "flow" else obj.keys())
                for child in keys:
                    branch(item, path + [child])

        for root in SAMPLES[self.kind]:
            if root != "title":
                branch(self.tree, [root])
        if self.kind == "structure":
            branch(self.tree, ["shared"])
        self.tree.expandAll()
        if not self.tree.currentItem():
            self.tree.setCurrentItem(self.tree.topLevelItem(0))
        self.preview()

    def preview(self):
        for key, field in self.fields.items():
            if field.text().strip():
                self.spec[key] = field.text().strip()
            else:
                self.spec.pop(key, None)
        if self.status.currentIndex():
            self.spec["status"] = self.status.currentText()
        else:
            self.spec.pop("status", None)
        if self.kind == "structure":
            self.spec["color"] = self.color.isChecked()
            if self.rotation.currentIndex():
                self.spec["rotate"] = self.rotation.currentIndex() == 1
            else:
                self.spec.pop("rotate", None)
        self.block = fenced(self.kind, self.spec)
        try:
            inline, _ = extract_sheets(self.block, self.project)
            prepare_diagrams(inline)
            svg = KINDS[self.kind][0](self.spec)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            self.message.setText(f"Проверьте схему • {exc}")
            self.save.setEnabled(False)
            self.svg.load(b"")
            return
        self.svg.load(svg.encode())
        self.svg.renderer().setAspectRatioMode(Qt.KeepAspectRatio)
        self.message.setText("Выберите группу для добавления элемента или строку для изменения.")
        self.save.setEnabled(True)

    def path(self):
        return self.tree.currentItem().data(0, Qt.UserRole)

    def add(self, condition):
        path = self.path()
        obj = self.node(path)
        if isinstance(obj, str) or (self.kind == "flow" and isinstance(obj, dict)):
            path = path[:-1]
            obj = self.node(path)
        if isinstance(obj, list):
            label = "Условие" if condition else "Элемент"
            if self.kind == "db":
                label = "Поле, например FK owner bigint -> Users.id"
        else:
            label = "Таблица" if self.kind == "db" else (
                "Подсистема" if path == ["subsystems"] else "Группа")
        value, ok = QInputDialog.getText(self, "Добавить", label)
        value = value.strip()
        if not ok or not value:
            return
        if isinstance(obj, list):
            obj.append({"if": value, "yes": [], "no": []} if condition else value)
            key = len(obj)-1
        else:
            if value in obj:
                return QMessageBox.warning(self, label, "Имя уже используется.")
            key = value
            obj[key] = (["PK id bigint"] if self.kind == "db" else
                        {"Группа": ["Элемент"]} if path == ["subsystems"] else ["Элемент"])
        self.refresh(path + [key])

    def editable(self):
        path = self.path()
        return len(path) > 1 and (self.kind != "flow" or isinstance(path[-1], int))

    def edit(self):
        if not self.editable():
            return
        path = self.path()
        key, obj, parent = path[-1], self.node(path), self.node(path[:-1])
        current = key if isinstance(parent, dict) else obj["if"] if isinstance(obj, dict) else obj
        value, ok = QInputDialog.getText(self, "Изменить", "Текст", text=current)
        value = value.strip()
        if not ok or not value or value == current:
            return
        if isinstance(parent, dict):
            if value in parent:
                return QMessageBox.warning(self, "Имя", "Имя уже используется.")
            self.node(path[:-2])[path[-2]] = {value if k == key else k: v for k, v in parent.items()}
            path[-1] = value
        elif isinstance(obj, dict):
            obj["if"] = value
        else:
            parent[key] = value
        self.refresh(path)

    def remove(self):
        if self.editable():
            path = self.path()
            del self.node(path[:-1])[path[-1]]
            self.refresh(path[:-1])

    def move(self, offset):
        if not self.editable():
            return
        path = self.path()
        parent = self.node(path[:-1])
        seq = list(parent.items()) if isinstance(parent, dict) else parent
        i = list(parent).index(path[-1]) if isinstance(parent, dict) else path[-1]
        j = i + offset
        if 0 <= j < len(seq):
            seq[i], seq[j] = seq[j], seq[i]
            if isinstance(parent, dict):
                parent.clear()
                parent.update(seq)
            else:
                path[-1] = j
            self.refresh(path)
