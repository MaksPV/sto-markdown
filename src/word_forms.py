"""Editable title and assignment sheets using the same form markup as PDF."""
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
from docx.shared import Mm, Pt
from weasyprint.formatting_structure.boxes import TextBox

from word_note import classes, element, header


def text(node):
    """Preserve deliberate breaks without importing HTML indentation."""
    return '\n'.join([node.text or ''] + [(br.tail or '').strip() for br in node.findall('br')])


def write(p, value, *, size=12, align=Align.LEFT, italic=False, bold=False, before=0, after=0):
    p.alignment = align
    fmt = p.paragraph_format
    fmt.space_before, fmt.space_after = Mm(before), Mm(after)
    fmt.line_spacing = Pt(size * 1.18)
    run = p.add_run(value)
    run.font.size = Pt(size)
    run.italic, run.bold = italic, bold
    return p


def grid(doc, widths, rows=1):
    """Fixed columns, expandable rows. Keep consecutive form tables separate."""
    table = doc.add_table(rows=rows, cols=len(widths))
    table.autofit = False
    margins = element('w:tblCellMar')
    for side in ('left', 'top', 'right', 'bottom'):
        margins.append(element('w:' + side, type='dxa', w=0))
    table._tbl.tblPr.insert_element_before(margins, 'w:tblLook')
    for col, width in zip(table.columns, widths):
        col.width = Mm(width)
        for cell in col.cells:
            cell.width = col.width
    for row in table.rows:
        row._tr.get_or_add_trPr().append(element('w:cantSplit'))
    doc.add_paragraph().paragraph_format.line_spacing = Pt(1)
    return table


def fill(cell, value, *, rule=False, **options):
    if rule:
        borders = element('w:tcBorders')
        borders.append(element('w:bottom', val='single', sz=6, color='000000'))
        cell._tc.get_or_add_tcPr().append(borders)
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.BOTTOM
    return write(cell.paragraphs[0], value, **options)


def approvals(doc, node):
    table = grid(doc, [41, 41, 11, 41, 41], 4)
    for i, approval in enumerate(node, 2 - len(node)):
        x = i * 3
        signature = approval.find('div')
        title = table.cell(0, x).merge(table.cell(0, x + 1))
        fill(title, text(approval), align=Align.CENTER, after=2)
        fill(table.cell(1, x), '', rule=True)
        fill(table.cell(1, x + 1), signature.findtext('div/i', ''), rule=True, italic=True, align=Align.CENTER)
        fill(table.cell(2, x), 'подпись', size=8, align=Align.CENTER)
        fill(table.cell(2, x + 1), 'инициалы, фамилия', size=8, align=Align.CENTER)
        date = table.cell(3, x).merge(table.cell(3, x + 1))
        fill(date, signature.tail.strip(), align=Align.CENTER, before=2)


def signature(doc, node, group=None):
    widths = [39, 39, 44, 5, 17, 31] if group is not None else [89, 43, 43]
    table = grid(doc, widths, 2)
    cells = table.rows[0].cells
    fill(cells[0], node.findtext('span', ''))
    fill(cells[1], '', rule=True)
    fill(cells[2], node.findtext('div/i', ''), rule=True, italic=True, align=Align.CENTER)
    if group is not None:
        fill(cells[4], 'Группа')
        fill(cells[5], group, rule=True, italic=True, align=Align.CENTER)
    hints = table.rows[1].cells
    for cell in hints:
        cell.paragraphs[0].paragraph_format.line_spacing = Pt(9.5)
    fill(hints[1], 'подпись, дата', size=8, align=Align.CENTER)
    fill(hints[2], 'инициалы, фамилия', size=8, align=Align.CENTER)
    for cell in cells:
        cell.paragraphs[0].paragraph_format.keep_with_next = True


def line(doc, node, labels, degree):
    label = node.find('span')
    kind = classes(node)
    label_width = min(130, labels.get(label, 0) + 2) if label.text else 0
    widths = [label_width, 175 - label_width] if label_width else [175]
    table = grid(doc, widths)
    cells = table.rows[0].cells
    if label_width:
        fill(cells[0], label.text)
        cells[0].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
    center = bool({'department', 'designation', 'deadline'} & set(kind))
    fill(cells[-1], node.findtext('i', ''), italic=True, rule=True,
         align=Align.CENTER if center else Align.LEFT, before=0.8, after=0.4)
    cells[-1].vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.TOP
    table.rows[0].height = Mm(6.5)
    # Editable ruled continuation lines for handwritten entries.
    if 'subject' in kind:
        extra = 2 if degree else 1
    elif 'graphics' in kind:
        extra = 3
    elif 'initial' in kind or 'discipline' in kind:
        extra = 1
    else:
        extra = 0
    for _ in range(extra):
        row = table.add_row()
        row.height = Mm(6.5)
        fill(row.cells[-1], '', rule=True)


