"""Word export using the paginated WeasyPrint layout (96 CSS pixels per inch)."""
from collections import deque
from copy import copy
from io import BytesIO

import pypdfium2 as pdfium
from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml.ns import qn
from docx.shared import Pt
from weasyprint.formatting_structure import boxes

from word_forms import front
from word_note import Note, element, layout, px


def separate(page):
    """Separate editable content from the frame, stamps, graphics and equations."""
    items = []

    def background(box, in_table=False):
        if isinstance(box, boxes.MarginBox):
            return box
        if box.element is not None and 'formula' in box.element.get('class', '').split():
            return box
        if isinstance(box, boxes.TableBox):
            items.append(box)
            if not any(isinstance(b, boxes.ReplacedBox) for b in box.descendants()):
                return None
            in_table = True
        if not in_table and isinstance(box, boxes.LineBox) and spans(box):
            items.append(box)
        if isinstance(box, boxes.TextBox):
            return None
        if not isinstance(box, boxes.ParentBox):
            return box
        clone = copy(box)
        if in_table and isinstance(box, (boxes.TableBox, boxes.TableCellBox)):
            # Preserve pictures inside cells. Word draws the grid itself.
            clone.style = box.style.copy()
            clone.style['border_collapse'] = 'separate'
            for side in ('top', 'left', 'bottom', 'right'):
                setattr(clone, 'border_' + side + '_width', 0)
        clone.children = tuple(c for child in box.children
                               if (c := background(child, in_table)) is not None)
        return clone

    layer = copy(page)
    layer._page_box = background(page._page_box)
    return layer, sorted(items, key=lambda b: b.position_y)


def add_layer(paragraph, pdf_page, page):
    """Anchor a page-sized drawing behind editable content without taking line space."""
    bitmap = pdf_page.render(scale=3)
    stream = BytesIO()
    bitmap.to_pil().save(stream, 'PNG')
    bitmap.close()
    shape = paragraph.add_run().add_picture(stream, px(page.width), px(page.height))
    anchor = shape._inline
    anchor.tag = qn('wp:anchor')
    anchor.attrib.update(dict(distT='0', distB='0', distL='0', distR='0', simplePos='0',
                              relativeHeight='0', behindDoc='1', locked='1',
                              layoutInCell='1', allowOverlap='1'))
    origin = element('wp:simplePos')
    origin.attrib.update(dict(x='0', y='0'))
    anchor.insert(0, origin)
    for index, direction in enumerate('HV', 1):
        pos = element('wp:position' + direction)
        pos.set('relativeFrom', 'page')
        element_offset = element('wp:posOffset')
        element_offset.text = '0'
        pos.append(element_offset)
        anchor.insert(index, pos)
    anchor.insert(4, element('wp:wrapNone'))


def add_text(paragraph, span, height):
    style = span.style
    run = paragraph.add_run(span.text)
    run.font.name = style['font_family'][0]
    run.font.size = Pt(round(style['font_size'] * 1.5) / 2)
    run.italic = style['font_style'] != 'normal'
    run.bold = style['font_weight'] >= 600
    if span.element_tag == 'sub':
        run.font.subscript = True
    elif span.element_tag == 'sup':
        run.font.superscript = True
    else:
        # Word places more of the extra leading above the baseline than CSS.
        lift = round((height - 1.2 * style['font_size']) * .5)
        if lift > 0:
            run._r.get_or_add_rPr().append(element('w:position', val=lift))


def spans(line):
    return [b for b in line.descendants() if isinstance(b, boxes.TextBox)]


def write_line(paragraph, line, origin=0):
    chunks = spans(line)
    if not chunks:
        return
    tabs = paragraph.paragraph_format.tab_stops
    # CSS leader() generates one text box per dot, in reverse order.
    leader = any(getattr(b, 'is_leader', False) for b in line.descendants())
    previous = None
    for b in chunks:
        if leader and b.text == '.':
            continue
        if leader and b is chunks[-1]:
            tabs.add_tab_stop(px(b.position_x + b.width - origin), WD_TAB_ALIGNMENT.RIGHT,
                              WD_TAB_LEADER.DOTS)
            paragraph.add_run('\t').font.size = px(b.style['font_size'])
        elif previous and b.position_x - previous.position_x - previous.width > 3:
            tabs.add_tab_stop(px(b.position_x - origin))
            paragraph.add_run('\t').font.size = px(b.style['font_size'])
        add_text(paragraph, b, line.height)
        previous = b


