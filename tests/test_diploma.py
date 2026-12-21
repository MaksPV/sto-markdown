"""Дипломная и бакалаврская работы. Проверка готовых страниц."""
from importlib.util import find_spec
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
SAMPLE = (ROOT / "samples/diploma.md").read_text(encoding="utf-8")


def pages(path):
    text = subprocess.check_output(["pdftotext", "-layout", path, "-"], text=True)
    return [" ".join(page.split()) for page in text.strip().split("\f")]


@unittest.skipUnless(shutil.which("pdftotext"), "Требуется Poppler")
class DiplomaTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.directory = Path(work.name)
        self.source = self.directory / "draft.md"
        self.cmd = [sys.executable, ROOT / "src/main.py", self.source, "--strict-refs"]

    def test_complete(self):
        self.source.write_text(SAMPLE, encoding="utf-8")
        subprocess.run(self.cmd + ["--assignment-duplex"], check=True)
        title, task, back, abstract, toc, intro, *_ = pages(self.source.with_suffix(".pdf"))
        self.assertIn("ДИПЛОМНАЯ РАБОТА", title)
        self.assertIn("ДР ТЭ-ТЛ", title)
        self.assertIn("Д.Д. Примеров", title)
        self.assertIn("НА ДИПЛОМНУЮ РАБОТУ", task)
        self.assertIn("ДР ТЭ-ЗД", task)
        self.assertIn("123 от 15.02.2026", task)
        self.assertIn("Структурная схема системы", back)
        self.assertIn("Задание принял", back)
        self.assertIn("АННОТАЦИЯ", abstract)
        self.assertNotIn("АННОТАЦИЯ", toc)
        self.assertIn("СОДЕРЖАНИЕ", toc)
        self.assertRegex(toc, r"ВВЕДЕНИЕ \.+6")
        self.assertIn("ВВЕДЕНИЕ", intro)
        self.assertIn("ДР ТЭ-ПЗ", intro)

    def test_bachelor(self):
        self.source.write_text(SAMPLE.replace('"diploma"', '"bachelor"'), encoding="utf-8")
        subprocess.run(self.cmd + ["--split-pdf", "-o", self.directory, "--no-toc"], check=True)
        title, = pages(self.directory / "title.pdf")
        task, back = pages(self.directory / "assignment.pdf")
        self.assertIn("БАКАЛАВРСКАЯ РАБОТА", title)
        self.assertIn("по направлению подготовки", title)
        self.assertIn("БР ТЭ-ТЛ", title)
        self.assertIn("Профиль", task)
        self.assertIn("НА БАКАЛАВРСКУЮ РАБОТУ", task)
        note = pages(self.directory / "note.pdf")
        self.assertNotIn("СОДЕРЖАНИЕ", " ".join(note))
        self.assertIn("ВВЕДЕНИЕ", note[1])

    def test_long_assignment(self):
        self.source.write_text(SAMPLE, encoding="utf-8")
        questions = ["--question=Самостоятельное задание " + str(i) for i in range(40)]
        subprocess.run(self.cmd + questions, check=True)
        output = self.source.with_suffix(".pdf")
        before = output.read_bytes()
        self.assertIn("Самостоятельное задание 39", " ".join(pages(output)))
        result = subprocess.run(self.cmd + questions + ["--assignment-duplex"], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(before, output.read_bytes())

    @unittest.skipUnless(all(find_spec(m) for m in ("PySide6", "mcp", "filelock")), "Install requirements-editor.txt")
    def test_preview(self):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        from PySide6.QtTest import QTest
        from editor import QApplication, Editor
        from editor_export import proposed_names
        app = QApplication.instance() or QApplication([])
        self.source.write_text(SAMPLE, encoding="utf-8")
        window = Editor()
        try:
            window.open_path(self.source)
            self.assertEqual(window.kind.currentData(), "diploma")
            self.assertIn("ДР ТЭ-ПЗ", proposed_names(SAMPLE)["note"])
            self.assertNotIn("КР", proposed_names(SAMPLE.replace("ДР ТЭ", "КР ТЭ"))["note"])
            for full, count in [(True, 8), (False, 4)]:
                window.flags["--full"].setChecked(full)
                window.render()
                for _ in range(250):
                    if window.ready:
                        break
                    QTest.qWait(50)
                self.assertTrue(window.ready, window.statusBar().currentMessage())
                self.assertEqual(window.pdf.pageCount(), count)
        finally:
            window.close()
