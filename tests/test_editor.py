import os
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from PySide6.QtTest import QTest
    from editor import QApplication, Editor
    from md_document import read, write
except ModuleNotFoundError as exc:
    if exc.name not in ("mcp", "PySide6", "filelock"):
        raise
    raise unittest.SkipTest("Install requirements-editor.txt") from exc


class EditorTest(unittest.IsolatedAsyncioTestCase):
    def test_new_markdown_header(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "new.md"
            editor = Editor()
            editor.edit.setPlainText("# Глава")
            editor.store(path, None)
            editor.replace_block(0, 0, "```sto-metadata\n{}\n```\n")
            editor.save()
            text = path.read_text(encoding="utf-8")
            self.assertEqual(editor.edit.toPlainText(), text)
            self.assertTrue(text.startswith("<!-- PDF"))
            self.assertEqual(text.count("https://github.com/MaksPV/sto-markdown"), 1)
            self.assertIn("# Глава", text)
            editor.close()

    async def test_roundtrip(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "тест.md"
            path.write_text("# Глава\n\nТекст", encoding="utf-8")
            window = Editor()
            window.flags["--full"].setChecked(False)
            window.open_path(path)
            from unittest.mock import patch
            from mcp_config import configure, settings
            from mcp_status import connected
            home = patch.dict(os.environ, HOME=directory)
            home.start()
            self.addCleanup(home.stop)
            configure(path, "Codex")
            command = settings(path, "Codex")[-1]
            params = StdioServerParameters(command=command["command"], args=list(command["args"]),
                                           env={"HOME": directory})
            self.assertEqual(connected(path), [])
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                init = await client.initialize()
                self.assertIn("get_editing_guide", init.instructions)
                before = path.read_bytes()
                index = await client.call_tool("get_editing_guide", {})
                self.assertIn("replace_text", index.content[0].text)
                self.assertIn("bibliography", index.content[0].text)
                diagrams = await client.call_tool("get_editing_guide", {"topic": "diagrams"})
                self.assertIn("sto-flow", diagrams.content[0].text)
                invalid = await client.call_tool("get_editing_guide", {"topic": "../test"})
                self.assertTrue(invalid.isError)
                resource = await client.read_resource("sto://guide/editing")
                self.assertEqual(resource.contents[0].text, (ROOT / "docs/mcp-guide.md").read_text())
                prompt = await client.get_prompt("edit_sto", {"task": "Добавь таблицу"})
                self.assertIn("Добавь таблицу", prompt.messages[0].content.text)
                self.assertEqual(path.read_bytes(), before)
                result = await client.call_tool("read_document", {})
                self.assertEqual(connected(path), ["Codex"])
                self.assertFalse(connected(path.with_name("another.md")))
                window.mcp.refresh()
                self.assertIn("Codex", window.mcp.toolTip())
                revision = result.structuredContent["revision"]
                change = dict(old="Текст", new="Пример", revision=revision)
                self.assertFalse((await client.call_tool("replace_text", change)).isError)
                self.assertTrue((await client.call_tool("replace_text", change)).isError)
                for _ in range(200):
                    QTest.qWait(50)
                    if getattr(window, "ready", False) and "Пример" in window.pdf.getAllText(0).text():
                        break
                self.assertIn("Пример", window.edit.toPlainText())
                self.assertTrue(window.ready, window.statusBar().currentMessage())
                self.assertIn("Пример", window.pdf.getAllText(0).text())
                window.edit.insertPlainText("Черновик")
                stale = window.revision
                result = await client.call_tool("write_document",
                                                dict(revision=stale, text="# Итог"))
                self.assertFalse(result.isError)
                window.sync()
                self.assertIn("Черновик", window.edit.toPlainText())
                self.assertTrue(window.notice.text())
                with self.assertRaises(ValueError):
                    write(path, "Нельзя", stale)
            self.assertFalse(connected(path))
            window.edit.document().setModified(False)
            window.sync()
            self.assertEqual(window.edit.toPlainText(), "# Итог")
            for _ in range(300):
                QTest.qWait(50)
                if window.ready:
                    break
            self.assertTrue(window.ready, window.statusBar().currentMessage())
            self.assertGreater(window.pdf.pageCount(), 0)
            self.assertEqual(read(path)[0], "# Итог")
            window.close()


@unittest.skipUnless(os.environ.get("QT_QPA_PLATFORM"), "Requires Qt")
class WorkspaceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.window = Editor()
        self.window.watch.stop()
        self.assertTrue(self.window.flags["--full"].isChecked())
        self.window.flags["--full"].setChecked(False)

    def tearDown(self):
        self.window.edit.document().setModified(False)
        self.window.close()

    def test_create_and_cite_then_undo(self):
        from PySide6.QtCore import QTimer
        from editor_sources import Record
        from inputs import extract_inputs
        from main import md_to_html

        editor = self.window
        editor.edit.setPlainText("Аргумент. Вывод.")
        cursor = editor.edit.textCursor()
        cursor.setPosition(8)
        editor.edit.setTextCursor(cursor)

        def create():
            manager = self.app.activeModalWidget()
            card = Record(manager, "", {})
            card.key.setText("test")
            card.kind.setCurrentIndex(card.kind.findData("web"))
            card.fields["title"].setText("Справочник")
            card.fields["url"].setText("https://example.org")
            card.fields["accessed"].setText("10.10.2025")
            card.validate()
            manager.sources["test"] = card.result_record
            manager.refresh("test")
            manager.locator.setText("10–12")
            manager.cite()

        QTimer.singleShot(0, create)
        editor.sources()
        body, _, sources = extract_inputs(editor.edit.toPlainText())
        self.assertIn("Аргумент[@test, с. 10–12]. Вывод.", body)
        self.assertIn("Справочник", md_to_html(body, sources=sources, strict=True))
        editor.edit.undo()
        self.assertEqual(editor.edit.toPlainText(), "Аргумент. Вывод.")

    def test_diagrams(self):
        from diagrams import FENCES, prepare_diagrams
        from editor_diagrams import Diagram
        from inputs import parse_object
        from PySide6.QtCore import QTimer

        editor = self.window
        original = (ROOT / "samples/diagrams.md").read_text(encoding="utf-8")
        editor.edit.setPlainText(original)
        matches = list(FENCES.finditer(original))
        for match in matches:
            kind = match["lang"][4:]
            dialog = Diagram(editor, kind, parse_object(match["body"]))
            self.assertTrue(dialog.svg.renderer().isValid())
            self.assertTrue(dialog.save.isEnabled())
        match = matches[-1]

        def update():
            dialog = self.app.activeModalWidget()
            dialog.fields["caption"].setText("Новая подпись")
            dialog.tree.setCurrentItem(dialog.tree.topLevelItem(0).child(0))
            dialog.move(1)
            dialog.accept()

        QTimer.singleShot(0, update)
        editor.diagram("db", match)
        changed = editor.edit.toPlainText()
        self.assertEqual(changed[:match.start()], original[:match.start()])
        self.assertIn("Новая подпись", changed)
        self.assertEqual(len(prepare_diagrams(changed)[1]), len(matches))
        editor.edit.undo()
        self.assertEqual(editor.edit.toPlainText(), original)

    def test_drop(self):
        from PySide6.QtCore import QMimeData, QUrl, Qt, QPointF
        from PySide6.QtGui import QDropEvent
        from links import validate_links
        from main import md_to_html
        from PIL import Image

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            root.mkdir()
            path = root / "note.md"
            path.write_text("После", encoding="utf-8")
            self.window.open_path(path)
            image = root.parent / "Мой рисунок (1).png"
            Image.new("RGB", (10, 10)).save(image)
            local = root / "local.txt"
            local.write_text("attachment")
            data = QMimeData()
            data.setUrls([QUrl.fromLocalFile(str(f)) for f in [image, local]])
            event = QDropEvent(QPointF(1, 1), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
            self.window.edit.dropEvent(event)
            text = self.window.edit.toPlainText()
            self.assertTrue(event.isAccepted())
            self.assertTrue(text.startswith("![Мой рисунок (1)](attachments/"))
            self.assertIn("[local.txt](local.txt)После", text)
            validate_links(md_to_html(text), root)
            self.window.files([image], copy=True, insert=False)
            self.assertEqual(len(list((root / "attachments").iterdir())), 2)
            self.assertEqual((root / "attachments" / image.name).read_bytes(), image.read_bytes())

    def test_context_menu(self):
        from PySide6.QtCore import QTimer
        editor = self.window
        editor.show()
        editor.edit.setPlainText('```sto-bibliography\n{"one": "Книга"}\n```\n\nТекст ')
        cursor = editor.edit.textCursor()
        cursor.movePosition(cursor.MoveOperation.End)
        editor.edit.setTextCursor(cursor)

        def quick_cite():
            menu = self.app.activePopupWidget()
            menu.close()
            for action in menu.actions():
                if action.text() == "Быстрая цитата":
                    action.menu().actions()[0].trigger()
                    break

        QTimer.singleShot(0, quick_cite)
        editor.context_menu(editor.edit.cursorRect().center())
        self.assertTrue(editor.edit.toPlainText().endswith("Текст [@one]"))

    def test_connections(self):
        from editor_connections import Connections
        from mcp_config import CLIENTS, configure, entry, settings
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / "Имя с пробелами.md"
            path.write_text("# Глава")
            codex = root / ".codex/config.toml"
            codex.parent.mkdir()
            codex.write_text('# Note\nmodel = "x"\n')
            opencode = root / "opencode.jsonc"
            opencode.write_text('{// Note\n"mcp":{"servers":{"other":{"type":"local","command":["x"]},}},}')
            self.window.open_path(path)
            dialog = Connections(self.window)
            for check, *_ in dialog.rows.values():
                check.setChecked(True)
            dialog.apply(False)
            for client in CLIENTS:
                config, raw, _, _, _, current = settings(path, client)
                self.assertEqual(current, entry(client, path))
                configure(path, client)
                self.assertEqual(config.read_bytes(), raw)
                other = root / "other.md"
                configure(other, client)
                self.assertEqual(settings(other, client)[-1], entry(client, other))
                configure(other, client, remove=True)
                self.assertIsNone(settings(other, client)[-1])
            self.assertIn('# Note', codex.read_text())
            self.assertIn('// Note', opencode.read_text())
            self.assertIn('"other"', opencode.read_text())
            configure(path, "OpenCode", legacy=True)
            self.assertIn("sto", settings(path, "OpenCode", True)[3]["mcp"])
            conflict = root / ".mcp.json"
            for content in ['{"mcpServers":{"sto":{"command":"other"}}}', '{invalid']:
                conflict.write_text(content)
                with self.assertRaises(ValueError):
                    configure(path, "Claude Code")
                self.assertEqual(conflict.read_text(), content)

    def test_live_preview_after_external_saves(self):
        # The polling fallback is disabled in setUp. Only filesystem events drive reloads.
        editor = self.window

        def wait_until(predicate):
            for _ in range(300):
                QTest.qWait(40)
                if predicate():
                    return
            self.fail(editor.statusBar().currentMessage())

        def shows(word):
            return editor.ready and word in editor.pdf.getAllText(0).text()

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "работа.md"
            path.write_text("# Глава\n\nНачало")
            editor.open_path(path)
            wait_until(lambda: shows("Начало"))
            first = write(path, "# Глава\n\nВерсия", editor.revision)
            wait_until(lambda: editor.revision == first)
            self.assertIn("Начало", editor.pdf.getAllText(0).text())
            write(path, "# Глава\n\nРезультат", first)
            wait_until(lambda: shows("Результат"))
            path.write_text("# Глава\n\nПроверка")
            wait_until(lambda: shows("Проверка"))
            editor.edit.appendPlainText("Черновик")
            path.write_text("# Глава\n\nИзменения")
            wait_until(lambda: bool(editor.notice.text()))
            wait_until(lambda: shows("Черновик"))
            self.assertIn("Черновик", editor.edit.toPlainText())
            self.assertEqual(path.read_text(), "# Глава\n\nИзменения")

    def test_search_shortcuts_and_replace_undo(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QKeySequence, QTextCursor

        editor = self.window
        editor.show()
        source = "🐈 Текст текст\n\nЕщё текст"
        editor.edit.setPlainText(source)
        editor.edit.moveCursor(QTextCursor.MoveOperation.Start)
        editor.edit.setFocus()
        QTest.qWait(20)
        QTest.keySequence(editor.edit, QKeySequence(QKeySequence.StandardKey.Find))
        self.assertTrue(editor.search.query.hasFocus())
        editor.search.query.setText("текст")
        editor.search.search_from_cursor()
        self.assertEqual(editor.edit.textCursor().selectedText(), "Текст")
        QTest.keyClick(editor.search.query, Qt.Key.Key_F3, Qt.KeyboardModifier.ShiftModifier)
        self.assertGreater(editor.edit.textCursor().selectionStart(), 15)
        QTest.keyClick(editor.search.query, Qt.Key.Key_F3)
        self.assertEqual(editor.edit.textCursor().selectionStart(), 3)
        QTest.keyClick(editor.search.query, Qt.Key.Key_Escape)
        self.assertFalse(editor.search.isVisible())
        replace_key = QKeySequence(QKeySequence.StandardKey.Replace)
        QTest.keySequence(editor.edit, replace_key if not replace_key.isEmpty() else QKeySequence("Ctrl+H"))
        self.assertTrue(editor.search.replacement_row.isVisible())
        editor.search.query.setText("текст")
        editor.search.match_case.setChecked(True)
        editor.search.replacement.setText("текст+")
        editor.search.replace_all()
        self.assertEqual(editor.edit.toPlainText(), "🐈 Текст текст+\n\nЕщё текст+")
        editor.edit.undo()
        self.assertEqual(editor.edit.toPlainText(), source)

    def test_markdown_highlight_and_source_zoom(self):
        from PySide6.QtGui import QKeySequence

        editor = self.window
        editor.show()
        editor.edit.setFocus()
        source = "# Заголовок\n\n```sto-flow\n# строка кода\n```\nобычный текст"
        editor.edit.setPlainText(source)
        editor.highlighter.rehighlight()
        document = editor.edit.document()
        self.assertTrue(document.firstBlock().layout().formats())
        self.assertGreater(document.findBlockByNumber(3).userState(), 0)
        self.assertFalse(document.lastBlock().layout().formats())
        QTest.qWait(20)
        size = editor.edit.font().pointSize()
        QTest.keySequence(editor.edit, QKeySequence("Ctrl+="))
        self.assertEqual(editor.edit.font().pointSize(), size + 1)
        QTest.keySequence(editor.edit, QKeySequence("Ctrl+0"))
        self.assertEqual(editor.edit.font().pointSize(), size)
        self.assertEqual(editor.edit.toPlainText(), source)

    def test_course_questions_without_graphics(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QLabel, QPlainTextEdit
        from inputs import extract_inputs

        editor = self.window
        editor.edit.setPlainText('```sto-metadata\n{"graphics": "Схема", "questions": ["Анализ"]}\n```')
        labels = []

        def edit_questions():
            dialog = self.app.activeModalWidget()
            labels.extend(label.text() for label in dialog.findChildren(QLabel))
            items = dialog.findChild(QPlainTextEdit)
            if items:
                items.insertPlainText("1. ")
            dialog.accept()

        QTimer.singleShot(0, edit_questions)
        editor.metadata()
        self.assertNotIn("Перечень графического материала", labels)
        data = extract_inputs(editor.edit.toPlainText())[1]
        self.assertEqual(data["graphics"], "Схема")
        self.assertEqual(data["questions"], ["1. Анализ"])

    def test_export_docx_draft(self):
        from unittest.mock import patch
        from PySide6.QtCore import QTimer
        from docx import Document

        editor = self.window
        editor.edit.setPlainText("# Глава\n\nНесохранённый текст.")

        def select_word():
            options = self.app.activeModalWidget()
            options.format_box.setCurrentText("DOCX")
            options.parts["title"].setChecked(False)
            options.parts["assignment"].setChecked(False)
            options.accept()

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "Черновик.docx"
            QTimer.singleShot(0, select_word)
            with patch("editor.choose_targets", return_value={"combined": target}) as choose:
                editor.export()
            self.assertTrue(choose.call_args.args[2]["note"].endswith("-ПЗ.docx"))
            self.assertIn("Несохранённый текст.", [p.text for p in Document(target).paragraphs])

    def test_export_selected_pdf_parts(self):
        from unittest.mock import patch
        from PySide6.QtCore import QTimer
        from PySide6.QtPdf import QPdfDocument

        editor = self.window
        editor.flags["--full"].setChecked(True)
        editor.edit.setPlainText(
            '```sto-metadata\n{"doc_designation": "ТГТУ.09.03.01.999 КР ТЭ-ПЗ"}\n```\n\n# Глава\n\nПример.')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            editor.render()
            for _ in range(250):
                QTest.qWait(40)
                if editor.ready:
                    break
            self.assertTrue(editor.ready, editor.statusBar().toolTip())
            self.assertIn("КУРСОВАЯ", editor.pdf.getAllText(0).text())
            self.assertIn("ЗАДАНИЕ", editor.pdf.getAllText(1).text())

            def select_separate():
                options = self.app.activeModalWidget()
                options.separate.setChecked(True)
                options.accept()

            def targets(parent, base, names, parts, split):
                return {part: root / names[part] for part in parts}

            QTimer.singleShot(0, select_separate)
            with patch("editor.choose_targets", side_effect=targets) as choose:
                editor.export()
            _, _, names, parts, split = choose.call_args.args
            self.assertTrue(split)
            self.assertEqual(parts, ["title", "assignment", "note"])
            expected = {"title": ("ТЛ", "КУРСОВАЯ"), "assignment": ("ЗД", "ЗАДАНИЕ"),
                        "note": ("ПЗ", "ГЛАВА")}
            for part, (suffix, marker) in expected.items():
                with self.subTest(part=part):
                    self.assertEqual(names[part], f"ТГТУ.09.03.01.999 КР ТЭ-{suffix}.pdf")
                    pdf = QPdfDocument()
                    self.assertEqual(pdf.load(str(root / names[part])), QPdfDocument.Error.None_)
                    try:
                        self.assertIn(marker, pdf.getAllText(pdf.pageCount() - 1).text())
                    finally:
                        pdf.close()

            def select_forms():
                options = self.app.activeModalWidget()
                options.parts["note"].setChecked(False)
                options.accept()

            combined = root / "forms.pdf"
            QTimer.singleShot(0, select_forms)
            with patch("editor.choose_targets", return_value={"combined": combined}) as choose:
                editor.export()
            self.assertEqual(choose.call_args.args[-2:], (["title", "assignment"], False))
            pdf = QPdfDocument()
            self.assertEqual(pdf.load(str(combined)), QPdfDocument.Error.None_)
            try:
                self.assertEqual(pdf.pageCount(), 2)
                self.assertIn("КУРСОВАЯ", pdf.getAllText(0).text())
                self.assertIn("ЗАДАНИЕ", pdf.getAllText(1).text())
            finally:
                pdf.close()

    def test_formula_insert_and_edit(self):
        from PySide6.QtCore import QTimer
        from PySide6.QtGui import QTextCursor
        from editor_formula import formulas
        from main import md_to_html

        editor = self.window
        editor.edit.setPlainText("# Расчёт\n")
        editor.edit.moveCursor(QTextCursor.End)
        checks = []

        def insert_formula():
            dialog = self.app.activeModalWidget()
            dialog.key.setText("rate")
            dialog.expression.setPlainText(
                'v = <span class="frac"><span>s</span><span>t<sub>1</sub></span></span>')
            dialog.refresh()
            checks.append(dialog.document.pageCount())
            checks.append(dialog.save.isEnabled())
            dialog.accept()

        QTimer.singleShot(0, insert_formula)
        editor.formula()
        self.assertEqual(checks, [1, True])
        editor.edit.appendPlainText("См. [@eq:rate].")
        [(start, _, _, key)] = list(formulas(editor.edit.toPlainText()))
        self.assertEqual(key, "rate")
        cursor = QTextCursor(editor.edit.document().findBlockByNumber(start))
        editor.edit.setTextCursor(cursor)

        def edit_formula():
            dialog = self.app.activeModalWidget()
            checks.append(dialog.key.isReadOnly())
            dialog.expression.setPlainText("v = s / t")
            dialog.refresh()
            dialog.accept()

        QTimer.singleShot(0, edit_formula)
        editor.formula()
        self.assertTrue(checks[-1])
        html = md_to_html(editor.edit.toPlainText(), strict=True)
        self.assertIn("v = s / t", html)
        self.assertIn('href="#eq:rate"', html)

    def test_preview_with_invalid_system_temp(self):
        from unittest.mock import patch

        editor = self.window
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory) / "Курсовая работа"
            project.mkdir()
            attachment = project / "файл.txt"
            attachment.write_text("test", encoding="utf-8")
            path = project / "записка.md"
            path.write_text("# Глава\n\nНачало [вложение](файл.txt)", encoding="utf-8")
            invalid_temp = project / "not-a-directory"
            invalid_temp.write_text("", encoding="utf-8")

            def wait_for_preview(text):
                for _ in range(250):
                    QTest.qWait(40)
                    if editor.ready and text in editor.pdf.getAllText(0).text():
                        return
                self.fail(editor.statusBar().toolTip() or editor.statusBar().currentMessage())

            with patch.object(tempfile, "tempdir", str(invalid_temp)):
                editor.open_path(path)
                wait_for_preview("Начало")
                first = Path(editor.preview.name)
                self.assertEqual(first.parent, project)
                self.assertTrue((first / "preview.json").is_file())
                editor.edit.appendPlainText("Обновление")
                wait_for_preview("Обновление")
                self.assertFalse(first.exists())
                second = Path(editor.preview.name)
                editor.edit.document().setModified(False)
                self.assertTrue(editor.close())
                self.assertFalse(second.exists())

    def test_preview_scroll(self):
        from PySide6.QtCore import Qt
        from PySide6.QtGui import QTextCursor

        window = self.window
        window.show()
        window.edit.setPlainText("\n\n\\newpage\n\n".join(
            f"# Глава {i}\n\n" + "\n\n".join(
                f"Параграф {i} {j} проверка текста редактора." for j in range(10))
            for i in range(8)))
        sync = window.scroll_sync

        def render():
            for _ in range(300):
                QTest.qWait(50)
                if sync.available():
                    return
            self.fail(window.statusBar().currentMessage())

        render()
        self.assertEqual(window.pdf.pageCount(), 8)
        self.assertGreater(len(sync.anchors), 70)
        sync.source.setValue(sync.source.maximum())
        self.assertEqual(sync.preview.value(), sync.preview.maximum())
        sync.preview.setValue(0)
        self.assertEqual(sync.source.value(), 0)
        window.edit.setFocus()
        window.edit.setTextCursor(QTextCursor(window.edit.document().findBlockByNumber(120)))
        self.assertAlmostEqual(sync.preview.value() / sync.preview.maximum(), .65, delta=.06)
        before = sync.preview.value()
        render()
        self.assertAlmostEqual(sync.preview.value(), before, delta=5)
        sync.preview.setValue(sync.preview.maximum() // 3)
        self.assertEqual(window.edit.textCursor().blockNumber(), 120)
        self.assertLess(sync.source.value(), sync.source.maximum() // 2)
        QTest.mouseDClick(window.view.viewport(), Qt.LeftButton)
        self.assertLess(window.edit.textCursor().blockNumber(), 90)
        sync.setChecked(False)
        sync.preview.setValue(0)
        self.assertGreater(sync.source.value(), 0)
        sync.source.setValue(sync.source.maximum())
        self.assertEqual(sync.preview.value(), 0)
        sync.setChecked(True)
        self.assertEqual(sync.preview.value(), sync.preview.maximum())


class GuideTest(unittest.TestCase):
    def test_examples(self):
        import re
        from editor_mcp import guide
        from inputs import extract_inputs
        from main import md_to_html

        for topic in ("example", "tables", "text", "bibliography"):
            with self.subTest(topic=topic):
                example = re.search(r"^(`{3,4})markdown\n(.*?)^\1$", guide(topic), re.M | re.S)
                body, _, sources = extract_inputs(example[2])
                self.assertTrue(md_to_html(body, sources=sources, strict=True))
        diagrams = re.findall(r"^```sto-.*?^```$", guide("diagrams"), re.M | re.S)
        self.assertEqual(len(diagrams), 3)
        self.assertEqual(md_to_html("\n\n".join(diagrams)).count("<svg"), 3)
