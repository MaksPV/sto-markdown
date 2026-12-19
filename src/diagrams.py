"""Векторные схемы по образцам приложений А–В ТГТУ."""

from functools import lru_cache
from html import escape
import json
from pathlib import Path
import re

from PIL import ImageFont

from typography import normalize_dashes

FONT = Path(__file__).resolve().parents[1] / "assets/fonts/timesnewromanpsmt.ttf"


@lru_cache(maxsize=8)
def font(size):
    return ImageFont.truetype(str(FONT), size)



def label(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"ожидается непустая строка, получено {value!r}")
    return value.strip()


def wrap(text, width, size):
    """Перенос по словам с учётом метрик шрифта и явных разрывов."""
    measure = font(size).getlength
    lines = []
    for paragraph in label(text).splitlines():
        current = ""
        for word in paragraph.split(" "):
            if current and measure(current + " " + word) > width:
                lines.append(current)
                current = ""
            if measure(word) > width:
                raise ValueError(f"слишком длинное слово для блока: {word}")
            current = (current + " " + word).strip()
        lines.append(current)
    return lines


class Drawing:
    def __init__(self):
        self.parts = []

    def box(self, x, y, w, h, fill="white", radius=0):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{radius}" '
                          f'fill="{fill}" stroke="#111" stroke-width="1.3"/>')

    def path(self, points, fill="none"):
        coords = " ".join(f"{x},{y}" for x, y in points)
        self.parts.append(f'<polyline points="{coords}" stroke="#111" stroke-width="1.4" fill="{fill}"/>')

    def text(self, x, y, lines, size=18, *, left=False, bold=False, color="black"):
        anchor = "start" if left else "middle"
        weight = "bold" if bold else "normal"
        for i, line in enumerate(lines):
            baseline = y + (i - (len(lines) - 1) / 2) * (size + 4) + size * .33
            self.parts.append(f'<text x="{x}" y="{baseline}" text-anchor="{anchor}" '
                              f'font-size="{size}" font-weight="{weight}" fill="{color}">'
                              f'{escape(line)}</text>')

    def svg(self, w, h, rotate=False):
        content = "".join(self.parts)
        if rotate:
            content = f'<g transform="translate(0 {w}) rotate(-90)">{content}</g>'
            w, h = h, w
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" '
                f'viewBox="0 0 {w} {h}" font-family="Times New Roman, Liberation Serif, serif">'
                f'{content}</svg>')


def structure(spec):
    subs = spec["subsystems"]
    shared = spec.get("shared", {})
    if not isinstance(subs, dict) or not subs or not isinstance(shared, dict):
        raise ValueError("subsystems и shared должны быть объектами с названиями разделов")
    color = spec.get("color", False)
    palette = ["#167326", "#6334af", "#bd2424", "#1273a4"]
    canvas = Drawing()
    gap = 14
    count = min(len(subs), 2 if color else 4)
    main = max(660, count * 270 + (count - 1) * gap)
    width = main + gap * 2 + (400 if shared and color else 0)

    def panel(name, groups, w, fill):
        # Измеряем строки до отрисовки, чтобы выровнять низ соседних панелей.
        if not isinstance(groups, dict) or not groups:
            raise ValueError("для подсистемы нужны разделы обеспечения")
        bands = []
        if name is not None:
            bands.append((wrap(name, (w - 16) * .93, 18), fill))
        for heading, items in groups.items():
            stripe = ("#52677c" if name is None else "#f0e486") if color else "white"
            bands.append((wrap(heading, (w - 16) * .93, 18), stripe))
            if not isinstance(items, list) or not items:
                raise ValueError(f"{heading}: нужен список элементов")
            lines = []
            for n, item in enumerate(items, 1):
                rows = wrap(item, w - 46, 18)
                lines.extend([f"{n}. {rows[0]}"] + ["    " + row for row in rows[1:]])
            bands.append((lines, None))
        heights = [22 * len(lines) + (10 if bg else 22) for lines, bg in bands]

        def paint(x, y, height):
            extra = (height - sum(heights)) / len(groups)
            for (lines, bg), h in zip(bands, heights):
                if not bg:
                    h += extra
                canvas.box(x, y, w, h, bg or "white")
                ink = "white" if bg in palette or bg == "#52677c" else "black"
                canvas.text(x + (w / 2 if bg else 12), y + h / 2, lines,
                            left=not bg, bold=bool(bg), color=ink)
                y += h

        return sum(heights), paint

    title = wrap(spec["title"], (width - 20) * .93, 21)
    title_height = len(title) * 25 + 10
    canvas.box(2, 2, width - 4, title_height, "#ff8c35" if color else "white")
    canvas.text(width / 2, 2 + title_height / 2, title, 21, bold=True)
    top = 2 + title_height + gap
    entries = list(subs.items())
    rows = []
    for start in range(0, len(entries), count):
        row = entries[start:start + count]
        w = (main + gap) / len(row) - gap
        panels = [panel(name, groups, w, palette[(start + i) % len(palette)] if color else "white")
                  for i, (name, groups) in enumerate(row)]
        rows.append((max(h for h, _ in panels), w, panels))
    total = sum(h for h, _, _ in rows) + gap * (len(rows) - 1)
    extra = 0
    if shared and color:
        shared_h, paint_shared = panel(None, shared, 400 - gap, None)
        paint_shared(main + 2 * gap, top, max(total, shared_h))
        extra = max(0, shared_h - total) / len(rows)
    y = top
    for height, w, panels in rows:
        for i, (_, paint) in enumerate(panels):
            paint(gap + i * (w + gap), y, height + extra)
        y += height + extra + gap
    if shared and not color:
        height, paint = panel(None, shared, main, None)
        paint(gap, y, height)
        y += height + gap
    canvas.box(2, 2, width - 4, y - 2, "none")
    return canvas.svg(width, y + 2, spec.get("rotate", color and width > y))


