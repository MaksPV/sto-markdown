from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from inputs import extract_inputs
from links import validate_links
from main import md_to_html


class References(unittest.TestCase):
    def test_list_marker_has_no_extra_space(self):
        for separator in ("\n", "\n\n"):
            html = md_to_html("- Python" + separator + "- TypeScript")
            self.assertEqual(html.count("<li>"), 2)
            self.assertNotRegex(html, r"<li>\s")

    def test_literal_markers(self):
        for marker in ("–", "-", "а)", "12)"):
            html = md_to_html(f'<p class="source">{marker} Текст</p>')
            self.assertIn(f'<span class="list-marker">{marker}</span>Текст', html)

    def test_move_sections_and_figures(self):
        intro = "См. [@sec:plot], [@fig:plot|на рисунке], [@eq:plot].\n\n"

        def part(key):
            return (f"# График {{#sec:{key}}}\n\n![Тест](x.png){{#fig:{key}}}\n\n"
                    f"x<sup>2</sup>\n{{: #eq:{key}}}\n\n")

        for n, body in enumerate([part("plot") + part("other"), part("other") + part("plot")], 1):
            html = md_to_html(intro + body, toc=True).replace(" ", " ")
            self.assertIn(f'href="#sec:plot">раздел {n}</a>', html)
            self.assertIn(f'href="#fig:plot">на рисунке {n}</a>', html)
            self.assertIn(f'href="#eq:plot">({n})</a>', html)
            self.assertIn(f'<h1 id="sec:plot">{n} График', html)

    def test_appendix_counters_and_reordering(self):
        text = "См. [@app:data] и [@tab:first|].\n\n"
        data = "# Данные {#app:data .informative}\n\nИтоги\n{: #tab:first}\n\n| X | Y |\n|---|---|\n|1|2|\n\n"
        other = "# Другое {#app:more}\n\n"
        for letter, body in [("А", data + other), ("Б", other + data)]:
            html = md_to_html(text + body)
            self.assertIn(f'приложение {letter}</a>', html)
            self.assertIn(f'href="#tab:first">{letter}.1</a>', html)
            self.assertIn(f'Таблица {letter}.1 – Итоги', html)
            self.assertIn("(справочное)", html)

    def test_first_mention_and_repeats(self):
        sources = {"a": "Первый.", "b": "Второй.", "unused": "Лишний."}
        for key, other in [("a", "b"), ("b", "a")]:
            html = md_to_html(f"[@{key}, с. 17] [@{other}; @{key}]\n\n`[@unknown]`", sources=sources)
            self.assertIn(f'href="#bib-{key}">1, с. 17</a>', html)
            self.assertIn(f'href="#bib-{other}">2</a>; <a href="#bib-{key}">1</a>', html)
            self.assertIn(f'id="bib-{key}"><span class="list-marker">1)</span>', html)
            self.assertIn(f'id="bib-{other}"><span class="list-marker">2)</span>', html)
            self.assertEqual(html.count(f'id="bib-{key}"'), 1)
            self.assertNotIn("Лишний", html)
            self.assertIn("<code>[@unknown]</code>", html)

    def test_source_types_and_validation(self):
        sources = {
            "web": dict(type="web", title="Сайт", url="https://example.org", accessed="01.02.2025"),
            "book": dict(type="book", authors="А. Б.", title="Книга", city="Тамбов",
                         publisher="ТГТУ", year=2025, pages=125),
            "std": dict(type="standard", code="СТО", title="Образец", city="Тамбов",
                        publisher="ТГТУ", year=2026, pages=32)
        }
        html = md_to_html("[@web; @book; @std]", sources=sources)
        self.assertIn("дата обращения: 01.02.2025", html)
        self.assertIn("Тамбов : ТГТУ, 2025. – 125 с.", html)
        self.assertIn("СТО. Образец", html)
        with self.assertRaisesRegex(ValueError, "повтор ключа"):
            extract_inputs('```sto-bibliography\n{"a":"1","a":"2"}\n```')

    def test_invalid_references(self):
        for text, error in [
            ("[@fig:missing]", "fig:missing"), ("[@missing]", "источник"),
            ("# X {#sec:a}\n\n# Y {#sec:a}", "повтор"),
            ("Тест\n{: #tab:a}", "таблица"), ("# Данные {#app:З}", "букву"),
            ("## Нет раздела {#sec:sub}", "родительского")
        ]:
            with self.subTest(text=text), self.assertRaisesRegex(ValueError, error):
                md_to_html(text)
        with self.assertRaisesRegex(ValueError, "нет ссылок"):
            md_to_html("# Тест {#sec:unused}", sources={"book": "Описание"}, strict=True)

    def test_anchors_and_files(self):
        validate_links(md_to_html("[Рисунок](#x)\n\n# Рисунок {#x}\n\n![A](example_inline.svg)"), ROOT / "samples")
        for text in ["[см.](#missing)", "![image](missing.png)", '<a id="x"></a><a id="x"></a>',
                     "[см.](https:///bad)"]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                validate_links(md_to_html(text), ROOT)

    @patch("links.urlopen")
    def test_remote_is_optional(self, request):
        body = '<a href="https://example.org">URL</a>'
        validate_links(body, ROOT)
        request.assert_not_called()
        request.side_effect = [HTTPError("", 405, "Method", {}, None), request.return_value]
        validate_links(body, ROOT, True)
        self.assertEqual([c.args[0].get_method() for c in request.call_args_list], ["HEAD", "GET"])
        request.side_effect = HTTPError("", 404, "Not Found", {}, None)
        with self.assertRaisesRegex(ValueError, "404"):
            validate_links(body, ROOT, True)

    @unittest.skipUnless(shutil.which("pdfinfo") and shutil.which("pdftotext"), "Требуется Poppler")
    def test_pdf_destinations(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf = Path(tmp) / "references.pdf"
            subprocess.run([sys.executable, ROOT / "src/main.py", ROOT / "samples/references.md",
                            "--toc", "--full",
                            "--strict-refs", "-o", pdf], check=True, stdout=subprocess.PIPE)
            dests = subprocess.check_output(["pdfinfo", "-dests", pdf], encoding="utf-8")
            for target in ("sec:review", "fig:shapes", "tab:years", "eq:years", "app:validation",
                           "fig:validation", "bib-kaminska", "bib-michel"):
                self.assertIn(f'"{target}"', dests)
            text = subprocess.check_output(["pdftotext", "-layout", pdf, "-"], encoding="utf-8")
            self.assertIn("[1; 2]", text)
            self.assertIn("Рисунок А.1", text)
            self.assertLess(text.rfind("СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"), text.rfind("ПРИЛОЖЕНИЕ А"))
