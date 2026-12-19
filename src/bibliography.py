"""Нумерационный список по пп. 6.12, 7.9.5 СТО 07-2017."""

from datetime import datetime
import xml.etree.ElementTree as ET




def format_entry(node, record):
    if isinstance(record, str) and record.strip():
        node.text += record.strip()
        return
    if not isinstance(record, dict):
        raise ValueError("нужна строка или объект с реквизитами")

    def get(field, required=True):
        value = record.get(field, "")
        if not isinstance(value, (str, int)) or (required and not str(value).strip()):
            raise ValueError(f"заполните поле {field}")
        return str(value).strip()

    kind = get("type")
    title = get("title")
    authors = get("authors", kind in {"article", "book"})
    text = (authors + " " if authors else "") + title
    if kind == "article":
        text += f' // {get("journal")}. – {get("year")}.'
        if get("volume", False):
            text += f' – Т. {get("volume")}.'
        if get("issue", False):
            text += f' – № {get("issue")}.'
        text += f' – С. {get("pages")}.'
    elif kind in {"book", "standard"}:
        if kind == "standard":
            text = f'{get("code")}. {title}'
        elif get("edition", False):
            text += f'. – {get("edition")}'
        text += f'. – {get("city")} : {get("publisher")}, {get("year")}. – {get("pages")} с.'
    elif kind == "web":
        text += " [Электронный ресурс]."
    else:
        raise ValueError(f"неизвестный тип источника {kind!r}")
    node.text += text
    url = get("url", kind == "web")
    if url:
        if not url.startswith(("https://", "http://")):
            raise ValueError("url должен начинаться с https:// или http://")
        date = get("accessed")
        datetime.strptime(date, "%d.%m.%Y")
        node.text += " URL: "
        link = ET.SubElement(node, "a", href=url)
        link.text = url
        link.tail = f" (дата обращения: {date})."


def insert_bibliography(root, order, sources):
    if not order:
        return
    # Располагаем список перед приложениями и сносками, до построения содержания.
    position = next((i for i, node in enumerate(root)
                     if {"sto-appendix", "footnote"} & set(node.get("class", "").split())), len(root))
    heading = ET.Element("h1", {"id": "sto-sources", "class": "sto-sources"})
    heading.text = "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"
    root.insert(position, heading)
    entries = ET.Element("div", {"class": "bibliography"})
    for key, number in order.items():
        entry = ET.SubElement(entries, "p", id="bib-" + key)
        entry.text = f"{number})\u00a0"
        try:
            format_entry(entry, sources[key])
        except ValueError as exc:
            raise ValueError(f"источник {key}: {exc}") from exc
    root.insert(position + 1, entries)
