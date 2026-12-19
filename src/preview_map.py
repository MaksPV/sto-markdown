"""Match source words to positions in the final WeasyPrint layout."""
from difflib import SequenceMatcher
import re


def text_boxes(box):
    element = box.element
    if element is not None:
        classes = set(element.get("class", "").split())
        if classes & {"stamp", "toc", "structural-element", "bibliography", "sto-sources"}:
            return
    if hasattr(box, "text") and isinstance(box.text, str):
        yield box
    for child in getattr(box, "children", ()):
        yield from text_boxes(child)


def positions(source, pages, offset):
    """Fractional Markdown line and fractional page, both zero-based."""
    original, lines = [], []
    for line, text in enumerate(source.splitlines()):
        if text.strip() == r"\newpage":
            continue
        for match in re.finditer(r"\w+", text):
            original.append(match[0].casefold())
            lines.append(line + match.start() / len(text))

    rendered, heights = [], []
    for page_number, page in enumerate(pages, offset):
        for box in text_boxes(page._page_box):
            for word in re.findall(r"\w+", box.text):
                rendered.append(word.casefold())
                heights.append(page_number + box.position_y / page.height)

    # Keep one anchor per printed line and ignore out-of-order running content.
    anchors = []
    # Word triples distinguish repeated headings and common words in long documents.
    def triples(words):
        return list(zip(words, words[1:], words[2:]))

    if len(rendered) > 200:
        original, rendered = triples(original), triples(rendered)
    for a, b, count in SequenceMatcher(None, original, rendered).get_matching_blocks():
        for i in range(count):
            y = heights[b+i]
            if not anchors or y > anchors[-1][1] + .006:
                anchors.append((round(lines[a+i], 6), round(y, 6)))
    return anchors
