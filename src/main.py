#!/usr/bin/env python3
"""
Конвертер Markdown → PDF/DOCX по стандарту ТГТУ (СТО 07-2017)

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
from references import install_references, table_continuation
from typography import normalize_dashes
from project_sheets import drawing, extract_sheets, inventory
from work_types import WORKS, document_type, lab_title
import course_pack
from forms import PDF_PARTS, add_fields, diploma_form, form, load_fields, stamps

BASE_DIR = Path(__file__).resolve().parent
PROJECT_DIR = BASE_DIR.parent
ASSETS_DIR = PROJECT_DIR / "assets"
STYLES_DIR = ASSETS_DIR / "styles"
FRAME_SVG = ASSETS_DIR / "frames" / "frame.svg"
MERMAID_RENDERER = BASE_DIR / "render_mermaid.mjs"


def parse_args():
    parser = argparse.ArgumentParser(
        description="Конвертер Markdown → PDF/DOCX (пояснительная записка, СТО 07-2017)"
    )
    parser.add_argument("input", type=str, help="Входной файл Markdown (.md)")
    parser.add_argument("-o", "--output", type=str, default=None,
                        help="Выходной файл PDF или DOCX (по умолчанию: <имя_входного>.pdf)")
    parser.add_argument("--base-dir", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--submission", action="store_true", help="Добавить УЛ, этикетки и перечень курсовой работы")
    parser.add_argument("--parts", "--pdf-parts", dest="pdf_parts", nargs="+", choices=PDF_PARTS,
                        help="Выбор частей документа, например --parts note для отдельной ПЗ")
    parser.add_argument("--split-pdf", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--split-docx", action="store_true",
                        help="Сохранить части отдельными DOCX в папке -o")
    parser.add_argument("--preview-map", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--css", type=str, default=None, help="Пользовательский CSS файл")
    parser.add_argument("--toc", action=argparse.BooleanOptionalAction,
                        help="Автоматическое содержание (включено при --full)")
    parser.add_argument("--page-offset", type=int, default=0,
                        help="Число страниц перед собираемым документом")
    parser.add_argument("--duplex", action="store_true",
                        help="Зеркальные боковые поля для двусторонней печати")

    parser.add_argument("--svg-dir", type=Path, help="Сохранить схемы ТГТУ как отдельные SVG")
    parser.add_argument("--strict-refs", action="store_true", help="Ошибка при неиспользованных метках и источниках")
    parser.add_argument("--check-urls", action="store_true", help="Проверять доступность HTTP(S)-ссылок по сети")
    add_fields(parser)

    # Шрифт
    parser.add_argument("--font-family", type=str, default="Times New Roman", help="Шрифт")
    parser.add_argument("--no-hyphens", action="store_true", help="Отключить переносы слов")

    args = parser.parse_args()
    try:
        text, metadata, sources = extract_inputs(Path(args.input).read_text(encoding="utf-8-sig"))
        kind = document_type(metadata)
        fields, questions = load_fields(args, metadata)
        work = WORKS[kind]
        text, args.sheets = extract_sheets(text, work.project)
        if args.sheets and not fields["graphics"]:
            fields["graphics"] = "; ".join(sheet.caption for sheet in args.sheets)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    args.diploma = work.graduate
    if (work.graduate or work.project) and not (args.pdf_parts or args.title_page or args.assignment_page):
        args.full = True
    args.lab = kind == "lab"
    if args.lab and (args.assignment_page or "assignment" in (args.pdf_parts or [])):
        parser.error("В лабораторной работе нет отдельного листа задания.")
    if not args.sheets and {"inventory", "drawings"}.intersection(args.pdf_parts or []):
        parser.error("В проекте нет графических листов с кодом sheet.")
    if args.pdf_parts is None:
        args.pdf_parts = []
        if args.lab or args.full or args.title_page:
            args.pdf_parts.append("title")
        if not args.lab and (args.full or args.assignment_page):
            args.pdf_parts.append("assignment")
        args.pdf_parts.append("note")
        if args.sheets and args.full:
            args.pdf_parts.extend(["inventory", "drawings"])
    if args.submission:
        args.pdf_parts.extend(course_pack.PARTS)
    if kind != "course" and course_pack.PARTS.keys() & set(args.pdf_parts):
        parser.error("УЛ, этикетки и перечень доступны для курсовой работы.")
    if args.split_pdf and args.split_docx:
        parser.error("Выберите один формат экспорта.")
    args.split = args.split_pdf or args.split_docx
    if args.split and not args.output:
        parser.error("Раздельный экспорт требует папку вывода через -o")
    if args.assignment_duplex and "assignment" not in args.pdf_parts:
        parser.error("--assignment-duplex требует --full или --assignment-page")
    if args.page_offset < 0:
        parser.error("--page-offset должен быть неотрицательным")
    if args.toc is None:
        args.toc = args.full and not args.lab
    return args, fields, questions, text, sources


# ─── Утилиты ─────────────────────────────────────────────────────────

class DiplomaAbstract(markdown.treeprocessors.Treeprocessor):
    """Аннотация предшествует содержанию и не входит в него (пп. 6.1, 6.6)."""

    def run(self, root):
        for node in root:
            if node.tag == "h1":
                if (node.text or "").strip().upper() == "АННОТАЦИЯ":
                    node.tag = "div"
                    node.set("class", "structural-element diploma-abstract")
                break


def md_to_html(md_text: str, toc: bool = False, svg_dir=None, sources=None, strict=False,
               *, diploma=False) -> str:
    md_text, diagrams = prepare_diagrams(md_text, svg_dir)
    md_text = re.sub(r"(?m)^[ \t]*\\newpage[ \t]*$", "\n\n<div class=\"page-break\"></div>\n\n", md_text)
    md_text = preprocess_mermaid_fences(md_text)
    extensions = ["tables", "fenced_code", "codehilite", "toc",
                  "footnotes", "attr_list", "md_in_html"]
    md = markdown.Markdown(extensions=extensions, extension_configs={"toc": {"toc_depth": 4}})
    install_references(md, diagrams, sources or {}, strict)
    if diploma:
        md.treeprocessors.register(DiplomaAbstract(md), "diploma-abstract", 5.5)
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
        contents = ('<div style="break-after: page"><div class="structural-element">СОДЕРЖАНИЕ</div>'
                    + md.toc + '</div>')
        if diploma and 'class="structural-element diploma-abstract"' in body:
            section = re.search(r"<h[1-6]\b", body)
            if section:
                return body[:section.start()] + '<div style="break-before: page">' + contents + '</div>' + body[section.start():]
        return contents + body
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


def shared_css(framed=True):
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
    if not framed:
        return "\n".join(faces)
    return "\n".join(faces) + f"""
    @page {{
        background: url("{FRAME_SVG.as_uri()}") no-repeat;
        background-size: 210mm 297mm;
        background-origin: border-box;
        background-position: -25mm -17mm;
    }}
    """


def render(body, css, base_url, fonts, *, duplex=False, preceding_pages=0, framed=True):
    body = normalize_dashes(body)
    if duplex and framed:
        # WeasyPrint starts each render on a right page. Account for earlier
        # parts of the PDF when choosing which side gets the swapped margins.
        side = "right" if preceding_pages % 2 else "left"
        # The frame background is anchored to the page content box, so it
        # moves left with the margins, as does the running stamp.
        css += f"\n@page :{side} {{ margin-left: 10mm; margin-right: 25mm; }}"
    doc = HTML(string=f'<!DOCTYPE html><html lang="ru"><body>{body}</body></html>',
               base_url=base_url)
    style = CSS(string=shared_css(framed) + css, base_url=base_url, font_config=fonts)
    document = doc.render(stylesheets=[style], font_config=fonts)
    label_table_fragments(document)
    return document


def label_table_fragments(document):
    """СТО 07-2017, 7.4.7. Only pagination determines the last header."""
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
            # Repeated headers can share Pango layouts. Keep the first intact.
            paragraph = cell.children[0]
            line = paragraph.children[0]
            title = copy(next(box for box in line.descendants() if isinstance(box, TextBox)))
            title.pango_layout = copy(title.pango_layout)
            title.pango_layout.text = title.text = table_continuation(number, last=cell is cells[-1])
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
    print_offset = args.page_offset if not args.split else 0
    selected = set(args.pdf_parts)
    with_list = "inventory" in selected
    count_disk = "storage" in selected and not fields["disk_pages"]
    project_css = load_css(STYLES_DIR / "project.css", args.font_family, args.no_hyphens)
    project_css += (STYLES_DIR / "stamps.css").read_text(encoding="utf-8")

    def render_inventory(counts):
        return render(inventory(fields, args.sheets, counts), project_css, str(base), fonts,
                      duplex=args.duplex, preceding_pages=inventory_offset)

    for part in ("title", "inventory", "assignment"):
        if part == "inventory":
            if with_list:
                inventory_offset = print_offset
                documents[part] = render_inventory({})
                front_count += len(documents[part].pages)
                if not args.split:
                    print_offset += len(documents[part].pages)
            continue
        if part not in selected and not with_list and not count_disk:
            continue
        assignment = part == "assignment"
        if args.lab:
            front = lab_title(fields)
        elif args.diploma:
            front = diploma_form(fields, questions, assignment=assignment)
        else:
            front = form(fields, questions, assignment=assignment)
        style = STYLES_DIR / ("lab_title.css" if args.lab else "forms.css")
        css = load_css(style, args.font_family, args.no_hyphens)
        document = render(front, css, str(base), fonts, duplex=args.duplex,
                          preceding_pages=print_offset, framed=not args.lab)
        if assignment and fields["kind"] == "course" and len(document.pages) == 2:
            compact = render(form(fields, questions, assignment=True, compact=True),
                             css, str(base), fonts, duplex=args.duplex, preceding_pages=print_offset)
            if len(compact.pages) == 1:
                document = compact
        if not assignment and len(document.pages) != 1:
            raise SystemExit("Титульный лист не помещается на одну страницу. Сократите поля.")
        if assignment and args.assignment_duplex and len(document.pages) > 2:
            raise SystemExit("Задание не помещается на двух сторонах листа. Сократите поля.")
        documents[part] = document
        if part not in selected:
            continue
        front_count += len(document.pages)
        if not args.split:
            print_offset += len(document.pages)

    if "note" in selected or with_list or count_disk:
        try:
            body = md_to_html(text, args.toc, args.svg_dir, sources, args.strict_refs, diploma=args.diploma)
            validate_links(body, base, args.check_urls)
        except ValueError as exc:
            raise SystemExit(f"Ошибка в {path.name}: {exc}") from exc
        body = render_mermaid_blocks(body)
        css = load_css(args.css or STYLES_DIR / "tgtu_style_framed.css",
                       args.font_family, args.no_hyphens)
        if args.lab:
            css += load_css(STYLES_DIR / "lab.css", args.font_family, args.no_hyphens)
        else:
            css += (STYLES_DIR / "stamps.css").read_text(encoding="utf-8")
            body = stamps(fields) + body
        css += f"\n@page:first {{ counter-reset: page {args.page_offset + front_count}; }}"
        note = render(body, css, str(base), fonts, framed=not args.lab,
                      duplex=args.duplex, preceding_pages=print_offset)
        documents["note"] = note
        if not args.split and "note" in selected:
            print_offset += len(note.pages)

    if with_list:
        counts = {part: len(doc.pages) for part, doc in documents.items()}
        documents["inventory"] = render_inventory(counts)
        if len(documents["inventory"].pages) != counts["inventory"]:
            raise SystemExit("После заполнения ведомости изменилась её длина. Сократите подписи.")
    if "drawings" in selected:
        css = project_css + "@page:first {margin-bottom: 63mm} .stamp.first {height:55mm}"
        pages = []
        for sheet in args.sheets:
            try:
                html = drawing(fields, sheet, args.svg_dir)
            except ValueError as exc:
                raise SystemExit(str(exc)) from exc
            doc = render(html, css, str(base), fonts, duplex=args.duplex,
                         preceding_pages=print_offset + len(pages))
            if len(doc.pages) != 1:
                raise SystemExit(f"Схема {sheet.code} не помещается на лист.")
            pages.extend(doc.pages)
        documents["drawings"] = doc.copy(pages)
    if count_disk:
        fields["disk_pages"] = str(sum(len(documents[key].pages) for key in ("title", "assignment", "note")))
    for part in course_pack.PARTS:
        if part in selected:
            css = course_pack.CSS + f"body {{font-family:'{args.font_family}'}}"
            document = render("".join(course_pack.html(part, fields)), css, str(base), fonts, framed=False)
            if part == "ul" and len(document.pages) != 1:
                raise SystemExit("УЛ не помещается на один лист. Сократите тему или реквизиты.")
            documents[part] = document
    documents = {k: v for k, v in documents.items() if k in selected}

    docx = args.split_docx or (not args.split and Path(output).suffix.lower() == ".docx")

    def save(parts, target):
        if docx:
            from word_export import write_docx
            write_docx(parts, target, fields, args.page_offset + front_count,
                       args.duplex, args.font_family)
        else:
            pages = [page for document in parts.values() for page in document.pages]
            next(reversed(parts.values())).copy(pages).write_pdf(target)

    if args.split:
        suffix = ".docx" if docx else ".pdf"
        Path(output).mkdir(parents=True, exist_ok=True)
        for part, document in documents.items():
            save({part: document}, Path(output) / (part + suffix))
    else:
        save(documents, output)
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
