"""Editable Word section for the explanatory note (forms 2 and 2a)."""
from html import unescape
from io import BytesIO
from xml.etree import ElementTree as ET

from docx.enum.style import WD_STYLE_TYPE
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_ROW_HEIGHT_RULE
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align, WD_TAB_ALIGNMENT, WD_TAB_LEADER
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import nsdecls, qn
from docx.shared import Mm, Pt, RGBColor
from weasyprint.formatting_structure.boxes import ReplacedBox, TableBox

from forms import note_cells
from references import table_continuation


def px(value):
    return Pt(value * .75)


def element(tag, **attrs):
    node = OxmlElement(tag)
    for name, value in attrs.items():
        node.set(qn('w:' + name), str(value))
    return node


def field(p, instruction, cached, font='Times New Roman', size=14):
    """Use complex fields so the sheet counter can contain a nested PAGE."""
    def marker(kind):
        p.add_run()._r.append(element('w:fldChar', fldCharType=kind))

    def code(value):
        node = element('w:instrText')
        node.set(qn('xml:space'), 'preserve')
        node.text = ' ' + value + ' '
        p.add_run()._r.append(node)

    marker('begin')
    if instruction.startswith('='):
        code('=')
        field(p, 'PAGE', 1, font, size)
        code(instruction[1:])
    else:
        code(instruction)
    marker('separate')
    run = p.add_run(str(cached))
    run.font.name = font
    run.font.size = Pt(size)
    marker('end')


def header(part, left, start=None):
    """An unfilled vector rectangle, anchored to the page inside the header."""
    part.is_linked_to_previous = False
    p = part.paragraphs[0]
    p.alignment = Align.RIGHT
    p.paragraph_format.line_spacing = Pt(17)
    p.paragraph_format.space_after = Pt(0)
    p.add_run()._r.append(parse_xml(f'''
      <w:pict {nsdecls("w")} xmlns:v="urn:schemas-microsoft-com:vml">
        <v:rect id="STOFrame" filled="f" strokecolor="black" strokeweight="1pt"
          style="position:absolute;z-index:-1;mso-position-horizontal-relative:page;
                 mso-position-vertical-relative:page;margin-left:{Mm(left).pt}pt;
                 margin-top:{Mm(5).pt}pt;width:{Mm(185).pt}pt;height:{Mm(287).pt}pt"/>
      </w:pict>'''))
    if start is not None:
        field(p, 'PAGE', start)


