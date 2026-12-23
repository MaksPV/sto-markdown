"""Листы для сдачи курсовой работы. Размеры таблиц и строк в миллиметрах."""
from dataclasses import dataclass
from html import unescape
import re


PARTS = {
    "ul": ("Информационно-удостоверяющий лист", "УЛ"),
    "labels": ("Этикетки для папки и диска", "Наклейки"),
    "storage": ("Перечень документов, сдаваемых на хранение", "Перечень"),
}
FIELDS = {
    "assignment_date": "Дата подписания задания",
    "submission_date": "Дата сдачи работы",
    "receiver": "Принял на хранение (инициалы и фамилия)",
    "disk_pages": "Число листов на диске (по умолчанию автоматически)",
}


@dataclass
class Table:
    widths: tuple
    rows: list
    height: float = 6
    size: int = 10
    gap: int = 0
    border: bool = True


def surname_first(name):
    return re.sub(r"^([А-ЯЁA-Z]\.\s*[А-ЯЁA-Z]\.)\s*(.+)$", r"\2 \1", name)


def tables(part, d):
    work = d["work"]
    disk = work + " ДЭ"
    author = surname_first(d["author"])
    if part == "labels":
        for code in (work, disk):
            label = "\n\n".join((code, "КУРСОВАЯ РАБОТА", d["topic"],
                                 f'{author}, группа {d["group"]}', "Тамбов " + d["year"]))
            yield Table((100,), [(label,)], 65, 11, 12)
        return
    if part == "storage":
        yield Table((175,), [(PARTS[part][0],)], 15, 14, 8, False)
        yield Table((10, 58, 67, 20, 20), [
            ("№\nп/п", "Наименование документа", "Обозначение документа",
             "Коли-\nчество штук", "Коли-\nчество листов"),
            ("1", "Курсовая работа на оптическом диске", disk, "1", d["disk_pages"]),
            ("2", PARTS["ul"][0], work + " УЛ", "1", "1"),
        ], 18, 11)
        for role, name in (("сдал", d["author"]), ("принял", d["receiver"])):
            yield Table((76, 46, 53), [
                ("Курсовую работу", "", ""),
                ("согласно перечню " + role, "________ " + d["submission_date"], name or "________________"),
                ("", "подпись, дата", "инициалы, фамилия"),
            ], 7, 11, 14, False)
        return

    for number, (suffix, title) in enumerate((("ЗД", "Лист задания"), ("ПЗ", d["doc_title"]),
                                               ("ТЛ", "Титульный лист")), 1):
        yield Table((10, 63, 102), [
            ("№\nп/п", "Обозначение основного документа", "Вид, наименование основного документа"),
            (str(number), disk, d["topic"]),
        ], gap=3)
        rows = [("Обозначение документа", "Наименование, вид документа"),
                (d["code"] + "-" + suffix, title)]
        if suffix == "ЗД":
            rows.append(("Срок представления к защите", d["deadline"]))
            roles = [("Задание принял к исполнению", author)]
            date = d["assignment_date"]
        else:
            rows.extend([("Кафедра", d["department_short"] or d["department"]), ("Группа", d["group"])])
            if suffix == "ТЛ":
                rows.append(("Оценка", ""))
            roles = [("Автор", author)]
            date = d["submission_date"]
        yield Table((63, 112), rows)
        roles.append(("Руководитель", surname_first(d["supervisor"])))
        if suffix != "ЗД":
            roles.append(("Нормоконтролёр", surname_first(d["controller"])))
        roles.append(("Утверждаю", surname_first(d["head"])))
        yield Table((63, 55, 25, 32), [("", "Ф.И.О.", "Подпись", "Дата")] +
                    [(role, name, "", date) for role, name in roles])
    yield Table((53, 87, 18, 17), [(PARTS[part][0], work + " УЛ", "Лист\n1", "Листов\n1")], 12, 10, 4)


def html(part, fields):
    for t in tables(part, fields):
        border = "1px solid black" if t.border else "none"
        yield (f'<table style="width:{sum(t.widths)}mm;margin:{t.gap}mm auto 0;'
               f'font-size:{t.size}pt;--edge:{border}"><colgroup>')
        for width in t.widths:
            yield f'<col style="width:{width}mm">'
        yield '</colgroup>'
        for row in t.rows:
            yield f'<tr style="height:{t.height}mm">'
            for value in row:
                yield '<td>' + value.replace('\n', '<br>') + '</td>'
            yield '</tr>'
        yield '</table>'


CSS = """
@page {size:A4; margin:12mm 10mm 12mm 25mm}
body {margin:0; line-height:1.15}
table {border-collapse:collapse; table-layout:fixed; break-inside:avoid}
td {border:var(--edge); padding:0 1mm; text-align:center; overflow-wrap:anywhere}
"""


def write_word(doc, section, part, fields):
    from docx.enum.table import WD_TABLE_ALIGNMENT, WD_CELL_VERTICAL_ALIGNMENT
    from docx.shared import Mm
    from word_forms import grid, write, Align, element

    section.left_margin, section.right_margin = Mm(25), Mm(10)
    section.top_margin = section.bottom_margin = Mm(12)
    for t in tables(part, fields):
        if t.gap:
            doc.add_paragraph().paragraph_format.line_spacing = Mm(t.gap)
        table = grid(doc, t.widths, len(t.rows))
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        if t.border:
            borders = element("w:tblBorders")
            for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
                borders.append(element("w:" + side, val="single", sz=6, color="000000"))
            table._tbl.tblPr.insert_element_before(borders, "w:tblLayout")
        for row, values in zip(table.rows, t.rows):
            row.height = Mm(t.height)
            for cell, value in zip(row.cells, values):
                cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
                p = write(cell.paragraphs[0], unescape(value), size=t.size, align=Align.CENTER)
                p.paragraph_format.left_indent = p.paragraph_format.right_indent = Mm(1)