def flow(spec):
    """Вложенные ветви занимают непересекающиеся полосы и сходятся под блоками."""
    canvas = Drawing()

    def lanes(steps):
        if not isinstance(steps, list):
            raise ValueError("steps, yes и no должны быть списками")
        width = 1
        for step in steps:
            if isinstance(step, dict):
                label(step["if"])
                width = max(width, lanes(step["yes"]) + lanes(step["no"]))
            else:
                label(step)
        return width

    def block(x, y, name, terminal=False):
        lines = wrap(name, 186 if terminal else 210, 18)
        h = len(lines) * 22 + 28
        w = 200 if terminal else 230
        canvas.box(x - w / 2, y, w, h, radius=h / 2 if terminal else 0)
        canvas.text(x, y + h / 2, lines)
        return y + h

    def arrow(x, y, end):
        canvas.path([(x, y), (x, end)])
        canvas.path([(x - 5, end - 10), (x, end), (x + 5, end - 10)])

    def sequence(steps, x, y):
        for step in steps:
            arrow(x, y, y + 36)
            y += 36
            if isinstance(step, str):
                y = block(x, y, step)
                continue
            lines = wrap(step["if"], 136, 18)
            half = 30 + 18 * len(lines)
            mid = y + half
            canvas.path([(x, y), (x + 124, mid), (x, mid + half), (x - 124, mid), (x, y)])
            canvas.text(x, mid, lines)
            left = x - lanes(step["no"]) * 150
            right = x + lanes(step["yes"]) * 150
            ends = []
            for side, dest, key, answer in [(-1, left, "yes", "Да"), (1, right, "no", "Нет")]:
                # Верхняя сторона следующего блока должна лежать ниже ромба.
                turn = mid + half - 20
                canvas.path([(x + side * 124, mid), (dest, mid), (dest, turn)])
                canvas.text(dest, mid - 16, [answer])
                ends.append(sequence(step[key], dest, turn))
            y = max(*ends, mid + half) + 24
            canvas.path([(left, ends[0]), (left, y), (right, y), (right, ends[1])])
        return y

    steps = spec["steps"]
    if not steps:
        raise ValueError("нужен хотя бы один шаг")
    width = max(540, lanes(steps) * 300)
    center = width / 2
    y = block(center, 3, spec.get("start", "Начало"), True)
    y = sequence(steps, center, y)
    arrow(center, y, y + 36)
    y = block(center, y + 36, spec.get("end", "Конец"), True)
    return canvas.svg(width, y + 3)