def footer(part, fields, first, offset, count, total_field):
    part.is_linked_to_previous = False
    empty = part.paragraphs[0]
    empty.paragraph_format.line_spacing = Pt(1)
    empty.paragraph_format.space_after = Pt(0)
    specs = list(note_cells(fields, first))
    edges = sorted({x for x, *_ in specs} | {185})
    table = part.add_table(rows=8 if first else 3, cols=len(edges) - 1, width=Mm(185))
    table.autofit = False
    props = table._tbl.tblPr
    props.insert_element_before(element('w:tblInd', w=Mm(-5).twips, type='dxa'), 'w:tblLayout')
    borders = element('w:tblBorders')
    for side in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        # The frame supplies all three outside edges. A second stroke would
        # protrude by half a line width at the table indent in Writer.
        if side in ('left', 'right', 'bottom'):
            borders.append(element('w:' + side, val='nil'))
        else:
            borders.append(element('w:' + side, val='single', sz=8, color='000000'))
    props.insert_element_before(borders, 'w:tblLayout')
    margins = element('w:tblCellMar')
    for side in ('top', 'left', 'bottom', 'right'):
        margins.append(element('w:' + side, w=0, type='dxa'))
    props.insert_element_before(margins, 'w:tblLook')
    for col, a, b in zip(table.columns, edges, edges[1:]):
        col.width = Mm(b - a)
        for cell in col.cells:
            cell.width = col.width
    for row in table.rows:
        row.height = Mm(5)
        row.height_rule = WD_ROW_HEIGHT_RULE.EXACTLY
    grid = [row.cells for row in table.rows]
    for x, y, w, h, value, kind in specs:
        cell = grid[y // 5][edges.index(x)]
        last = grid[(y + h) // 5 - 1][edges.index(x + w) - 1]
        if cell is not last:
            cell = cell.merge(last)
        cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
        p = cell.paragraphs[0]
        p.alignment = Align.CENTER
        size = {'code': 18, 'caption': 11, 'group': 15, 'sheet': 13}.get(kind, 11)
        p.paragraph_format.line_spacing = Pt(size + 1)
        p.paragraph_format.space_after = Pt(0)
        if kind == 'total':
            field(p, total_field, count, 'GOST type A', size)
        elif kind == 'sheet':
            field(p, f'= - {offset}' if offset else 'PAGE', 2, 'GOST type A', size)
        else:
            run = p.add_run(unescape(value.replace('<br>', '\n')))
            run.font.name = 'GOST type A'
            run.font.size = Pt(size)
            run.italic = True


def layout(section, fields, offset, count, duplex, *, standalone):
    section.top_margin, section.bottom_margin = Mm(17), Mm(23)
    section.left_margin, section.right_margin = Mm(25), Mm(10)
    section.header_distance, section.footer_distance = Mm(8), Mm(5)
    section.different_first_page_header_footer = True
    section._sectPr.insert_element_before(element('w:pgNumType', start=offset + 1), 'w:cols')
    parts = [(section.first_page_header, section.first_page_footer, True, offset % 2),
             (section.header, section.footer, False, False)]
    if duplex:
        parts.append((section.even_page_header, section.even_page_footer, False, True))
    for head, foot, first, even in parts:
        mirrored = duplex and even
        header(head, 5 if mirrored else 20, offset + (1 if first else 2))
        footer(foot, fields, first, offset, count, 'NUMPAGES' if standalone else 'SECTIONPAGES')


def picture(p, box):
    """Embed the original bitmap or an SVG with an independent PNG preview."""
    image = box.replacement
    width, height = box.width, box.height
    scale = min(1, Mm(175) / px(width), Mm(207) / px(height))
    svg = None
    if hasattr(image, '_svg'):
        from base64 import b64encode
        from copy import deepcopy
        import pypdfium2 as pdfium
        from weasyprint import HTML

        root = deepcopy(image._svg.tree._etree_node)
        # HTML's SVG parser exposes xmlns declarations as ordinary attributes.
        for node in root.iter():
            for attr in list(node.attrib):
                if attr.startswith('{http://www.w3.org/2000/xmlns/}'):
                    del node.attrib[attr]
        root.tail = None
        ET.register_namespace('', 'http://www.w3.org/2000/svg')
        svg = ET.tostring(root, encoding='utf-8')
        data = b64encode(svg).decode('ascii')
        preview = HTML(string=f'<style>@page{{size:{width}px {height}px;margin:0}}'
                       'body{margin:0}img{display:block;width:100%;height:auto}</style>'
                       f'<img src="data:image/svg+xml;base64,{data}">')
        stream = BytesIO()
        with pdfium.PdfDocument(preview.write_pdf()) as pdf:
            bitmap = pdf[0].render(scale=3)
            bitmap.to_pil().save(stream, 'PNG')
            bitmap.close()
    else:
        stream = BytesIO(image.image_data.data)
    shape = p.add_run().add_picture(stream, px(width * scale), px(height * scale))
    shape._inline.docPr.set('descr', box.element.get('alt', 'Схема'))
    if svg:
        from docx.opc.constants import RELATIONSHIP_TYPE as RT
        from docx.opc.part import Part
        package = p.part.package
        part = Part(package.next_partname('/word/media/vector%d.svg'), 'image/svg+xml', svg, package)
        rid = p.part.relate_to(part, RT.IMAGE)
        extensions = element('a:extLst')
        extensions.append(parse_xml(f'''
          <a:ext {nsdecls("a", "r")} uri="{{96DAC541-7B7A-43D3-8B79-37D633B846F1}}">
            <asvg:svgBlip xmlns:asvg="http://schemas.microsoft.com/office/drawing/2016/SVG/main"
              r:embed="{rid}"/>
          </a:ext>'''))
        shape._inline.graphic.graphicData.pic.blipFill.blip.append(extensions)


def classes(node):
    return node.get('class', '').split()


def marker_gap(p, font):
    # A 10 pt en space is 5 pt wide, like the CSS margin on list markers.
    # An ordinary space would stretch with a justified line.
    gap = p.add_run('\u2002')
    gap.font.name = font
    gap.font.size = Pt(10)


class Note:
    """Read the unsplit HTML tree. Word owns paragraph and table pagination."""
    def __init__(self, doc, document, offset, font):
        self.doc = doc
        self.body = document.pages[0]._page_box.children[0].element.find('body')
        self.font = font
        for level in range(1, 7):
            style = doc.styles[f'Heading {level}']
            style.font.color.rgb = RGBColor(0, 0, 0)
            style.font.name = font
            style.font.size = Pt(14)
            style.font.bold = False
        self.images = {}
        self.tables = {}
        self.bookmarks = {}
        for page_no, page in enumerate(document.pages, offset + 1):
            for name in page.anchors:
                self.bookmarks.setdefault(name, (len(self.bookmarks) + 1, page_no))
            for box in page._page_box.descendants():
                if isinstance(box, ReplacedBox):
                    self.images[box.element] = box
                elif isinstance(box, TableBox):
                    self.tables.setdefault(box.element, []).append(box)
        self.new_page = False
        self.started = False

    def write(self):
        for node in self.body:
            self.block(node)

    def bookmark(self, p, node):
        key = node.get('id')
        if key in self.bookmarks:
            index, _ = self.bookmarks[key]
            p._p.append(element('w:bookmarkStart', id=index, name=f'STO{index}'))
            p._p.append(element('w:bookmarkEnd', id=index))

    def paragraph(self, node, *, center=False, indent=True, heading=0):
        p = self.doc.add_paragraph(style=f'Heading {heading}' if heading else 'Normal')
        fmt = p.paragraph_format
        fmt.page_break_before = self.started and (self.new_page or heading == 1)
        self.new_page = False
        self.started = True
        fmt.line_spacing = Pt(24)
        fmt.space_before = Pt(24 if heading > 1 and not fmt.page_break_before else 0)
        fmt.space_after = Pt(24 if heading else 0)
        fmt.first_line_indent = Mm(12.5 if indent and not center else 0)
        p.alignment = Align.CENTER if center else Align.LEFT if heading else Align.JUSTIFY
        self.bookmark(p, node)
        return p

    def inline(self, p, node, size=14, italic=False, script=None):
        def text(value):
            if not value:
                return
            run = p.add_run(value)
            run.font.name = self.font
            run.font.size = Pt(size)
            run.bold = False
            run.italic = italic
            if script == 'sub':
                run.font.subscript = True
            if script == 'sup':
                run.font.superscript = True

        text(node.text)
        for child in node:
            if child.tag == 'br':
                p.add_run().add_break()
            elif child.tag in ('ul', 'ol'):
                self.list_items(child, (p.paragraph_format.left_indent or 0) + Mm(12.5))
                continue
            elif child in self.images:
                picture(p, self.images[child])
            elif child.tag == 'img':
                text(child.get('alt', ''))
            elif isinstance(child.tag, str):
                if 'sto-appendix' in classes(node):
                    p.add_run().add_break()
                if 'formula-number' in classes(child):
                    p.add_run('\t')
                if 'frac' in classes(child) and len(child) == 2:
                    fraction = element('m:f')
                    for tag, term in zip(('m:num', 'm:den'), child):
                        arg = element(tag)
                        mr = element('m:r')
                        mt = element('m:t')
                        mt.text = ''.join(term.itertext())
                        mr.append(mt)
                        arg.append(mr)
                        fraction.append(arg)
                    math = element('m:oMath')
                    math.append(fraction)
                    p._p.append(math)
                else:
                    emphasis = child.tag in ('strong', 'em', 'b', 'i') or 'formula-body' in classes(child)
                    self.inline(p, child, size, italic or emphasis,
                                child.tag if child.tag in ('sub', 'sup') else script)
                if 'list-marker' in classes(child):
                    marker_gap(p, self.font)
            if node.tag != 'li' or (child.tail or '').strip():
                text(child.tail)

    def list_items(self, node, indent=0):
        for i, li in enumerate(node.findall('li'), 1):
            p = self.paragraph(li)
            p.paragraph_format.left_indent = indent
            p.add_run('–' if node.tag == 'ul' else f'{li.get("data-letter", i)})')
            marker_gap(p, self.font)
            self.inline(p, li)

    def contents(self, node):
        # Keep a result for readers that do not calculate fields on open.
        # Word replaces the entire range when the user updates the TOC.
        links = [a for a in node.iter('a') if a.get('href', '').startswith('#')]
        if not links:
            return
        for depth in range(4):
            name = f'TOC {depth + 1}'
            styles = self.doc.styles
            style = styles[name] if name in styles else styles.add_style(name, WD_STYLE_TYPE.PARAGRAPH)
            style.base_style = styles['Normal']
            fmt = style.paragraph_format
            fmt.left_indent = Mm(depth * 10)
            fmt.line_spacing = Pt(24)
            fmt.tab_stops.add_tab_stop(Mm(175), WD_TAB_ALIGNMENT.RIGHT, WD_TAB_LEADER.DOTS)
        levels = {h.get('id'): h.tag[1] for h in self.body.iter() if h.tag in ('h1', 'h2', 'h3', 'h4')}
        for i, link in enumerate(links):
            key = link.get('href')[1:]
            p = self.paragraph(link, indent=False)
            p.style = 'TOC ' + levels.get(key, '1')
            p.alignment = Align.LEFT
            if i == 0:
                p.add_run()._r.append(element('w:fldChar', fldCharType='begin', dirty='true'))
                instruction = element('w:instrText')
                instruction.set(qn('xml:space'), 'preserve')
                instruction.text = r' TOC \o "1-4" \h \z \u '
                p.add_run()._r.append(instruction)
                p.add_run()._r.append(element('w:fldChar', fldCharType='separate'))
            self.inline(p, link)
            if key in self.bookmarks:
                index, page = self.bookmarks[key]
                p.add_run('\t')
                field(p, f'PAGEREF STO{index} \\h', page)
        p.add_run()._r.append(element('w:fldChar', fldCharType='end'))

    def table(self, node):
        rows = list(node.iter('tr'))
        if not rows:
            return
        fragments = self.tables.get(node, [])
        widths = fragments[0].column_widths if fragments else []
        title = rows[0].find('td[@data-sto-number]')
        if title is None:
            if self.new_page:
                self.paragraph(node).paragraph_format.line_spacing = Pt(1)
            self.table_part(rows, widths, together=False)
            return

        caption = rows.pop(0).find('td/p')
        # Use the first body row of each PDF fragment as a break point. Map
        # back to the original rows so repeated headers never duplicate data.
        headings = node.findall('thead/tr')[1:]
        data = rows[len(headings):]
        starts = {row.element for fragment in fragments[1:] for group in fragment.children
                  if group.element_tag == 'tbody' for row in group.children[:1]}
        cuts = [0] + [i for i, row in enumerate(data) if i and row in starts] + [len(data)]
        for i, (start, end) in enumerate(zip(cuts, cuts[1:])):
            self.new_page = self.new_page or i > 0
            p = self.paragraph(caption if i == 0 else node, indent=False)
            p.paragraph_format.keep_with_next = True
            if i == 0:
                self.inline(p, caption)
            else:
                p.add_run(table_continuation(title.get('data-sto-number'), last=end == len(data)))
            self.table_part(headings + data[start:end], widths, together=True)

    def table_part(self, rows, widths, *, together):
        self.started = True
        columns = max(sum(int(c.get('colspan', 1)) for c in r) for r in rows)
        table = self.doc.add_table(rows=len(rows), cols=columns)
        table.style = 'Table Grid'
        # Word otherwise gives every column an equal preferred width. Keep
        # auto-fit on so a later edit can still expand a column.
        if len(widths) == columns:
            for column, width in zip(table.columns, widths):
                column.width = px(width)
        margins = element('w:tblCellMar')
        for side in ('left', 'right'):
            margins.append(element('w:' + side, type='dxa', w=Pt(4).twips))
        table._tbl.tblPr.insert_element_before(margins, 'w:tblLook')
        for n, (row, tr) in enumerate(zip(table.rows, rows)):
            props = row._tr.get_or_add_trPr()
            props.append(element('w:cantSplit'))
            if tr.find('th') is not None:
                props.append(element('w:tblHeader'))
            cells = row.cells
            if len(widths) == columns:
                for cell, width in zip(cells, widths):
                    cell.width = px(width)
            index = 0
            for source in tr:
                cell = cells[index]
                span = int(source.get('colspan', 1))
                if span > 1:
                    cell = cell.merge(cells[index + span - 1])
                index += span
                p = cell.paragraphs[0]
                p.paragraph_format.keep_with_next = together and n < len(rows) - 1
                p.paragraph_format.line_spacing = 1.15
                p.paragraph_format.space_before = p.paragraph_format.space_after = Pt(2)
                self.inline(p, source, 12, source.tag == 'th')

    def block(self, node):
        tag = node.tag
        style = classes(node)
        if not isinstance(tag, str) or 'stamp' in style or tag in ('style', 'script'):
            return
        if 'page-break' in style or 'break-before: page' in node.get('style', '') or 'sto-continuation' in style:
            self.new_page = True
        if 'page-break' in style:
            return
        if 'toc' in style:
            self.contents(node)
        elif tag == 'table':
            self.table(node)
        elif tag in ('ol', 'ul'):
            self.list_items(node)
        elif tag in ('h1', 'h2', 'h3', 'h4', 'h5', 'h6'):
            center = tag == 'h1' and not node.get('id', '').startswith('sec:')
            p = self.paragraph(node, center=center, heading=int(tag[1]))
            self.inline(p, node)
            if center and 'sto-appendix' not in style:
                for run in p.runs:
                    run.text = run.text.upper()
        elif 'formula' in style:
            p = self.paragraph(node, indent=False)
            p.alignment = Align.LEFT
            p.paragraph_format.tab_stops.add_tab_stop(Mm(87.5), WD_TAB_ALIGNMENT.CENTER)
            p.paragraph_format.tab_stops.add_tab_stop(Mm(175), WD_TAB_ALIGNMENT.RIGHT)
            p.paragraph_format.line_spacing = 1.5
            p.add_run('\t')
            self.inline(p, node)
        elif node in self.images:
            p = self.paragraph(node, center=True)
            p.paragraph_format.line_spacing = 1.
            p.paragraph_format.keep_with_next = True
            picture(p, self.images[node])
        elif tag == 'pre':
            p = self.paragraph(node, indent=False)
            p.alignment = Align.LEFT
            p.paragraph_format.line_spacing = 1.
            run = p.add_run(''.join(node.itertext()))
            run.font.name = 'Consolas'
            run.font.size = Pt(10)
        elif (tag in ('div', 'section', 'figure', 'blockquote') and len(node)
              and not (node.text or '').strip() and not any((c.tail or '').strip() for c in node)):
            for child in node:
                self.block(child)
        else:
            has_image = any(child in self.images for child in node.iter())
            center = has_image or tag == 'figcaption' or bool({'figure-caption', 'structural-element'} & set(style))
            p = self.paragraph(node, center=center)
            if has_image:
                p.paragraph_format.line_spacing = 1.
                p.paragraph_format.keep_with_next = True
            if 'note' in style:
                p.add_run('Примечание – ')
            self.inline(p, node)
        if 'break-after: page' in node.get('style', ''):
            self.new_page = True
