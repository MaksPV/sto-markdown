from importlib.util import find_spec
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from inputs import extract_inputs
from work_types import document_type

SAMPLE = (ROOT / "samples/lab.md").read_text(encoding="utf-8")


class LabTest(unittest.TestCase):
    def test_types(self):
        self.assertEqual(document_type({}), "course")
        for bad in ["labs", 0, None, []]:
            with self.assertRaises(ValueError):
                document_type({"document_type": bad})

    def test_pdf(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "lab.md"
            pdf = src.with_suffix(".pdf")
            cmd = [sys.executable, ROOT / "src/main.py", src]
            for number, phrase in [("1, 2", "лабораторным работам"), ("3", "лабораторной работе")]:
                src.write_text(SAMPLE.replace("1, 2", number), encoding="utf-8")
                subprocess.run(cmd + ["--full"], check=True)
                text = subprocess.check_output(["pdftotext", "-layout", pdf, "-"], text=True)
                title, body = text.strip().split("\f")
                self.assertIn(phrase, title)
                self.assertIn("Проверила", title)
                self.assertIn("Этап III", body)
                self.assertTrue(body.strip().endswith("2"))
                self.assertNotIn("СОДЕРЖАНИЕ", text)
                self.assertNotIn("ТГТУ.", text)
            before = pdf.read_bytes()
            src.write_text(SAMPLE.replace('"lab"', '"invalid"'), encoding="utf-8")
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("document_type", result.stderr)
            self.assertEqual(pdf.read_bytes(), before)

    @unittest.skipUnless(all(find_spec(m) for m in ("PySide6", "mcp", "filelock")), "Install requirements-editor.txt")
    def test_select_template(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from editor import QApplication, Editor, MARKDOWN_HEADER
        from work_types import template_body
        app = QApplication.instance() or QApplication([])
        window = Editor()
        try:
            def choose(kind):
                window.kind.activated.emit(window.kind.findData(kind))
                text = window.edit.toPlainText()
                self.assertEqual(extract_inputs(text)[1]["document_type"], kind)
                return text

            # Курсовая выбрана по умолчанию, повторный выбор создаёт структуру.
            course = choose("course")
            self.assertIn(template_body("course"), course)
            self.assertEqual(choose("course"), course)
            for kind in ("diploma", "lab", "course"):
                self.assertEqual(extract_inputs(choose(kind))[0].strip(), template_body(kind))
            window.edit.undo()
            self.assertEqual(window.kind.currentData(), "lab")
            window.edit.appendPlainText("Мои результаты")
            edited = extract_inputs(window.edit.toPlainText())[0].strip()
            self.assertEqual(extract_inputs(choose("diploma"))[0].strip(), edited)
            source = MARKDOWN_HEADER + '```sto-metadata\n{"author":"Иванов"}\n```\n\n```sto-bibliography\n{}\n```'
            window.edit.setPlainText(source)
            for kind in ("diploma", "course", "lab"):
                text = choose(kind)
                self.assertTrue(text.startswith(MARKDOWN_HEADER))
                self.assertEqual(text.count("sto-bibliography"), 1)
                self.assertEqual(extract_inputs(text)[1]["author"], "Иванов")
                self.assertEqual(extract_inputs(text)[0].removeprefix(MARKDOWN_HEADER).strip(), template_body(kind))
        finally:
            window.edit.document().setModified(False)
            window.close()

    @unittest.skipUnless(all(find_spec(m) for m in ("PySide6", "mcp", "filelock")), "Install requirements-editor.txt")
    def test_editor(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from editor import QApplication, Editor
        from editor_export import ExportOptions, proposed_names
        app = QApplication.instance() or QApplication([])
        window = Editor()
        try:
            window.select_type(window.kind.findData("lab"))
            text = window.edit.toPlainText()
            self.assertIn("# Цель работы", text)
            self.assertEqual(window.kind.currentData(), "lab")
            self.assertFalse(window.flags["--full"].isEnabled())
            self.assertEqual(ExportOptions(window, lab=True).selected(), ["title", "note"])
            self.assertEqual(set(proposed_names(text)), {"title", "note"})
            window.edit.setPlainText(SAMPLE.replace('"lab"', '"diploma"'))
            self.assertTrue(window.flags["--full"].isEnabled())
            self.assertTrue(window.details_action.isEnabled())
            window.select_type(window.kind.findData("course"))
            self.assertEqual(extract_inputs(window.edit.toPlainText())[1]["author"], "Иванов И.И.")
            self.assertTrue(window.flags["--full"].isEnabled())
            window.edit.undo()
            self.assertEqual(window.kind.currentData(), "diploma")
            window.edit.setPlainText("# Старый файл")
            self.assertEqual(window.kind.currentData(), "course")
        finally:
            window.edit.document().setModified(False)
            window.close()
