"""Check editable content and, optionally, pagination in LibreOffice."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from docx import Document
from docx.oxml.ns import qn
import pypdfium2 as pdfium

ROOT = Path(__file__).resolve().parents[1]


class WordExport(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)

    def convert(self, source, output, *options):
        subprocess.run([sys.executable, ROOT / 'src/main.py', source, *options, '-o', output],
                       check=True, stdout=subprocess.PIPE)

    def test_project(self):
        path = self.root / 'Проект.DOCX'
        self.convert(ROOT / 'samples/course_project.md', path, '--duplex')
        doc = Document(path)
        text = '\n'.join(p.text for p in doc.paragraphs)
        self.assertIn('ВЕДОМОСТЬ ПРОЕКТА', text)
        self.assertIn('ВВЕДЕНИЕ', text)
        self.assertIn('Б.Б. Примеров', doc.element.xml)
        self.assertEqual(doc.tables[-1].rows[-1].cells[-1].text, 'Сообщение об ошибке')
        self.assertAlmostEqual(doc.sections[0].page_width.mm, 210, places=1)
        note = next(section for section in doc.sections if section.different_first_page_header_footer)
        self.assertTrue(note.even_page_footer.tables)
        self.assertIn('SECTIONPAGES', note.first_page_footer._element.xml)
        self.assertIn('ТГТУ.10.05.03.001 КП ТЭ-ПЗ', note.footer._element.xml)

    def test_editable_note(self):
        path = self.root / 'ПЗ.docx'
        self.convert(ROOT / 'samples/single.md', path, '--parts', 'note', '--toc')
        doc = Document(path)
        self.assertEqual(len(doc.sections), 1)
        self.assertFalse(list(doc.element.iter(qn('wp:anchor'))))
        self.assertEqual(len(doc.inline_shapes), 1)
        self.assertTrue(any(part.content_type == 'image/svg+xml' for part in doc.part.package.parts))
        self.assertTrue(any('Δt = t2' in p.text for p in doc.paragraphs))
        instructions = [node.text.strip() for node in doc.element.iter(qn('w:instrText'))]
        self.assertTrue(any(i.startswith('PAGEREF') for i in instructions))
        self.assertEqual([i for i in instructions if i.startswith('TOC ')], [r'TOC \o "1-4" \h \z \u'])
        self.assertIn('Heading 2', [p.style.name for p in doc.paragraphs])
        self.assertIn('TOC 2', [p.style.name for p in doc.paragraphs])
        section = doc.sections[0]
        self.assertTrue(section.different_first_page_header_footer)
        for header in (section.header, section.first_page_header):
            self.assertIn('v:rect', header._element.xml)
            self.assertIn(' PAGE ', header._element.xml)
        first = section.first_page_footer.tables[0]
        regular = section.footer.tables[0]
        self.assertEqual((len(first.rows), len(regular.rows)), (8, 3))
        for table in (first, regular):
            borders = table._tbl.tblPr.find(qn('w:tblBorders'))
            for side in ('left', 'right', 'bottom'):
                self.assertEqual(borders.find(qn('w:' + side)).get(qn('w:val')), 'nil')
        self.assertIn('NUMPAGES', first._tbl.xml)
        self.assertIn(' PAGE ', regular._tbl.xml)
        self.assertIn('БВТ999', first._tbl.xml)
        self.assertIn('ТГТУ.09.03.01.999 КР ТЭ-ПЗ', regular._tbl.xml)
        first.cell(3, 2).text = 'Иванов'
        regular.cell(0, 5).text = 'Изменённый шифр'
        doc.add_page_break()
        doc.add_paragraph('Дополнение к записке')
        doc.save(path)
        edited = Document(path).sections[0]
        self.assertEqual(edited.first_page_footer.tables[0].cell(3, 2).text, 'Иванов')
        self.assertEqual(edited.footer.tables[0].cell(0, 5).text, 'Изменённый шифр')
        if os.environ.get('STO_TEST_LIBREOFFICE'):
            with self.render_word(path) as pdf:
                pages = [page.get_textpage().get_text_bounded() for page in pdf]
                self.assertIn('Иванов', pages[0])
                self.assertIn('Дополнение к записке', pages[-1])
                for page in pages[1:]:
                    self.assertIn('Изменённый шифр', page)

    def render_word(self, word):
        out = self.root / 'check'
        out.mkdir()
        subprocess.run(['libreoffice', '-env:UserInstallation=' + (self.root / 'profile').as_uri(),
                        '--headless', '--convert-to', 'pdf', '--outdir', out, word], check=True)
        return pdfium.PdfDocument(out / word.with_suffix('.pdf').name)

    def test_bitmap_preserves_original(self):
        from zipfile import ZipFile
        source = self.root / 'image.md'
        source.write_text('![Пример](image.png){#fig:image}', encoding='utf-8')
        original = ROOT / 'samples/image.png'
        word = source.with_suffix('.docx')
        self.convert(source, word, '--base-dir', original.parent)
        with ZipFile(word) as archive:
            media = [key for key in archive.namelist() if key.startswith('word/media/')]
            self.assertEqual(len(media), 1)
            self.assertEqual(archive.read(media[0]), original.read_bytes())
        self.assertEqual(len(Document(word).inline_shapes), 1)

    def test_editable_forms(self):
        for kind in ('single', 'diploma', 'course_project', 'diploma_project'):
            with self.subTest(kind=kind):
                directory = self.root / kind
                self.convert(ROOT / f'samples/{kind}.md', directory, '--parts', 'title', 'assignment',
                             '--split-docx', '--agreed-by', 'И.И. Иванов')
                for name in ('title', 'assignment'):
                    doc = Document(directory / f'{name}.docx')
                    self.assertFalse(any(part.partname.startswith('/word/media/')
                                         for part in doc.part.package.parts))
                    self.assertIn('v:rect', doc.sections[0].header._element.xml)
                    self.assertEqual(len(doc.sections[0].footer.tables), 0)
                    self.assertNotIn('Heading 1', [p.style.name for p in doc.paragraphs])
                    self.assertIn('УТВЕРЖДАЮ', doc.element.xml)
                    self.assertIn('Б.Б. Примеров', doc.element.xml)
                    if name == 'title':
                        self.assertIn('Тамбов 2026', doc.sections[0].footer._element.xml)
                        self.assertIn('ТЭ-ТЛ', doc.element.xml)
                    else:
                        self.assertIn('ТЭ-ЗД', doc.element.xml)
                        self.assertIn('Задание принял к исполнению', doc.element.xml)
                        self.assertIn('И.И. Иванов', doc.element.xml)
                        self.assertNotIn('Тамбов 2026', doc.sections[0].footer._element.xml)
                        self.assertEqual(any(p.paragraph_format.page_break_before for p in doc.paragraphs),
                                         kind != 'single')

    def test_course_assignment(self):
        path = self.root / 'assignment.docx'
        self.convert(ROOT / 'samples/single.md', path, '--parts', 'assignment',
                     '--graphics', 'Схема навигации', '--assignment-duplex')
        doc = Document(path)
        self.assertNotIn('графического материала', doc.element.xml)
        self.assertNotIn('Схема навигации', doc.element.xml)
        entries = [p for p in doc.paragraphs if p.text.startswith(('Исходные данные', '1 ', '2 ', '3 '))]
        self.assertEqual(len(entries), 4)
        for p in entries:
            self.assertFalse(p.runs[0].italic)
            self.assertTrue(p.runs[1].italic and p.runs[1].underline)
            self.assertTrue(p.text.endswith('\t'))
        signatures = doc.tables[-1]
        self.assertEqual(signatures.cell(0, 3).text, 'В.В. Примеров')
        self.assertEqual(signatures.cell(2, 3).text, 'Б.Б. Примеров')
        self.assertNotIn('w:bottom', signatures.cell(0, 2)._tc.xml)

    def test_split_lab(self):
        self.convert(ROOT / 'samples/lab.md', self.root, '--split-docx')
        self.assertEqual({p.name for p in self.root.iterdir()}, {'title.docx', 'note.docx'})
        note = Document(self.root / 'note.docx')
        self.assertEqual(note.paragraphs[1].text, 'Цель работы')
        self.assertTrue(note.paragraphs[1].runs[0].bold)

    def test_column_widths_and_list_spacing(self):
        source = self.root / 'layout.md'
        source.write_text(
            'Результаты\n{: #tab:results}\n\n'
            '| № | Ситуация | Проверяемый результат |\n|---|---|---|\n'
            '| 1 | Рабочая станция | Монитор подключён и работает с заданной частотой |\n\n'
            'а) Образец\n\n- Пункт\n    - Вложение\n\n# Список\n\n1. Первый\n2. Второй\n\n'
            'Источник [@book].\n\n```sto-bibliography\n{"book": "Книга"}\n```\n', encoding='utf-8')
        word = source.with_suffix('.docx')
        self.convert(source, word)
        doc = Document(word)
        table, = doc.tables
        widths = [col.width.mm for col in table.columns]
        self.assertLess(widths[0], 15)
        self.assertLess(widths[1], widths[2])
        self.assertAlmostEqual(sum(widths), 175, delta=1)
        for row in table.rows:
            self.assertEqual([c.width.mm for c in row.cells], widths)
        self.assertTrue(table.rows[0].cells[0].paragraphs[0].paragraph_format.keep_with_next)
        self.assertFalse(table.rows[-1].cells[0].paragraphs[0].paragraph_format.keep_with_next)
        marked = [p for p in doc.paragraphs if '\u2002' in p.text]
        self.assertEqual([p.text.split('\u2002')[0] for p in marked], ['а)', '–', '–', '1)', '2)', '1)'])
        for p in marked:
            gap, = [r for r in p.runs if r.text == '\u2002']
            self.assertEqual(gap.font.size.pt, 10)

    def test_long_table_and_text(self):
        source = self.root / 'long.md'
        source.write_text(
            'Показатели\n{: #tab:long}\n\n| Параметр | Значение |\n|---|---|\n'
            + ''.join(f'| Позиция | {n} |\n' for n in range(110))
            + '\n\\newpage\n\n'
            + ('Разработка приложения на языке программирования для создания и редактирования '
               'научного документа на основе стандарта. ' * 5 + '\n\n') * 16, encoding='utf-8')
        word = source.with_suffix('.docx')
        self.convert(source, word)
        doc = Document(word)
        self.assertGreaterEqual(len(doc.tables), 3)
        captions = [p for p in doc.paragraphs if 'таблиц' in p.text.lower()]
        self.assertEqual([p.text for p in captions],
                         ['Таблица 1 – Показатели'] + ['Продолжение таблицы 1'] * (len(doc.tables) - 2)
                         + ['Окончание таблицы 1'])
        for p in captions[1:]:
            self.assertTrue(p.paragraph_format.page_break_before)
        for table in doc.tables:
            self.assertIn('w:tblHeader', table.rows[0]._tr.xml)
            self.assertEqual(table.cell(0, 0).text, 'Параметр')
        self.assertEqual([row.cells[1].text for table in doc.tables for row in table.rows[1:]],
                         list(map(str, range(110))))
        self.assertEqual(sum(p.text.startswith('Разработка') for p in doc.paragraphs), 16)
        self.assertFalse(list(doc.element.iter(qn('w:br'))))
        self.assertFalse(list(doc.inline_shapes))
        if os.environ.get('STO_TEST_LIBREOFFICE'):
            with self.render_word(word) as actual:
                pages = [p.get_textpage().get_text_bounded() for p in actual]
                parts = [text for text in pages if 'Позиция' in text]
                self.assertEqual(len(parts), len(captions))
                for caption, part in zip(captions, parts):
                    self.assertIn(caption.text, part)
                self.assertEqual(sum(t.count('Позиция') for t in parts), 110)
