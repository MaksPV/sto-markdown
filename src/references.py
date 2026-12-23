"""Сбор меток и разрешение ссылок до построения оглавления Python-Markdown."""

from collections import Counter
import re
import xml.etree.ElementTree as ET

from markdown.inlinepatterns import InlineProcessor
from markdown.treeprocessors import Treeprocessor

from bibliography import insert_bibliography

NAMES = {"fig": "рисунок", "tab": "таблица", "eq": "формула", "sec": "раздел", "app": "приложение"}
KEY = r"[\w.-]+"


def table_continuation(number, *, last):
    prefix = "Окончание" if last else "Продолжение"
    return f"{prefix} таблицы {number}"


class ReferenceToken(InlineProcessor):
    def handleMatch(self, match, data):
        return ET.Element("sto-ref", value=match[1]), match.start(), match.end()


class References(Treeprocessor):
    def __init__(self, md, diagrams, sources, strict):
        super().__init__(md)
        self.diagrams = diagrams
        self.sources = sources
        self.strict = strict
        self.targets = {}
        self.citations = {}
        self.counters = Counter()
        self.appendix = ""
        self.levels = []
        self.letters = iter("АБВГДЕЖИКЛМНПРСТУФХЦШЩЭЮЯ")

    def register(self, key, number):
        if not re.fullmatch(r"(fig|tab|eq|sec|app):" + KEY, key):
            raise ValueError(f"некорректная метка {key!r}")
        if key in self.targets:
            raise ValueError(f"повтор метки {key}")
        self.targets[key] = number

    def next_number(self, kind, key):
        self.counters[kind, self.appendix] += 1
        number = str(self.counters[kind, self.appendix])
        if self.appendix:
            number = self.appendix + "." + number
        if key:
            self.register(key, number)
        return number

    def heading(self, node, key):
        if key.startswith("app:"):
            name = key[4:]
            if node.tag != "h1" or not re.fullmatch(r"[А-Я]|[a-z][a-z0-9_-]*", name):
                raise ValueError(f"{key}: приложение задаётся заголовком # и буквой или латинским ключом")
            if key in self.targets:
                raise ValueError(f"повтор метки {key}")
            fixed = re.fullmatch("[А-Я]", name)
            self.appendix = next((ch for ch in self.letters if not fixed or ch == name), "")
            if not self.appendix:
                raise ValueError(f"{key}: проверьте букву и порядок приложений")
            self.levels = []
            self.register(key, self.appendix)
            status = "справочное" if "informative" in node.get("class", "").split() else "обязательное"
            title = "".join(node.itertext()).strip()
            node[:] = []
            node.text = f"ПРИЛОЖЕНИЕ {self.appendix}"
            node.set("class", "sto-appendix")
            node.set("data-toc-label", node.text + " " + title)
            ET.SubElement(node, "span").text = f"({status})"
            ET.SubElement(node, "span").text = title
        elif key.startswith("sec:"):
            depth = int(node.tag[1]) - bool(self.appendix)
            if depth == 0:
                raise ValueError(f"{key}: используйте ## для раздела внутри приложения")
            if depth > len(self.levels) + 1:
                raise ValueError(f"{key}: нет пронумерованного родительского раздела")
            self.levels = (self.levels + [0])[:depth]
            self.levels[-1] += 1
            number = ".".join(map(str, self.levels))
            if self.appendix:
                number = self.appendix + "." + number
            node.text = number + " " + (node.text or "")
            self.register(key, number)

    def diagram(self, node, html):
        # Оставляем SVG в исходном виде, без преобразования пространств имён XML.
        svg = html[html.index("<svg"):html.index("</svg>") + 6]
        figure = ET.fromstring(html.replace(svg, ""))
        node.tag = "figure"
        node.attrib.update(figure.attrib)
        node.text = self.md.htmlStash.store(svg)
        caption = figure.find("figcaption")
        key = node.get("id")
        if key or self.appendix:
            number = self.next_number("fig", key)
            caption.text = f'Рисунок {number} – {caption.text}'
        node.append(caption)

    def collect(self, root):
        nodes = list(root)
        for i, node in enumerate(nodes):
            key = node.get("id", "")
            if re.fullmatch("h[1-6]", node.tag):
                self.heading(node, key)
            elif node.tag == "p" and node.text in self.diagrams:
                self.diagram(node, self.diagrams[node.text])
            elif node.tag == "p" and key.startswith("tab:"):
                if i + 1 >= len(nodes) or nodes[i + 1].tag != "table":
                    raise ValueError(f"{key}: под подписью ожидается таблица Markdown")
                number = self.next_number("tab", key)
                node.set("class", "table-caption")
                node.text = f"Таблица {number} – " + (node.text or "")
                header = nodes[i + 1].find("thead")
                if header is not None and len(header):
                    # Keep the title with the repeated column headings.
                    row = ET.Element("tr")
                    cell = ET.SubElement(row, "td", {
                        "colspan": str(len(header[0])), "data-sto-number": number,
                    })
                    root.remove(node)
                    cell.append(node)
                    header.insert(0, row)
            elif node.tag == "p" and key.startswith("eq:"):
                number = self.next_number("eq", key)
                node.tag = "div"
                node.set("class", "formula")
                content = ET.Element("span", {"class": "formula-body"})
                content.text, node.text = node.text, None
                content.extend(node)
                node[:] = [content]
                ET.SubElement(node, "span", {"class": "formula-number"}).text = f"({number})"
            elif node.tag == "p" and len(node) == 1 and node[0].tag == "img":
                image = node[0]
                key = image.get("id", key)
                if key.startswith("fig:"):
                    number = self.next_number("fig", key)
                    node.tag = "figure"
                    image.attrib.pop("id", None)
                    node.set("id", key)
                    caption = image.get("alt", "")
                    ET.SubElement(node, "figcaption").text = f"Рисунок {number}" + (
                        " – " + caption if caption else "")

    def resolve(self, node):
        value = node.attrib.pop("value")
        node.tag = "span"
        node.set("class", "sto-ref")
        key, sep, prefix = value.partition("|")
        kind = key.partition(":")[0]
        if ":" in key:
            if key not in self.targets:
                raise ValueError(f"не найдена метка [@{key}]")
            number = self.targets[key]
            if kind == "eq":
                number = f"({number})"
            if not sep:
                prefix = "" if kind == "eq" or (kind == "sec" and "." in number) else NAMES[kind]
            ET.SubElement(node, "a", href="#" + key).text = (prefix + " " if prefix else "") + number
            return
        node.text = "["
        for i, part in enumerate(re.split(r";\s*@", value)):
            source, comma, locator = part.partition(",")
            source = source.strip()
            if source not in self.sources:
                raise ValueError(f"не найден источник [@{source}] в блоке sto-bibliography")
            if not re.fullmatch(KEY, source):
                raise ValueError(f"некорректный ключ источника {source!r}")
            number = self.citations.setdefault(source, len(self.citations) + 1)
            if i:
                node[-1].tail = "; "
            link = ET.SubElement(node, "a", href="#bib-" + source)
            link.text = str(number) + (", " + locator.strip() if comma else "")
        node[-1].tail = "]"

    def run(self, root):
        self.collect(root)
        for node in root.iter("sto-ref"):
            self.resolve(node)
        if self.strict:
            used = {a.get("href", "")[1:] for a in root.iter("a") if a.get("href", "").startswith("#")}
            missing = (set(self.targets) - used) | (set(self.sources) - set(self.citations))
            if missing:
                raise ValueError("нет ссылок на: " + ", ".join(sorted(missing)))
        insert_bibliography(root, self.citations, self.sources)


def install_references(md, diagrams, sources, strict):
    md.inlinePatterns.register(ReferenceToken(r"\[@([^\]\n]+)\]", md), "sto-ref", 175)
    md.treeprocessors.register(References(md, diagrams, sources, strict), "sto-references", 6)