def city(section, value, size=12):
    # Keep the place and year at the foot of the title as fields above grow.
    section.footer_distance = Mm(15)
    section.footer.is_linked_to_previous = False
    write(section.footer.paragraphs[0], value, size=size, align=Align.CENTER)


def lab_title(doc, section, body):
    for node in body:
        kind = classes(node)
        if 'spacer' in kind:
            continue
        size, before, align = 14, 3, Align.CENTER
        if 'department' in kind:
            size, before, align = 17, 15, Align.RIGHT
        elif 'subject' in kind:
            size, before = 24, 40
        elif 'discipline' in kind:
            size = 17
        elif 'signatures' in kind:
            before, align = 50, Align.RIGHT
        elif node is body[-1]:
            city(section, text(node), 14)
            continue
        write(doc.add_paragraph(), text(node), size=size, before=before, align=align)


def front(doc, section, document, duplex):
    root = document.pages[0]._page_box.children[0].element.find('body')[0]
    if 'lab-title' in classes(root):
        section.left_margin = section.right_margin = Mm(25)
        section.top_margin, section.bottom_margin = Mm(15), Mm(20)
        lab_title(doc, section, root)
        return
    section.left_margin, section.right_margin = Mm(25), Mm(10)
    section.top_margin, section.bottom_margin = Mm(15), Mm(14)
    section.header_distance = section.footer_distance = Mm(5)
    header(section.header, 20)
    if duplex:
        header(section.even_page_header, 5)
    labels = {b.element: b.width * 25.4 / 96 for page in document.pages
              for b in page._page_box.descendants() if isinstance(b, TextBox) and b.element_tag == 'span'}
    kind = classes(root)
    degree = any(k.startswith('degree-') for k in kind)
    assignment = any(k.endswith('assignment') for k in kind)
    compact = degree or 'course-project' in kind
    for node in root:
        style = classes(node)
        if node.tag == 'header':
            write(doc.add_paragraph(), text(node), align=Align.CENTER, after=4).paragraph_format.line_spacing = Mm(7)
        elif 'approvals' in style:
            doc.add_paragraph().paragraph_format.line_spacing = Mm(4 if assignment else 7 if compact else 13)
            approvals(doc, node)
        elif node.tag == 'h1':
            write(doc.add_paragraph(), text(node), size=15, bold=True, align=Align.CENTER,
                  before=4 if assignment else 7 if compact else 14, after=2)
        elif 'line' in style:
            if 'program' in style or 'degree' in style:
                doc.add_paragraph().paragraph_format.line_spacing = Mm(2)
            line(doc, node, labels, degree)
        elif 'hint' in style:
            write(doc.add_paragraph(), text(node), size=8, align=Align.RIGHT, after=4)
        elif 'author' in style:
            doc.add_paragraph().paragraph_format.line_spacing = Mm(2 if compact else 4)
            signature(doc, node[0], node[1].findtext('i', ''))
            doc.add_paragraph().paragraph_format.line_spacing = Mm(2 if compact else 8)
        elif 'signatures' in style:
            for child in node:
                if 'signature' in classes(child):
                    gap = 8 if assignment else 3 if compact else 7
                    doc.add_paragraph().paragraph_format.line_spacing = Mm(gap)
                    signature(doc, child)
                elif 'line' in classes(child):
                    line(doc, child, labels, degree)
                else:
                    write(doc.add_paragraph(), text(child), before=2)
        elif 'assignment-back' in style:
            write(doc.add_paragraph(), text(node), after=2).paragraph_format.page_break_before = True
        elif 'prompt' in style:
            write(doc.add_paragraph(), text(node), before=1, after=1).paragraph_format.keep_with_next = True
        elif 'city' in style:
            city(section, text(node))
        else:
            write(doc.add_paragraph(), text(node), align=Align.CENTER, before=1)
