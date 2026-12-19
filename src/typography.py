"""Нормализация тире в текстовых узлах без изменения HTML-атрибутов."""

from html import unescape
from html.parser import HTMLParser


def normalize_dashes(html):
    line_starts = [0]
    line_starts.extend(i + 1 for i, char in enumerate(html) if char == "\n")
    edits = []

    class TextParser(HTMLParser):
        def handle_data(self, data):
            if "—" in data and not self.cdata_elem:
                self.replace(data, data.replace("—", "–"))

        def handle_entityref(self, name):
            self.handle_charref(name)

        def handle_charref(self, name):
            line, column = self.getpos()
            start = line_starts[line - 1] + column
            end = start + len(name) + (2 if html[start:start + 2] == "&#" else 1)
            if html[end:end + 1] == ";":
                end += 1
            entity = html[start:end]
            if unescape(entity) == "—":
                self.replace(entity, "–")

        def replace(self, original, replacement):
            line, column = self.getpos()
            start = line_starts[line - 1] + column
            edits.append((start, start + len(original), replacement))

    parser = TextParser(convert_charrefs=False)
    parser.feed(html)
    parser.close()
    chunks = []
    end = 0
    for start, stop, replacement in edits:
        chunks.extend((html[end:start], replacement))
        end = stop
    chunks.append(html[end:])
    return "".join(chunks)
