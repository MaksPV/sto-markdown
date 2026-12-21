#!/usr/bin/env python3
"""
Конвертер Markdown → PDF по стандарту ТГТУ (СТО 07-2017)

Пояснительная записка курсовой работы:
  - Титульный лист и задание — рамка без таблицы
  - Первая страница ПЗ — основная надпись форма 2 (ГОСТ 2.104)
  - Последующие страницы — основная надпись форма 2а

Использование:
    python main.py input.md -o output.pdf
    python main.py input.md --full -o output.pdf
"""

import argparse
import json
from html import escape, unescape
import re
import subprocess
from pathlib import Path

import markdown
from weasyprint import CSS, HTML
from weasyprint.text.fonts import FontConfiguration

from diagrams import prepare_diagrams
from inputs import extract_inputs
from links import validate_links
from references import install_references
from typography import normalize_dashes
from forms import PDF_PARTS, add_fields, form, load_fields, stamps

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent
ASSETS_DIR = PROJECT_DIR / "assets"
STYLES_DIR = ASSETS_DIR / "styles"
FRAME_SVG = ASSETS_DIR / "frames" / "frame.svg"
MERMAID_RENDERER = BASE_DIR / "render_mermaid.mjs"


def parse_args():
    parser = argparse.ArgumentParser(
        description="Конвертер Markdown → PDF (пояснительная записка, СТО 07-2017)"
    )
    parser.add_argument("input", type=str, help="Входной файл Markdown (.md)")
    parser.add_argument("-o", "--output", type=str, default=None,
                        help="Выходной файл PDF (по умолчанию: <имя_входного>.pdf)")
    parser.add_argument("--base-dir", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--pdf-parts", nargs="+", choices=PDF_PARTS, help=argparse.SUPPRESS)
    parser.add_argument("--split-pdf", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--preview-map", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--css", type=str, default=None, help="Пользовательский CSS файл")
    parser.add_argument("--toc", action=argparse.BooleanOptionalAction,
                        help="Автоматическое содержание (включено при --full)")
    parser.add_argument("--page-offset", type=int, default=0,
                        help="Число страниц перед собираемым документом")

    parser.add_argument("--svg-dir", type=Path, help="Сохранить схемы ТГТУ как отдельные SVG")
    parser.add_argument("--strict-refs", action="store_true", help="Ошибка при неиспользованных метках и источниках")
    parser.add_argument("--check-urls", action="store_true", help="Проверять доступность HTTP(S)-ссылок по сети")
    add_fields(parser)

    # Шрифт
    parser.add_argument("--font-family", type=str, default="Times New Roman", help="Шрифт")
    parser.add_argument("--no-hyphens", action="store_true", help="Отключить переносы слов")

    args = parser.parse_args()
    if args.pdf_parts is None:
        args.pdf_parts = []
        if args.full or args.title_page:
            args.pdf_parts.append("title")
        if args.full or args.assignment_page:
            args.pdf_parts.append("assignment")
        args.pdf_parts.append("note")
    if args.split_pdf and not args.output:
        parser.error("--split-pdf требует папку вывода через -o")
    if args.assignment_duplex and "assignment" not in args.pdf_parts:
        parser.error("--assignment-duplex требует --full или --assignment-page")
    if args.page_offset < 0:
        parser.error("--page-offset должен быть неотрицательным")
    if args.toc is None:
        args.toc = args.full
    try:
        text, metadata, sources = extract_inputs(Path(args.input).read_text(encoding="utf-8-sig"))
        fields, questions = load_fields(args, metadata)
        return args, fields, questions, text, sources
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


# ─── Утилиты ─────────────────────────────────────────────────────────

def md_to_html(md_text: str, toc: bool = False, svg_dir=None, sources=None, strict=False) -> str:
    md_text, diagrams = prepare_diagrams(md_text, svg_dir)
    md_text = re.sub(r"(?m)^[ \t]*\\newpage[ \t]*$", "\n\n<div class=\"page-break\"></div>\n\n", md_text)
    md_text = preprocess_mermaid_fences(md_text)
    extensions = ["tables", "fenced_code", "codehilite", "toc",
                  "footnotes", "attr_list", "md_in_html"]
    md = markdown.Markdown(extensions=extensions, extension_configs={"toc": {"toc_depth": 4}})
    install_references(md, diagrams, sources or {}, strict)
    body = md.convert(md_text)
    # Whitespace before an inline paragraph stretches after the generated marker.
    body = re.sub(r"(<li\b[^>]*>)[ \t\r\n]+(?=<p\b)", r"\1", body)
    # Also handle literal markers in imported paragraphs and bibliography entries.
    body = re.sub(
        r'(<p\b[^>]*>)(\d+\)|[а-яёА-ЯЁa-zA-Z]\)|[–-])(?:[ \t\u00a0]|&nbsp;)+',
        r'\1<span class="list-marker">\2</span>', body)
    manual = re.search(r"<h[1-6]\b[^>]*>\s*(содержание|оглавление)\s*</h[1-6]>", body, re.I)
    if md.toc_tokens and md.toc in body and not manual:
        return body.replace(md.toc, '<div style="break-after: page"><div class="structural-element">'
                            'СОДЕРЖАНИЕ</div>' + md.toc + '</div>', 1)
    if toc and md.toc_tokens and not manual:
        return ('<div style="break-after: page"><div class="structural-element">СОДЕРЖАНИЕ</div>'
                + md.toc + '</div>' + body)
    return body


def preprocess_mermaid_fences(md_text: str) -> str:
    pattern = re.compile(r"```mermaid\s*\n(.*?)\n```", re.DOTALL | re.IGNORECASE)

    def repl(match: re.Match[str]) -> str:
        diagram = match.group(1).strip("\n")
        return f'\n\n<div class="mermaid">{escape(diagram, quote=False)}</div>\n\n'

    return pattern.sub(repl, md_text)


def render_mermaid_svg(diagram: str, diagram_id: str) -> str:
    if not MERMAID_RENDERER.exists():
        raise FileNotFoundError(f"Не найден рендерер Mermaid: {MERMAID_RENDERER}")

    try:
        completed = subprocess.run(
            ["node", str(MERMAID_RENDERER), "--id", diagram_id],
            input=diagram,
            text=True,
            capture_output=True,
            check=True,
        )
    except FileNotFoundError as exc:
        raise RuntimeError("Не найден `node`. Mermaid-диаграммы не могут быть отрендерены.") from exc
    except subprocess.CalledProcessError as exc:
        stderr = exc.stderr.strip() if exc.stderr else ""
        raise RuntimeError(
            "Ошибка рендера Mermaid-диаграммы."
            + (f"\n{stderr}" if stderr else "")
        ) from exc

    svg = completed.stdout.strip()
    if not svg:
        raise RuntimeError("Mermaid-рендерер вернул пустой SVG.")

    return svg


def render_mermaid_blocks(html_body: str) -> str:
    pattern = re.compile(r'<div class="mermaid">(.*?)</div>', re.DOTALL)
    if not pattern.search(html_body):
        return html_body

    parts = []
    last = 0
    for index, match in enumerate(pattern.finditer(html_body), start=1):
        parts.append(html_body[last:match.start()])
        diagram = unescape(match.group(1))
        svg = render_mermaid_svg(diagram, f"mermaid-{index}")
        parts.append(f'<div class="mermaid">{svg}</div>')
        last = match.end()
    parts.append(html_body[last:])
    return "".join(parts)


# ─── Рамки и CSS ────────────────────────────────────────────────────

def load_css(css_path: str, font_family: str, no_hyphens: bool) -> str:
    with open(css_path, "r", encoding="utf-8") as f:
        css = f.read()
    if font_family != "Times New Roman":
        css = css.replace("'Times New Roman'", f"'{font_family}'")
    if no_hyphens:
        css = css.replace("hyphens: auto", "hyphens: none")
    return css


def shared_css():
    faces = []
    for family, filename, style in (
        ("Times New Roman", "timesnewromanpsmt.ttf", "normal"),
        ("Times New Roman", "timesnewromanps_italicmt.ttf", "italic"),
        ("GOST type A", "GOST_A.ttf", "normal"),
    ):
        font_path = ASSETS_DIR / "fonts" / filename
        if font_path.is_file():
            faces.append(f"@font-face {{ font-family: '{family}'; font-style: {style}; "
                         f"src: url('{font_path.as_uri()}'); }}")
    return "\n".join(faces) + f"""
    @page {{
        background: url("{FRAME_SVG.as_uri()}") no-repeat;
        background-size: 210mm 297mm;
        background-origin: border-box;
        background-position: -25mm -17mm;
    }}
    """


def render(body, css, base_url, fonts):
    body = normalize_dashes(body)
    doc = HTML(string=f'<!DOCTYPE html><html lang="ru"><body>{body}</body></html>',
               base_url=base_url)
    style = CSS(string=shared_css() + css, base_url=base_url, font_config=fonts)
    document = doc.render(stylesheets=[style], font_config=fonts)
    label_table_fragments(document)
    return document


def label_table_fragments(document):
    """СТО 07-2017, 7.4.7. Pagination determines the last header."""
    from copy import copy
    from weasyprint.formatting_structure.boxes import TableCellBox, TextBox

    fragments = {}
    for page in document.pages:
        for cell in page._page_box.descendants():
            if isinstance(cell, TableCellBox) and cell.element is not None:
                number = cell.element.get("data-sto-number")
                if number:
                    fragments.setdefault(number, []).append(cell)

    for number, cells in fragments.items():
        for cell in cells[1:]:
            prefix = "Окончание" if cell is cells[-1] else "Продолжение"
            paragraph = cell.children[0]
            line = paragraph.children[0]
            title = copy(next(box for box in line.descendants() if isinstance(box, TextBox)))
            title.pango_layout = copy(title.pango_layout)
            title.pango_layout.text = title.text = f"{prefix} таблицы {number}"
            line.children = [title]
            paragraph.children = [line]


def main():
    args, fields, questions, text, sources = parse_args()
    path = Path(args.input).resolve()
    if not path.is_file():
        raise SystemExit(f"Файл '{args.input}' не найден")
    base = args.base_dir.resolve() if args.base_dir else path.parent
    output = args.output or path.with_suffix(".pdf")
    fonts = FontConfiguration()
    documents = {}
    front_count = 0
    for part in ("title", "assignment"):
        if part not in args.pdf_parts:
            continue
        assignment = part == "assignment"
        document = render(form(fields, questions, assignment=assignment, duplex=args.assignment_duplex),
                          (STYLES_DIR / "forms.css").read_text(encoding="utf-8"),
                          str(base), fonts)
        if not assignment and len(document.pages) != 1:
            raise SystemExit("Титульный лист не помещается на одну страницу. Сократите поля.")
        if assignment and args.assignment_duplex and len(document.pages) != 2:
            raise SystemExit("Задание не помещается на двух сторонах листа. Сократите поля.")
        documents[part] = document
        front_count += len(document.pages)

    if "note" in args.pdf_parts:
        try:
            body = md_to_html(text, args.toc, args.svg_dir, sources, args.strict_refs)
            validate_links(body, base, args.check_urls)
        except ValueError as exc:
            raise SystemExit(f"Ошибка в {path.name}: {exc}") from exc
        body = render_mermaid_blocks(body)
        css = load_css(args.css or STYLES_DIR / "tgtu_style_framed.css",
                       args.font_family, args.no_hyphens)
        css += (STYLES_DIR / "stamps.css").read_text(encoding="utf-8")
        css += f"\n@page:first {{ counter-reset: page {args.page_offset + front_count}; }}"
        note = render(stamps(fields) + body, css, str(base), fonts)
        documents["note"] = note

    if args.split_pdf:
        for part, document in documents.items():
            document.write_pdf(Path(output) / f"{part}.pdf")
    else:
        pages = [page for document in documents.values() for page in document.pages]
        document = next(reversed(documents.values()))
        document.copy(pages).write_pdf(output)
    if args.preview_map:
        from preview_map import positions
        try:
            anchors = positions(text, documents["note"].pages, front_count) if "note" in documents else []
        except (AttributeError, TypeError):
            # Layout details can differ across WeasyPrint releases.
            anchors = []
        args.preview_map.write_text(json.dumps(anchors), encoding="utf-8")
    print(f"Готово! Файл сохранён: {output}")


if __name__ == "__main__":
    main()
