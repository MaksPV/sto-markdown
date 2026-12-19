import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from diagrams import prepare_diagrams
from main import md_to_html


def fence(kind, **spec):
    return f"```sto-{kind}\n{json.dumps(spec)}\n```\n"


class Diagrams(unittest.TestCase):
    def test_status_and_numbering(self):
        for status in ("обязательное", "справочное", "(справочное)"):
            first = fence("flow", appendix="Д", status=status, steps=["Действие"])
            second = fence("flow", appendix="Д", steps=["Следующее действие"])
            body = md_to_html(first + second)
            self.assertEqual(body.count("ПРИЛОЖЕНИЕ Д<span>"), 1)
            self.assertIn(f'<span>({status.strip("()")})</span>', body)
            self.assertIn("Рисунок Д.2", body)

    def test_bad_status(self):
        with self.assertRaisesRegex(ValueError, "status"):
            prepare_diagrams(fence("flow", appendix="Б", status="неизвестно", steps=["Шаг"]))
        with self.assertRaisesRegex(ValueError, "разные статусы"):
            prepare_diagrams(fence("flow", appendix="Б", steps=["Шаг"]) +
                             fence("flow", appendix="Б", steps=["Шаг"], status="справочное"))

    def test_invalid_key(self):
        with self.assertRaisesRegex(ValueError, "строка 2.*Users.id"):
            prepare_diagrams("\n" + fence("db", tables={"Orders": ["FK owner bigint -> Users.id"]}))

    def test_inline_and_escaping(self):
        source = fence("flow", steps=["Проверка A & B", {"if": "X < Y?", "yes": [], "no": ["Заменить"]}])
        body, figures = prepare_diagrams(source)
        self.assertNotIn("ПРИЛОЖЕНИЕ", body)
        figure = ElementTree.fromstring(next(iter(figures.values())))
        self.assertIn("X < Y?", "".join(figure.itertext()))
        code = "````markdown\n" + source + "````"
        self.assertEqual(prepare_diagrams(code), (code, {}))

    @unittest.skipUnless(shutil.which("pdftotext"), "Требуется pdftotext")
    def test_appendix_immediately_after_toc(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "flow.md"
            source.write_text(fence("flow", appendix="А", steps=["Обработка"]), encoding="utf-8")
            subprocess.run([sys.executable, ROOT / "src/main.py", source, "--toc"],
                           check=True, stdout=subprocess.PIPE)
            text = subprocess.check_output(["pdftotext", "-layout", source.with_suffix(".pdf"), "-"],
                                           encoding="utf-8")
            toc, figure = [page for page in text.split("\f") if page.strip()]
            self.assertIn("СОДЕРЖАНИЕ", toc)
            self.assertIn("Рисунок А.1", figure)

    @unittest.skipUnless(shutil.which("pdftotext"), "Требуется pdftotext")
    def test_pdf_and_export(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "schemes.pdf"
            subprocess.run([sys.executable, ROOT / "src/main.py", ROOT / "samples/diagrams.md",
                            "--toc", "--full", "--svg-dir", tmp, "-o", pdf], check=True,
                           stdout=subprocess.PIPE)
            svgs = sorted(Path(tmp).glob("*.svg"))
            self.assertEqual(len(svgs), 5)
            roots = [ElementTree.parse(path).getroot() for path in svgs]
            self.assertEqual(len(roots[-1].findall("{*}circle")), 6)
            self.assertIn("rotate(-90)", roots[1][0].get("transform"))
            text = subprocess.check_output(["pdftotext", "-layout", pdf, "-"], encoding="utf-8")
            pages = [page.strip() for page in text.split("\f") if page.strip()]
            self.assertEqual(len(pages), 9)
            for letter, page in zip("АБВ", (5, 7, 9)):
                self.assertRegex(pages[2], rf"ПРИЛОЖЕНИЕ {letter}.*\.+{page}")
                self.assertIn("(справочное)" if letter == "В" else "(обязательное)", pages[page-1])
            for page, number in zip(pages[4:], ("А.1", "А.2", "Б.1", "Б.2", "В.1")):
                self.assertIn("Рисунок " + number, page)
                self.assertIn("ТЭ-ПЗ", page)