def database(spec):
    """Два столбца таблиц, соединения привязаны к строкам ключей."""
    canvas = Drawing()
    tables = spec["tables"]
    if not isinstance(tables, dict) or not tables:
        raise ValueError("tables должен содержать таблицы и их поля")
    links = []
    fields = {}
    widths = [140, 80]
    for name, rows in tables.items():
        if not isinstance(rows, list) or not rows:
            raise ValueError(f"{name}: нужен список полей")
        name = label(name)
        fields[name] = []
        for raw in rows:
            column, _, ref = label(raw).partition("->")
            parts = column.split()
            key = parts.pop(0) if parts and parts[0] in ("PK", "FK") else ""
            if len(parts) < 2 or (key == "FK") != bool(ref.strip()):
                raise ValueError(f"{name}: неверное поле {raw}, пример FK user_id bigint -> Users.id")
            field, dtype = parts[0], " ".join(parts[1:])
            if ref:
                links.append((f"{name}.{field}", ref.strip()))
            fields[name].append((key, field, dtype))
            for i, text in enumerate((field, dtype)):
                widths[i] = max(widths[i], int(font(18).getlength(text)) + 20)
    width = max(sum(widths) + 52, max(int(font(20).getlength(name)) + 35 for name in fields))
    gutter = max(72, 12 * len(links) + 24)
    heights = [4, 4]
    ports = {}
    for i, (name, rows) in enumerate(fields.items()):
        side = i % 2
        x, y = gutter + side * (width + gutter), heights[side]
        canvas.box(x, y, width, 30 + 27 * len(rows))
        canvas.box(x, y, width, 30, "#e4e6e9")
        canvas.text(x + 8, y + 15, [name], 19, left=True, bold=True)
        for j, (key, field, dtype) in enumerate(rows):
            cy = y + 44 + 27 * j
            full = f"{name}.{field}"
            if full in ports:
                raise ValueError(f"повторное поле {full}")
            ports[full] = (side, x, cy)
            for dx, text in [(7, key), (46, field), (46 + widths[0], dtype)]:
                canvas.text(x + dx, cy, [text], left=True)
        heights[side] += 27 * len(rows) + 72

    for i, (source, target) in enumerate(links):
        if target not in ports:
            raise ValueError(f"{source}: неизвестное поле {target}")
        a, x, y = ports[source]
        b, tx, ty = ports[target]
        offset = 14 + i * 12
        if a == b:
            x += width * a
            tx += width * b
            bend = x + (1 if a else -1) * offset
        else:
            x += width * b
            tx += width * a
            bend = width + gutter + offset
        canvas.path([(x, y), (bend, y), (bend, ty), (tx, ty)])
        canvas.parts.append(f'<circle cx="{x}" cy="{y}" r="5" fill="black"/>')
    return canvas.svg(min(len(tables), 2) * (width + gutter) + gutter, max(heights) - 38)


KINDS = {
    "structure": (structure, "Структурная схема системы"),
    "flow": (flow, "Функциональная схема системы"),
    "db": (database, "Даталогическая модель системы"),
}

FENCES = re.compile(r"^(?P<fence>`{3,}|~{3,})(?P<lang>[^\n]*)\n(?P<body>.*?)^(?P=fence)[ \t]*$",
                    re.MULTILINE | re.DOTALL)


def prepare_diagrams(markdown, svg_dir=None):
    """Создать заголовки до разбора Markdown, вставить SVG после построения содержания."""
    diagrams = {}
    statuses = {}
    previous = None

    def replace(match):
        nonlocal previous
        lang = match["lang"].strip()
        if not lang.startswith("sto-"):
            return match.group()
        kind = lang[4:]
        line = markdown.count("\n", 0, match.start()) + 1
        try:
            if kind not in KINDS:
                raise ValueError("ожидается sto-structure, sto-flow или sto-db")
            draw, title = KINDS[kind]
            spec = json.loads(match["body"])
            if not isinstance(spec, dict):
                raise ValueError("ожидается JSON-объект")
            svg = draw(spec)
            caption = escape(label(spec.get("caption", title)))
            appendix = spec.get("appendix")
            if appendix is not None:
                if not re.fullmatch(r"[А-Я]|[a-z][a-z0-9_-]*", appendix):
                    raise ValueError("appendix должен быть русской буквой или ключом на латинице")
            key = spec.get("id")
            if key is not None and not re.fullmatch(r"[\w.-]+", key):
                raise ValueError("id должен быть ключом без пробелов")
            if "status" in spec and not appendix:
                raise ValueError("для status укажите букву приложения в appendix")
            status = label(spec.get("status", statuses.get(appendix, "обязательное")))
            if status.startswith("(") and status.endswith(")"):
                status = status[1:-1]
            if status not in ("обязательное", "справочное"):
                raise ValueError("status должен быть «обязательное» или «справочное»")
            if appendix in statuses and statuses[appendix] != status:
                raise ValueError(f"разные статусы у рисунков приложения {appendix}")
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise ValueError(f"{lang}, строка {line}: {exc}") from exc

        index = len(diagrams) + 1
        token = f"STO-DIAGRAM-{index}-PLACEHOLDER"
        attrs = f' id="fig:{key}"' if key else ""
        heading = ""
        cls = "sto-figure"
        if appendix:
            if appendix not in statuses:
                statuses[appendix] = status
                style = " .informative" if status == "справочное" else ""
                heading = f"# {title} {{#app:{appendix}{style}}}\n\n"
            elif previous != (appendix, kind):
                raise ValueError(f"строка {line}: объедините схемы приложения {appendix} одного типа")
            else:
                cls += " sto-continuation"
        previous = (appendix, kind)
        if svg_dir:
            svg_dir.mkdir(parents=True, exist_ok=True)
            (svg_dir / f"{index:02}-{kind}.svg").write_text(normalize_dashes(svg), encoding="utf-8")
        diagrams[token] = f'<figure class="{cls}"{attrs}>{svg}<figcaption>{caption}</figcaption></figure>'
        return f"\n\n{heading}{token}\n\n"

    return FENCES.sub(replace, markdown), diagrams
