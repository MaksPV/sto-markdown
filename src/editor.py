"""Desktop editor for the STO Markdown converter."""
from copy import deepcopy
import re
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from PySide6.QtCore import QFileSystemWatcher, QProcess, QTimer, Qt
from PySide6.QtGui import QKeySequence, QTextCursor
from PySide6.QtPdf import QPdfDocument
from PySide6.QtPdfWidgets import QPdfView
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog,
    QFormLayout, QLabel, QPlainTextEdit, QLineEdit, QMainWindow, QMessageBox, QMenu,
    QScrollArea, QSplitter, QToolButton, QVBoxLayout, QWidget,
)

import course_pack
from forms import COMMISSION, DIPLOMA_FIELDS, FIELDS
from work_types import LAB_FIELDS, TYPES, WORKS, document_type, template_body
from inputs import extract_inputs, parse_object
from diagrams import FENCES, KINDS
from editor_diagrams import Diagram, SAMPLES, fenced
from editor_sources import Sources
from editor_formula import Formula, formulas
from editor_connections import Indicator
from editor_sync import ScrollSync
from editor_search import SearchBar
from editor_highlight import MarkdownHighlighter
from editor_export import ExportOptions, build_export, choose_targets, proposed_names
from editor_project import MarkdownEdit, Project, attach, file_markup
from md_document import markdown_path, read, write

MARKDOWN_HEADER = "<!-- PDF сгенерирован из Markdown с помощью утилиты https://github.com/MaksPV/sto-markdown -->\n\n"
FILTER = "Markdown (*.md *.markdown)"
CONVERTER = Path(__file__).with_name("main.py").resolve()


