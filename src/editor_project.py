"""Project tree and Markdown file drops."""
from pathlib import Path
import re
import shutil
from urllib.parse import quote

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFontDatabase
from PySide6.QtWidgets import (
    QAbstractItemView, QFileDialog, QFileSystemModel, QLabel, QPlainTextEdit,
    QPushButton, QTreeView, QVBoxLayout, QWidget,
)

IMAGES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".bmp", ".tif", ".tiff"}


def attach(root, source, copy=False):
    source = source.resolve()
    if not source.is_file():
        raise ValueError(f"Файл недоступен • {source}")
    if not copy and source.is_relative_to(root):
        return source
    folder = root / "attachments"
    if folder.is_symlink():
        raise ValueError("attachments не должна быть символической ссылкой.")
    folder.mkdir(exist_ok=True)
    if source.parent == folder:
        return source
    target = folder / source.name
    index = 1
    while True:
        try:
            with source.open("rb") as src, target.open("xb") as dest:
                try:
                    shutil.copyfileobj(src, dest)
                    dest.flush()
                except OSError:
                    target.unlink(missing_ok=True)
                    raise
            return target
        except FileExistsError:
            index += 1
            target = folder / f"{source.stem}-{index}{source.suffix}"


def file_markup(root, path):
    image = path.suffix.lower() in IMAGES
    label = path.stem if image else path.name
    label = re.sub(r"([\[\]*_`])", r"\\\1", label).replace("\n", " ")
    url = quote(path.relative_to(root).as_posix())
    return f"![{label}]({url})" if image else f"[{label}]({url})"


class MarkdownEdit(QPlainTextEdit):
    filesDropped = Signal(list)
    zoomChanged = Signal()

    def __init__(self):
        super().__init__()
        self.source_font = QFontDatabase.systemFont(QFontDatabase.FixedFont)
        self.source_font.setPointSize(11)
        self.setFont(self.source_font)
        self.wheel_steps = 0

    def zoom_source(self, steps=0):
        size = min(36, max(7, self.font().pointSize() + steps)) if steps else self.source_font.pointSize()
        font = self.font()
        if font.pointSize() != size:
            font.setPointSize(size)
            self.setFont(font)
            self.zoomChanged.emit()

    def wheelEvent(self, event):
        if event.modifiers() & Qt.ControlModifier and event.angleDelta().y():
            self.wheel_steps += event.angleDelta().y()
            while abs(self.wheel_steps) >= 120:
                step = 1 if self.wheel_steps > 0 else -1
                self.wheel_steps -= step * 120
                self.zoom_source(step)
            event.accept()
        else:
            super().wheelEvent(event)


    def canInsertFromMimeData(self, data):
        return data.hasUrls() or super().canInsertFromMimeData(data)

    def insertFromMimeData(self, data):
        if data.hasUrls() and all(url.isLocalFile() for url in data.urls()):
            self.filesDropped.emit([Path(url.toLocalFile()) for url in data.urls()])
        else:
            super().insertFromMimeData(data)

    def dropEvent(self, event):
        data = event.mimeData()
        if data.hasUrls() and all(url.isLocalFile() for url in data.urls()):
            self.setTextCursor(self.cursorForPosition(event.position().toPoint()))
            self.insertFromMimeData(data)
            event.setDropAction(Qt.CopyAction)
            event.accept()
        else:
            super().dropEvent(event)


class Project(QWidget):
    def __init__(self, editor):
        super().__init__()
        self.editor = editor
        self.layout_box = QVBoxLayout(self)
        self.label = QLabel()
        self.label.setTextFormat(Qt.PlainText)
        self.label.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.label.setWordWrap(True)
        self.layout_box.addWidget(self.label)
        self.tree = QTreeView()
        self.model = QFileSystemModel(self)
        self.model.setReadOnly(True)
        self.tree.setModel(self.model)
        self.tree.setHeaderHidden(True)
        for column in range(1, 4):
            self.tree.hideColumn(column)
        self.tree.setDragDropMode(QAbstractItemView.DragOnly)
        self.tree.setDefaultDropAction(Qt.CopyAction)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.doubleClicked.connect(self.activate)
        self.layout_box.addWidget(self.tree, 1)
        self.add_files = QPushButton("＋ Добавить файлы…", clicked=self.import_files)
        self.layout_box.addWidget(self.add_files)
        self.hint = QLabel("Перетащите файл в текст для вставки ссылки.")
        self.hint.setWordWrap(True)
        self.layout_box.addWidget(self.hint)
        self.set_root(None)

    def set_root(self, path):
        for widget in (self.tree, self.add_files, self.hint):
            widget.setVisible(path is not None)
        self.layout_box.setStretchFactor(self.label, int(path is None))
        if path:
            root = path.parent
            self.label.setText(f"Проект • {root.name}")
            self.label.setToolTip(str(root))
            self.tree.setRootIndex(self.model.setRootPath(str(root)))
        else:
            self.label.setText("Откройте или сохраните документ, чтобы увидеть файлы проекта.")
            self.label.setToolTip("")

    def activate(self, index):
        path = Path(self.model.filePath(index))
        if path.is_file():
            if path.suffix.lower() in (".md", ".markdown"):
                self.editor.open_path(path)
            else:
                self.editor.files([path])

    def import_files(self):
        names = QFileDialog.getOpenFileNames(self, "Копировать в attachments")[0]
        if names:
            self.editor.files([Path(name) for name in names], copy=True, insert=False)