def write_table(doc, box):
    rows = [r for group in box.children for r in group.children]
    table = doc.add_table(rows=len(rows), cols=len(box.column_widths))
    table.autofit = False
    props = table._tbl.tblPr
    props.append(element('w:tblInd', w=px(box.position_x).twips, type='dxa'))
    for col, width in zip(table.columns, box.column_widths):
        col.width = px(width)
        for cell in col.cells:
            cell.width = px(width)
    for row, source in zip(table.rows, rows):
        row.height = px(source.height)
        row.height_rule = WD_ROW_HEIGHT_RULE.EXACTLY
        cells = row.cells
        for c in source.children:
            cell = cells[c.grid_x]
            if c.colspan > 1:
                cell = cell.merge(cells[c.grid_x + c.colspan - 1])
            borders = element('w:tcBorders')
            margins = element('w:tcMar')
            for side in ('top', 'left', 'bottom', 'right'):
                width = getattr(c, 'border_' + side + '_width')
                if width:
                    borders.append(element('w:' + side, val='single', sz=round(width * 12), color='000000'))
                # Row height already includes vertical padding.
                pad = getattr(c, 'padding_' + side) if side in ('left', 'right') else 0
                margins.append(element('w:' + side, w=px(pad).twips, type='dxa'))
            props = cell._tc.get_or_add_tcPr()
            props.extend([borders, margins])
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            p = cell.paragraphs[0]
            p.paragraph_format.line_spacing = Pt(1)
            for i, line in enumerate(b for b in c.descendants() if isinstance(b, boxes.LineBox)):
                if i:
                    p.add_run().add_break()
                p.paragraph_format.line_spacing = px(line.height)
                if line.style.get('text_align_all', line.style.get('text_align')) == 'center':
                    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
                write_line(p, line, c.content_box_x())


def write_body(doc, items, anchor):
    # The first paragraph also carries the page break and the drawing.
    cursor = items[0].position_y if items else 2
    anchor.paragraph_format.line_spacing = px(max(2, cursor))
    pending = deque(items)
    while pending:
        item = pending.popleft()
        gap = max(0, item.position_y - cursor)
        if isinstance(item, boxes.TableBox):
            if gap > 1:
                doc.add_paragraph().paragraph_format.line_spacing = px(gap)
            write_table(doc, item)
            cursor += gap + item.height
            continue

        # Forms have multiple independent fields sharing one baseline.
        lines = [item]
        while (pending and isinstance(pending[0], boxes.LineBox)
               and pending[0].position_y < item.position_y + item.height * .5):
            lines.append(pending.popleft())
        lines.sort(key=lambda line: spans(line)[0].position_x)
        height = max(line.height for line in lines)
        p = doc.add_paragraph()
        fmt = p.paragraph_format
        fmt.space_before = px(gap)
        fmt.left_indent = px(spans(lines[0])[0].position_x)
        fmt.line_spacing = px(height)
        for i, line in enumerate(lines):
            if i:
                fmt.tab_stops.add_tab_stop(px(spans(line)[0].position_x))
                p.add_run('\t')
            write_line(p, line)
        cursor += gap + height

        # Preserve the paragraph and its first-line indent. Soft breaks keep
        # Word's line endings in sync with the already paginated document.
        align = item.style.get('text_align_all', item.style.get('text_align'))
        if len(lines) != 1 or item.element_tag != 'p' or align != 'justify':
            continue
        while (pending and isinstance(pending[0], boxes.LineBox)
               and pending[0].element is item.element
               and abs(pending[0].position_y - cursor) < 1
               and abs(pending[0].height - height) < 1):
            line = pending.popleft()
            left = spans(line)[0].position_x
            fmt.first_line_indent = px(spans(item)[0].position_x - left)
            fmt.left_indent = px(left)
            p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            # Allow for differences in font metrics between Pango and Word.
            fmt.right_indent = doc.sections[0].page_width - px(item.position_x + item.width + 3)
            p.add_run().add_break()
            write_line(p, line)
            cursor += height
        if p.alignment == WD_ALIGN_PARAGRAPH.JUSTIFY:
            for run in p.runs:
                run._r.get_or_add_rPr().append(element('w:spacing', val=-2))


def write_forms(doc, document):
    layers, bodies = zip(*(separate(page) for page in document.pages))
    with pdfium.PdfDocument(document.copy(layers).write_pdf()) as pdf:
        for i, (page, items) in enumerate(zip(document.pages, bodies)):
            p = doc.add_paragraph()
            p.paragraph_format.page_break_before = bool(i)
            add_layer(p, pdf[i], page)
            write_body(doc, items, p)


def write_docx(parts, target, fields, note_offset, duplex, font):
    import course_pack
    doc = Document()
    normal = doc.styles['Normal']
    normal.font.name = font
    normal.font.size = Pt(14)
    fmt = normal.paragraph_format
    fmt.space_before = fmt.space_after = Pt(0)
    fmt.widow_control = False
    if duplex and fields['kind'] != 'lab':
        doc.settings.odd_and_even_pages_header_footer = True
        doc.settings.element.append(element('w:mirrorMargins'))
    for i, (name, document) in enumerate(parts.items()):
        section = doc.add_section() if i else doc.sections[0]
        if i:
            # The section break must not inherit heading or page-break settings.
            doc.paragraphs[-1].paragraph_format.line_spacing = Pt(1)
        section.page_width = px(document.pages[0].width)
        section.page_height = px(document.pages[0].height)
        if name == 'note' and fields['kind'] != 'lab':
            layout(section, fields, note_offset, len(document.pages), duplex, standalone=len(parts) == 1)
            Note(doc, document, note_offset, font).write()
        else:
            if i:
                for part in (section.header, section.footer, section.even_page_header, section.even_page_footer):
                    part.is_linked_to_previous = False
                section.different_first_page_header_footer = False
            if name in course_pack.PARTS:
                course_pack.write_word(doc, section, name, fields)
                continue
            if name in ('title', 'assignment'):
                front(doc, section, document, duplex)
                continue
            section.left_margin = section.right_margin = Pt(0)
            section.top_margin = section.bottom_margin = Pt(0)
            write_forms(doc, document)
    doc.save(target)
