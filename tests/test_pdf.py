"""Проверка итогового PDF через pdftotext из Poppler."""

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "src/main.py"
sys.path.insert(0, str(ROOT / "src"))
from inputs import extract_inputs

_, SAMPLE, _ = extract_inputs((ROOT / "samples/example.md").read_text(encoding="utf-8"))


@unittest.skipUnless(shutil.which("pdftotext"), "Требуется pdftotext")
class CoursePDF(unittest.TestCase):
    def generate(self, *args, metadata=None):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "Пример работы.md"
            source.write_text("# Введение\n\nТекст.\n\n\\newpage\n\n# Выводы", encoding="utf-8")
            cmd = [sys.executable, SCRIPT, source, *args]
            if metadata is not None:
                block = f"```sto-metadata\n{json.dumps(metadata)}\n```\n\n"
                source.write_text(block + source.read_text(encoding="utf-8"), encoding="utf-8")
            subprocess.run(cmd, check=True, stdout=subprocess.PIPE)
            text = subprocess.check_output(
                ["pdftotext", "-layout", source.with_suffix(".pdf"), "-"], encoding="utf-8"
            )
            return [page.strip() for page in text.split("\f") if page.strip()]

    def test_full(self):
        title, assignment, toc, intro, last = self.generate(
            "--full", "--toc", "--group", "БВТ999", metadata=SAMPLE
        )
        self.assertIn("КУРСОВАЯ РАБОТА", title)
        self.assertIn("БВТ999", title)
        self.assertIn("КР ТЭ-ТЛ", title)
        self.assertIn("КР ТЭ-ЗД", assignment)
        self.assertIn("5 Разработка мер защиты информации", assignment)
        for page in (title, assignment):
            self.assertTrue(page.startswith("Министерство"))
            self.assertNotIn("№ докум.", page)
        self.assertTrue(toc.startswith("3\n"))
        self.assertRegex(toc, r"Введение\s*\.+4")
        self.assertRegex(toc, r"Выводы\s*\.+5")
        self.assertRegex(toc, r"Пров\..*\s1\s+3\s*\n")
        for number, page in enumerate((intro, last), 2):
            self.assertTrue(page.startswith(f"{number + 2}\n"))
            self.assertRegex(page, rf"КР ТЭ-ПЗ\s+{number}\s*\n")

    def test_assignment_duplex(self):
        fields = dict(SAMPLE, graphics="Схема навигации")
        _, front, back, toc, *_ = self.generate("--full", "--assignment-duplex", metadata=fields)
        self.assertIn("КР ТЭ-ЗД", front)
        self.assertNotIn("Схема навигации", front)
        self.assertIn("Схема навигации", back)
        self.assertIn("Задание принял", back)
        self.assertTrue(toc.startswith("4\n"))

    def test_assignment_continuation(self):
        fields = SAMPLE.copy()
        fields.update(questions=["Тестовый вопрос"] * 25, agreed_by="И.И. Иванов",
                      doc_designation="ТГТУ.09.03.01.999 КР ДЭ-ПЗ")
        title, first, continuation, toc, intro, last = self.generate("--full", metadata=fields)
        self.assertIn("СОГЛАСОВАНО", title)
        self.assertIn("КР ДЭ-ЗД", first)
        self.assertIn("25 Тестовый вопрос", continuation)
        self.assertIn("Задание принял", continuation)
        self.assertTrue(toc.startswith("4\n"))
        self.assertTrue(intro.startswith("5\n"))
        self.assertIn("КР ДЭ-ПЗ", last)

    def test_optional_forms(self):
        for option, marker in [("--title-page", "КР ТЭ-ТЛ"), ("--assignment-page", "КР ТЭ-ЗД")]:
            with self.subTest(option=option):
                form, intro, last = self.generate(option, "--topic", "А & Б <В>")
                self.assertIn(marker, form)
                self.assertIn("А & Б <В>", form)
                self.assertTrue(intro.startswith("2\n"))
                self.assertTrue(last.startswith("3\n"))

    def test_offset_and_manual_break(self):
        intro, last = self.generate("--full", "--no-toc", "--page-offset", "3")[2:]
        self.assertTrue(intro.startswith("6\n"))
        self.assertTrue(last.startswith("7\n"))

    def test_note_only(self):
        intro, last = self.generate()
        self.assertTrue(intro.startswith("1\n"))
        self.assertIn("ВВЕДЕНИЕ", intro)
        self.assertIn("Листов", intro)
        self.assertIn("ВЫВОДЫ", last)
