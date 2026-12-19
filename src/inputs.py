"""Данные из технических блоков Markdown."""

import json
import re


def parse_object(text):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"повтор ключа {key!r}")
            result[key] = value
        return result

    data = json.loads(text, object_pairs_hook=unique)
    if not isinstance(data, dict):
        raise ValueError("ожидается JSON-объект")
    return data


def extract_inputs(text, *, spans=None):
    blocks = {}
    lines = text.splitlines(keepends=True)
    opening = re.compile(r"^ {0,3}(`{3,}|~{3,})(.*)$")
    i = 0
    while i < len(lines):
        match = opening.match(lines[i])
        if not match:
            i += 1
            continue
        start = i
        fence, kind = match[1], match[2].strip()
        closing = re.compile(r"^ {0,3}" + fence[0] + "{" + str(len(fence)) + r",}\s*$")
        i += 1
        while i < len(lines) and not closing.match(lines[i]):
            i += 1
        if kind in ("sto-metadata", "sto-bibliography"):
            location = f"{kind}, строка {start + 1}"
            if i == len(lines):
                raise ValueError(f"{location}: блок не закрыт")
            if kind in blocks:
                raise ValueError(f"{location}: повтор блока")
            try:
                blocks[kind] = parse_object("".join(lines[start + 1:i]))
            except ValueError as exc:
                raise ValueError(f"{location}: {exc}") from exc
            if spans is not None:
                spans[kind] = (start, i + 1)
            lines[start:i + 1] = ["\n"] * (i + 1 - start)
        i += 1
    return "".join(lines), blocks.get("sto-metadata", {}), blocks.get("sto-bibliography", {})
