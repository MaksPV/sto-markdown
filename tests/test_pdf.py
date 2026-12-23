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
    def test_table_fragments(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "tables.md"
            source.write_text(
                "Показатели\n{: #tab:long}\n\n| Параметр | Значение |\n|---|---|\n"
                + "".join(f"| Позиция | {n} |\n" for n in range(110))
                + "\nСводка\n{: #tab:short}\n\n| Итог | Число |\n|---|---|\n| Всего | 110 |\n",
                encoding="utf-8",
            )
            subprocess.run([sys.executable, SCRIPT, source], check=True, stdout=subprocess.PIPE)
            text = subprocess.check_output(
                ["pdftotext", "-layout", source.with_suffix(".pdf"), "-"], encoding="utf-8"
            )
            parts = [page for page in text.split("\f") if "Параметр" in page]
            self.assertGreaterEqual(len(parts), 3)
            self.assertIn("Таблица 1", parts[0])
            self.assertEqual(text.count("Показатели"), 1)
            for page in parts[1:-1]:
                self.assertIn("Продолжение таблицы 1", page)
            self.assertIn("Окончание таблицы 1", parts[-1])
            self.assertEqual(text.count("Окончание таблицы"), 1)
            self.assertEqual(text.count("Позиция"), 110)
            self.assertEqual(text.count("Таблица 2"), 1)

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

    def test_course_assignment(self):
        fields = dict(SAMPLE, graphics="Схема навигации", deadline="", year="2026",
                      initial_data="Учебные материалы и учебное электронное пособие по переводу",
                      questions=[f"Разработать раздел {n}" for n in range(1, 8)])
        for flags in ([], ["--assignment-duplex"]):
            with self.subTest(flags=flags):
                page, = self.generate("--pdf-parts", "assignment", *flags, metadata=fields)
                self.assertNotIn("графического материала", page)
                self.assertNotIn("Схема навигации", page)
                self.assertIn("«____» ______________ 2026 г.", page)
                self.assertIn("7 Разработать раздел 7", page)
                self.assertIn("Задание принял", page)

    def test_assignment_duplex(self):
        fields = dict(SAMPLE, document_type="course_project", graphics="Схема навигации")
        _, front, back, toc, *_ = self.generate("--full", "--assignment-duplex", metadata=fields)
        self.assertIn("КП ТЭ-ЗД", front)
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


class CodeStyle(unittest.TestCase):
    def test_inline_and_block_code_styles(self):
        from main import md_to_html, render, STYLES_DIR
        from weasyprint.text.fonts import FontConfiguration

        html = md_to_html("Текст с `inline_marker`.\n\n```python\nblock_marker = 1\n```")
        # Python-Markdown adds a wrapper instead when Pygments is installed.
        html += '<div class="codehilite"><pre><code>wrapped_marker</code></pre></div>'
        css = (STYLES_DIR / "tgtu_style_framed.css").read_text(encoding="utf-8")
        page = render(html, css, str(ROOT), FontConfiguration()).pages[0]
        boxes = list(page._page_box.descendants())

        def text(value):
            return next(box for box in boxes if getattr(box, "text", "") == value)

        inline = text("inline_marker")
        self.assertEqual(inline.style["font_family"], text("Текст с ").style["font_family"])
        self.assertEqual(inline.style["font_style"], "italic")
        inline_box = next(box for box in boxes if inline in getattr(box, "children", ()))
        self.assertEqual(inline_box.border_top_width, 0)
        self.assertEqual(inline_box.style["background_color"].alpha, 0)
        for marker in ("block_marker", "wrapped_marker"):
            box = next(item for item in boxes if getattr(item, "text", "").startswith(marker))
            self.assertEqual(box.style["font_family"][0], "Consolas")
            self.assertAlmostEqual(box.style["font_size"], 10 * 96 / 72)
            self.assertEqual(box.style["font_style"], "normal")

        framed = [box for box in boxes if box.element is not None
                  and box.element.get("class") == "codehilite"
                  and getattr(box, "border_top_width", 0) > 0]
        self.assertEqual(len(framed), 2)
        for box in framed:
            self.assertEqual(box.style["background_color"].alpha, 0)