class Editor(QMainWindow):
    def __init__(self):
        super().__init__()
        self.resize(1240, 850)
        self.path = self.revision = None
        self.preview = None
        self.build = None
        self.render_pending = False
        self.process = QProcess(self)
        self.process.finished.connect(self.finished)
        self.process.errorOccurred.connect(self.process_error)
        self.delay = QTimer(self, singleShot=True, interval=950)
        self.delay.timeout.connect(self.render)
        self.watcher = QFileSystemWatcher(self)
        self.disk_delay = QTimer(self, singleShot=True, interval=120)
        self.disk_delay.timeout.connect(self.sync)
        self.watcher.fileChanged.connect(lambda _: self.disk_delay.start())
        # Fallback for missed notifications, temporary deletion and modal dialogs.
        self.watch = QTimer(self, interval=1200)
        self.watch.timeout.connect(self.sync)
        self.watch.start()

        split = QSplitter()
        self.setCentralWidget(split)
        self.edit = MarkdownEdit()
        self.edit.setContextMenuPolicy(Qt.CustomContextMenu)
        self.edit.customContextMenuRequested.connect(self.context_menu)
        self.edit.filesDropped.connect(self.files)
        self.project = Project(self)
        split.addWidget(self.project)
        self.highlighter = MarkdownHighlighter(self.edit)
        self.edit.setStyleSheet("padding:16px; border:0")
        self.edit.setPlaceholderText("Начните с заголовка или откройте файл Markdown…")
        self.pdf = QPdfDocument(self)
        self.view = QPdfView()
        self.view.setDocument(self.pdf)
        self.view.setPageMode(QPdfView.PageMode.MultiPage)
        self.view.setZoomMode(QPdfView.ZoomMode.FitToWidth)
        source_panel = QWidget()
        source_layout = QVBoxLayout(source_panel)
        source_layout.setContentsMargins(0, 0, 0, 0)
        source_layout.setSpacing(0)
        self.search = SearchBar(self.edit)
        source_layout.addWidget(self.search)
        source_layout.addWidget(self.edit, 1)
        split.addWidget(source_panel)
        split.addWidget(self.view)
        split.setSizes([210, 510, 520])
        self.setStyleSheet("""
            QToolBar {spacing:5px; padding:6px; border:0}
            QToolButton {padding:6px 9px; border-radius:5px}
            QToolButton:hover {background:#20766c; color:white}
            QSplitter::handle {background:#96aaa9}
        """)
        files = self.addToolBar("Документ")
        files.setMovable(False)
        for label, slot, key in [
            ("Новый", self.new, "Ctrl+N"), ("Открыть", self.open_file, "Ctrl+O"),
            ("Сохранить", self.save, "Ctrl+S"), ("Копия…", self.save_as, "Ctrl+Shift+S"),
            ("Перечитать", self.reload, "F5"), ("Экспорт PDF/DOCX", self.export, "Ctrl+P"),
        ]:
            files.addAction(label, slot).setShortcut(key)
        files.addSeparator()
        self.scroll_sync = ScrollSync(self)
        files.addWidget(self.scroll_sync)
        self.add_edit_actions()
        self.flags = {}
        for label, flag in [("Бланки", "--full"), ("Содержание", "--toc"),
                            ("Двусторонняя печать", "--duplex"),
                            ("Проверка ссылок", "--strict-refs")]:
            box = QCheckBox(label)
            box.setChecked(flag in ("--full", "--toc"))
            files.addWidget(box)
            box.toggled.connect(self.changed)
            self.flags[flag] = box
        self.flags["--full"].toggled.connect(self.flags["--toc"].setChecked)
        self.addToolBarBreak()
        tools = self.addToolBar("Разметка")
        tools.setMovable(False)
        self.kind = QComboBox()
        self.kind.setToolTip("Тип работы сохраняется в sto-metadata документа")
        for value, label in TYPES.items():
            self.kind.addItem(label, value)
        self.kind.activated.connect(self.select_type)
        tools.addWidget(self.kind)
        self.details_action = tools.addAction("Реквизиты…", self.metadata)
        tools.addAction("Источники…", self.sources)
        tools.addAction("Формула…", self.formula)
        schemes = QMenu(self)
        def rebuild():
            schemes.clear()
            self.diagrams_menu(schemes)
        schemes.aboutToShow.connect(rebuild)
        button = QToolButton()
        button.setText("Схемы")
        button.setMenu(schemes)
        button.setPopupMode(QToolButton.InstantPopup)
        tools.addWidget(button)
        self.table = "| Поле | Значение |\n| --- | --- |\n| А | 1 |"
        self.formats = [
            ("H1", "# ", "Заголовок", ""), ("H2", "## ", "Подраздел", ""),
            ("Жирный", "**", "текст", "**"), ("Курсив", "*", "текст", "*"),
            ("• Список", "- ", "Пункт", ""), ("Ссылка", "[", "текст", "](https://)"),
            ("Таблица", "\n\n", self.table, "\n\n"),
            ("Разрыв страницы", "\n\n", r"\newpage", "\n\n"),
        ]
        for label, before, default, after in self.formats:
            tools.addAction(label, lambda checked=False, a=before, b=default, c=after:
                            self.insert(a, b, c))
        tools.addSeparator()
        tools.addAction("Обновить PDF", self.render)
        self.notice = QLabel()
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.statusBar().addPermanentWidget(self.notice)
        self.mcp = Indicator(self)
        self.statusBar().addPermanentWidget(self.mcp)
        self.edit.textChanged.connect(self.changed)
        self.edit.modificationChanged.connect(self.title)
        self.title()
        self.changed()

    def add_edit_actions(self):
        edit_menu = self.menuBar().addMenu("Правка")
        for label, keys, slot in [
            ("Найти…", QKeySequence.keyBindings(QKeySequence.StandardKey.Find), self.search.open_find),
            ("Заменить…", QKeySequence.keyBindings(QKeySequence.StandardKey.Replace)
             or ["Ctrl+H"], self.search.open_replace),
            ("Следующее совпадение", ["F3"], self.search.navigate),
            ("Предыдущее совпадение", ["Shift+F3"], self.search.previous),
            ("Увеличить текст Markdown", ["Ctrl++", "Ctrl+="], lambda: self.edit.zoom_source(1)),
            ("Уменьшить текст Markdown", ["Ctrl+-"], lambda: self.edit.zoom_source(-1)),
            ("Сбросить размер текста Markdown", ["Ctrl+0"], self.edit.zoom_source),
        ]:
            action = edit_menu.addAction(label, slot)
            action.setShortcuts([QKeySequence(key) for key in keys])

    def title(self):
        self.setWindowTitle(f"{self.path or 'Новый документ'}[*] — СТО")
        self.setWindowModified(self.edit.document().isModified())

    def insert(self, before, default, after):
        cursor = self.edit.textCursor()
        value = cursor.selectedText() or default
        cursor.insertText(before + value + after)
        cursor.movePosition(QTextCursor.Left, QTextCursor.MoveAnchor, len(after))
        cursor.movePosition(QTextCursor.Left, QTextCursor.KeepAnchor, len(value))
        self.edit.setTextCursor(cursor)
        self.edit.setFocus()

    def sync_type(self):
        try:
            kind = document_type(extract_inputs(self.edit.toPlainText())[1])
        except ValueError:
            kind = None  # Не менять исходник при незавершённом редактировании JSON.
        self.kind.setCurrentIndex(self.kind.findData(kind) if kind else -1)
        for flag in ("--full", "--toc", "--duplex"):
            self.flags[flag].setEnabled(kind in WORKS and kind != "lab")
        self.details_action.setEnabled(kind is not None)

    def select_type(self, index):
        text = self.edit.toPlainText()
        spans = {}
        try:
            body, data, _ = extract_inputs(text, spans=spans)
        except ValueError as exc:
            self.sync_type()
            return self.error(exc)
        kind = self.kind.itemData(index)
        previous = data.get("document_type", "course")
        start, end = spans.get("sto-metadata", (0, 0))
        empty = not body.removeprefix(MARKDOWN_HEADER).strip()
        if previous == kind and not empty:
            return

        # Меняем только нетронутую заготовку сразу после реквизитов.
        # Текст пользователя и блоки источников остаются на своих местах.
        insert_body = empty
        try:
            if not empty and end and isinstance(previous, str) and previous in TYPES:
                lines = text.splitlines()
                old = template_body(previous)
                first = end
                while first < len(lines) and not lines[first].strip():
                    first += 1
                stop = first + len(old.splitlines())
                if (body.removeprefix(MARKDOWN_HEADER).strip() == old
                        and "\n".join(lines[first:stop]) == old):
                    end = stop
                    insert_body = True
            data["document_type"] = kind
            if kind == "lab":
                data.setdefault("lab_number", "1")
            block = fenced("metadata", data)
            if insert_body:
                block += "\n\n" + template_body(kind) + "\n"
        except OSError as exc:
            self.sync_type()
            return self.error(exc)
        self.replace_block(start, end, block)

    def metadata(self):
        text = self.edit.toPlainText()
        spans = {}
        try:
            _, data, _ = extract_inputs(text, spans=spans)
        except ValueError as exc:
            return self.error(exc)
        dialog = QDialog(self)
        dialog.setWindowTitle("Реквизиты работы")
        dialog.resize(780, 600)
        layout = QVBoxLayout(dialog)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        panel = QWidget()
        form = QFormLayout(panel)
        scroll.setWidget(panel)
        layout.addWidget(scroll)
        fields = {}
        labels = LAB_FIELDS if data.get("document_type") == "lab" else FIELDS
        kind = document_type(data)
        diploma = WORKS[kind].graduate
        if kind == "course":
            labels = {key: value for key, value in FIELDS.items() if key != "graphics"} | course_pack.FIELDS
        elif kind == "course_project":
            labels = FIELDS | COMMISSION
        if diploma:
            labels = {key: value for key, value in FIELDS.items() if key != "discipline"}
            labels.update(DIPLOMA_FIELDS)
            labels["doc_designation"] = f"Обозначение ({WORKS[kind].code})"
            labels["program"] = "Код и название специальности или направления"
        for key, label in labels.items():
            if key != "question":
                fields[key] = QLineEdit(str(data.get(key, "")))
                form.addRow(label, fields[key])
        if kind != "lab":
            questions = data.get("questions", [])
            if not isinstance(questions, list) or not all(isinstance(q, str) for q in questions):
                return self.error("questions должен быть массивом строк")
            items = QPlainTextEdit("\n".join(questions))
            items.setMinimumHeight(110)
            form.addRow("Вопросы задания (по одному на строку)", items)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        if not dialog.exec():
            return
        if kind != "lab" and items.document().isModified():
            data["questions"] = [q.strip() for q in items.toPlainText().splitlines() if q.strip()]
        for key, field in fields.items():
            if field.isModified():
                data[key] = field.text()
        start, end = spans.get("sto-metadata", (0, 0))
        self.replace_block(start, end, fenced("metadata", data))

    def files(self, paths, copy=False, insert=True):
        if not self.path:
            self.save_as()
        if not self.path:
            return
        root = self.path.parent
        try:
            imported = [attach(root, path, copy) for path in paths]
        except (ValueError, OSError) as exc:
            return self.error(exc)
        if insert:
            self.edit.insertPlainText("\n\n".join(file_markup(root, path) for path in imported))
        elif imported:
            self.project.tree.expand(self.project.model.index(str(imported[0].parent)))

    def choose_file(self):
        names = QFileDialog.getOpenFileNames(self, "Вставить файл",
                                             str(self.path.parent) if self.path else "")[0]
        if names:
            self.files([Path(name) for name in names])

    def sources(self):
        spans = {}
        try:
            body, _, sources = extract_inputs(self.edit.toPlainText(), spans=spans)
        except ValueError as exc:
            return self.error(exc)
        dialog = Sources(self, sources, body)
        cursor = self.edit.textCursor()
        if any(start <= cursor.blockNumber() < end for start, end in spans.values()):
            dialog.disable_citation()
        if not dialog.exec():
            return
        cursor.clearSelection()
        start, end = spans.get("sto-bibliography", (0, 0))
        cursor.beginEditBlock()
        if dialog.sources != sources:
            self.replace_block(start, end, fenced("bibliography", dialog.sources))
        if dialog.citation:
            cursor.insertText(dialog.citation)
        cursor.endEditBlock()
        self.edit.setTextCursor(cursor)
        self.edit.setFocus()

    def replace_block(self, start, end, block):
        doc = self.edit.document()
        cursor = QTextCursor(doc)
        if start == end == 0 and doc.firstBlock().text() == MARKDOWN_HEADER.strip():
            start = end = 1
        cursor.setPosition(doc.findBlockByNumber(start).position())
        stop = doc.findBlockByNumber(end)
        cursor.setPosition(stop.position() if stop.isValid() else doc.characterCount()-1,
                           QTextCursor.KeepAnchor)
        cursor.insertText(block + ("\n" if end else "\n\n"))

    def diagram(self, kind, match=None):
        try:
            spec = parse_object(match["body"]) if match else deepcopy(SAMPLES[kind])
            KINDS[kind][0](spec)
            dialog = Diagram(self, kind, spec)
        except (ValueError, TypeError, KeyError, AttributeError, IndexError) as exc:
            return self.error(f"Проверьте данные схемы • {exc}")
        if dialog.exec():
            if match:
                start = self.edit.toPlainText().count("\n", 0, match.start())
                self.replace_block(start, start + match.group().count("\n") + 1, dialog.block)
            else:
                self.edit.insertPlainText("\n\n" + dialog.block + "\n\n")

    def formula(self):
        cursor = self.edit.textCursor()
        here = cursor.blockNumber()
        entries = list(formulas(self.edit.toPlainText()))
        current = next((item for item in entries if item[0] <= here < item[1]), None)
        keys = {item[3] for item in entries if item is not current}
        if current:
            start, end, expression, key = current
        else:
            expression = cursor.selectedText().replace("\u2029", "\n") or "a = b + c"
            key = "formula"
            suffix = 2
            while key in keys:
                key = f"formula{suffix}"
                suffix += 1
        dialog = Formula(self, expression, key, current is not None, keys)
        if dialog.exec():
            if current:
                self.replace_block(start, end, dialog.source)
            else:
                cursor.insertText("\n\n" + dialog.source + "\n\n")
                self.edit.setTextCursor(cursor)
            self.edit.setFocus()
        dialog.deleteLater()

    def diagrams_menu(self, menu):
        for kind, (_, label) in KINDS.items():
            menu.addAction("+ " + label, lambda checked=False, k=kind: self.diagram(k))
        menu.addSeparator()
        text = self.edit.toPlainText()
        here = self.edit.textCursor().blockNumber()
        for match in FENCES.finditer(text):
            lang = match["lang"].strip()
            if not lang.startswith("sto-") or lang[4:] not in KINDS:
                continue
            kind = lang[4:]
            line = text.count("\n", 0, match.start())
            try:
                caption = parse_object(match["body"]).get("caption", KINDS[kind][1])
            except ValueError:
                caption = "Ошибка JSON"
            current = line <= here <= line + match.group().count("\n")
            action = menu.addAction(f"{line+1}  {caption}",
                                    lambda checked=False, k=kind, m=match: self.diagram(k, m))
            if current:
                menu.setDefaultAction(action)

    def context_menu(self, point):
        if not self.edit.textCursor().hasSelection():
            self.edit.setTextCursor(self.edit.cursorForPosition(point))
        menu = self.edit.createStandardContextMenu()
        menu.addSeparator()
        menu.addAction("Источники и цитирование…", self.sources)
        text = self.edit.toPlainText()
        here = self.edit.textCursor().blockNumber()
        try:
            spans = {}
            _, _, records = extract_inputs(text, spans=spans)
        except ValueError:
            records = {}
        if records and not any(a <= here < b for a, b in spans.values()):
            quick = menu.addMenu("Быстрая цитата")
            for key, record in records.items():
                title = record.get("title", "") if isinstance(record, dict) else record
                label = f"{key}  •  {title}"
                if len(label) > 85:
                    label = label[:84] + "…"
                quick.addAction(label.replace("&", "&&"),
                                lambda checked=False, k=key: self.edit.insertPlainText(f"[@{k}]"))
        refs = menu.addMenu("Перекрёстная ссылка")
        targets = set(re.findall(r"#((?:sec|fig|tab|eq|app):[\w.-]+)", FENCES.sub("", text)))
        for match in FENCES.finditer(text):
            if match["lang"].strip() not in {"sto-" + kind for kind in KINDS}:
                continue
            try:
                spec = parse_object(match["body"])
            except ValueError:
                continue
            line = text.count("\n", 0, match.start())
            if line <= here <= line + match.group().count("\n"):
                menu.addAction("Изменить эту схему…", lambda checked=False, m=match:
                               self.diagram(m["lang"].strip()[4:], m))
            for key, prefix in [("id", "fig"), ("appendix", "app")]:
                if spec.get(key):
                    targets.add(f"{prefix}:{spec[key]}")
        for key in sorted(targets):
            refs.addAction(key, lambda checked=False, k=key: self.edit.insertPlainText(f"[@{k}]"))
        if not targets:
            refs.addAction("В документе пока нет меток").setEnabled(False)
        menu.addAction("Рисунок или файл…", self.choose_file)
        self.diagrams_menu(menu.addMenu("Схемы • создать или изменить"))
        menu.addAction("Реквизиты…", self.metadata)
        editing_formula = any(start <= here < end for start, end, _, _ in formulas(text))
        menu.addAction("Изменить формулу…" if editing_formula else "Формула…", self.formula)

        def unique(prefix):
            candidate = prefix
            i = 1
            while candidate in targets:
                i += 1
                candidate = f"{prefix}{i}"
            return candidate

        note = 1
        while f"[^{note}]" in text:
            note += 1
        for title, entries in [
            ("Форматирование", self.formats + [
                ("Код", "`", "код", "`"), ("Цитата", "> ", "Цитата", ""),
                ("Нумерованный список", "1. ", "Пункт", ""),
                ("Подстрочный индекс", "<sub>", "индекс", "</sub>"),
                ("Надстрочный индекс", "<sup>", "индекс", "</sup>")]),
            ("Элементы документа", [
                ("Заголовок 3", "### ", "Заголовок", ""),
                ("Заголовок 4", "#### ", "Заголовок", ""),
                ("Раздел с меткой", "# ", "Название", " {#" + unique("sec:section") + "}"),
                ("Приложение", "# ", "Название", " {#" + unique("app:data") + " .informative}"),
                ("Таблица с подписью", "", "Название", "\n{: #" + unique("tab:data") + "}\n\n" + self.table),
                ("Метка рисунка", "{#fig:", unique("fig:image")[4:], "}"),
                ("Сноска", f"[^{note}]\n\n[^{note}]: ", "Текст сноски", ""),
                ("Листинг", "```\n", "Код", "\n```"),
                ("Mermaid", "```mermaid\n", "flowchart TD\n A --> B", "\n```"),
                ("Содержание", "", "[TOC]", "")]),
        ]:
            group = menu.addMenu(title)
            for label, before, default, after in entries:
                group.addAction(label, lambda checked=False, a=before, b=default, c=after:
                                self.insert(a, b, c))
        menu.exec(self.edit.viewport().mapToGlobal(point))
        menu.deleteLater()

    def error(self, exc):
        QMessageBox.warning(self, "СТО", str(exc))

    def discard(self):
        return (not self.edit.document().isModified() or
                QMessageBox.question(self, "Черновик", "Отбросить несохранённые изменения?",
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
                == QMessageBox.Yes)

    def watch_document(self):
        # Atomic saves replace the inode and Qt stops watching the old file.
        current = self.watcher.files()
        target = str(self.path) if self.path else None
        for name in current:
            if name != target:
                self.watcher.removePath(name)
        if target and target not in current and self.path.is_file():
            self.watcher.addPath(target)

    def load(self, path, text, revision):
        self.scroll_sync.pause()
        if self.path != path:
            self.clear_preview()
            self.scroll_sync.saved_fraction = 0
        self.project.set_root(path)
        self.path, self.revision = path, revision
        self.watch_document()
        self.mcp.refresh()
        self.notice.clear()
        self.edit.setPlainText(text)
        self.title()

    def new(self):
        if self.discard():
            self.load(None, "", None)

    def open_file(self):
        name = QFileDialog.getOpenFileName(self, "Открыть", "", FILTER)[0]
        if name:
            self.open_path(name)

    def reload(self):
        if self.path:
            self.open_path(self.path)

    def open_path(self, name):
        if self.discard():
            try:
                path = markdown_path(name)
                self.load(path, *read(path))
            except (OSError, ValueError) as exc:
                self.error(exc)

    def sync(self):
        if not self.path or QApplication.activeModalWidget() or QApplication.activePopupWidget():
            return
        self.watch_document()
        try:
            text, revision = read(self.path)
        except (OSError, ValueError):
            self.notice.setText("Файл недоступен • сохраните копию")
            return
        self.notice.clear()
        if revision != self.revision:
            if self.edit.document().isModified():
                self.notice.setText("Файл изменён извне • сохраните копию или нажмите F5")
            else:
                cursor = self.edit.textCursor()
                anchor, position = cursor.anchor(), cursor.position()
                scroll = self.edit.verticalScrollBar().value()
                self.load(self.path, text, revision)
                cursor = self.edit.textCursor()
                end = self.edit.document().characterCount() - 1
                cursor.setPosition(min(anchor, end))
                cursor.setPosition(min(position, end), QTextCursor.KeepAnchor)
                self.edit.setTextCursor(cursor)
                self.edit.verticalScrollBar().setValue(scroll)
                # The external writer already saved a complete revision.
                self.render()

    def save(self):
        if self.path:
            self.store(self.path, self.revision)
        else:
            self.save_as()

    def save_as(self):
        name = QFileDialog.getSaveFileName(self, "Сохранить в новый файл", "", FILTER)[0]
        if name:
            try:
                path = markdown_path(name if Path(name).suffix else name + ".md")
                if path.exists() and path != self.path:
                    raise ValueError("Для копии выберите свободное имя.")
                self.store(path, self.revision if path == self.path else None)
            except (ValueError, OSError) as exc:
                self.error(exc)

    def store(self, path, revision):
        try:
            text = self.edit.toPlainText()
            prefix = MARKDOWN_HEADER if revision is None and not text.startswith(MARKDOWN_HEADER.strip()) else ""
            self.revision = write(path, prefix + text, revision)
            if prefix:
                QTextCursor(self.edit.document()).insertText(prefix)
        except (ValueError, OSError) as exc:
            return self.error(exc)
        self.project.set_root(path)
        self.path = path
        self.watch_document()
        self.mcp.refresh()
        self.edit.document().setModified(False)
        self.title()
        self.notice.clear()
        self.changed()

    def changed(self):
        self.sync_type()
        self.scroll_sync.pause()
        self.ready = False
        self.statusBar().showMessage("Предпросмотр устарел")
        self.delay.start()

    def render(self):
        self.delay.stop()
        if self.process.state() != QProcess.NotRunning:
            self.render_pending = True
            return
        self.render_pending = False
        self.ready = False
        self.scroll_sync.pause()
        text = self.edit.toPlainText()
        if not text.strip() and not self.flags["--full"].isChecked():
            self.clear_preview()
            self.statusBar().showMessage("Пустой документ")
            return
        base = self.path.parent if self.path else Path.cwd()
        try:
            self.build = TemporaryDirectory(prefix=".sto-preview-", dir=base,
                                            ignore_cleanup_errors=True)
            folder = Path(self.build.name)
            snapshot = folder / "draft.md"
            snapshot.write_text(text, encoding="utf-8")
        except OSError as exc:
            self.discard_build()
            self.preview_error(f"Не удалось сохранить файлы предпросмотра в {base}\n{exc}")
            return
        args = [flag for flag, box in self.flags.items() if box.isEnabled() and box.isChecked()]
        if self.kind.currentData() not in ("course", "lab", None) and "--full" not in args:
            args.extend(["--pdf-parts", "note"])
        if "--toc" not in args:
            args.append("--no-toc")
        self.statusBar().setToolTip("")
        self.statusBar().showMessage("Сборка PDF…")
        self.process.start(sys.executable, [str(CONVERTER), str(snapshot),
                                           "--base-dir", str(base),
                                           "-o", str(folder / "preview.pdf"), "--preview-map",
                                           str(folder / "preview.json"), *args])

    @staticmethod
    def cleanup(workspace):
        if workspace is not None:
            try:
                workspace.cleanup()
            except OSError:
                # The folder may already have been removed or locked externally.
                pass

    def discard_build(self):
        self.cleanup(self.build)
        self.build = None

    def clear_preview(self):
        self.pdf.close()
        self.cleanup(self.preview)
        self.preview = None

    def preview_error(self, message):
        self.statusBar().showMessage(message.splitlines()[0])
        self.statusBar().setToolTip(message)

    def process_error(self, error):
        if error == QProcess.FailedToStart:
            self.discard_build()
            self.preview_error(f"Не удалось запустить конвертер\n{self.process.errorString()}")
            if self.render_pending:
                self.render()

    def finished(self, code, status):
        errors = bytes(self.process.readAllStandardError()).decode(errors="replace").strip()
        self.process.readAllStandardOutput()
        if self.delay.isActive() or self.render_pending:
            self.discard_build()
            if not self.delay.isActive():
                self.render()
            return
        if code or status != QProcess.NormalExit:
            self.discard_build()
            self.clear_preview()
            self.preview_error(errors or "Ошибка сборки PDF")
            return
        folder = Path(self.build.name)
        self.clear_preview()
        self.ready = self.pdf.load(str(folder / "preview.pdf")) == QPdfDocument.Error.None_
        if self.ready:
            self.preview, self.build = self.build, None
            self.scroll_sync.loaded(folder / "preview.json")
            self.statusBar().setToolTip("")
            self.statusBar().showMessage(f"PDF • страниц: {self.pdf.pageCount()}")
        else:
            self.pdf.close()
            self.discard_build()
            self.preview_error(f"Не удалось открыть PDF\n{folder / 'preview.pdf'}")

    def export(self):
        text = self.edit.toPlainText()
        base = self.path.parent if self.path else Path.cwd()
        try:
            names = proposed_names(text)
            lab = self.kind.currentData() == "lab"
            options = ExportOptions(self, lab=lab, sheets="drawings" in names, course="ul" in names)
            options.duplex.setChecked(not lab and self.flags["--duplex"].isChecked())
            accepted = options.exec()
            fmt = options.format_box.currentText()
            names = {key: str(Path(name).with_suffix("." + fmt.lower())) for key, name in names.items()}
            parts = options.selected()
            split = options.separate.isChecked()
            duplex = options.duplex.isChecked()
            options.deleteLater()
            if not accepted:
                return
            targets = choose_targets(self, base, names, parts, split)
            if not targets:
                return
            flags = ["--toc" if not lab and self.flags["--toc"].isChecked() else "--no-toc"]
            if duplex:
                flags.append("--duplex")
            if self.flags["--strict-refs"].isChecked():
                flags.append("--strict-refs")
            if build_export(self, CONVERTER, text, base, flags, parts, targets):
                result = next(iter(targets.values()))
                message = str(result) if len(targets) == 1 else f"{len(targets)} {fmt} • {result.parent}"
                self.statusBar().showMessage(f"Сохранено • {message}")
        except (OSError, ValueError) as exc:
            self.error(exc)

    def closeEvent(self, event):
        if not self.discard():
            event.ignore()
            return
        self.delay.stop()
        self.watch.stop()
        self.disk_delay.stop()
        self.watcher.blockSignals(True)
        self.render_pending = False
        self.mcp.timer.stop()
        self.scroll_sync.pause()
        if self.process.state() != QProcess.NotRunning:
            self.process.blockSignals(True)
            self.process.kill()
            self.process.waitForFinished()
        self.clear_preview()
        self.discard_build()
        event.accept()


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = Editor()
    window.show()
    if len(sys.argv) > 1:
        window.open_path(sys.argv[1])
    sys.exit(app.exec())
