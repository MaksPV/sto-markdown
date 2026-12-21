"""Графическая часть проектов и ведомость. Встроенные рисунки остаются в ПЗ."""
from dataclasses import dataclass
from html import escape
import re

from diagrams import FENCES, KINDS, label
from forms import stamps
from inputs import parse_object
from typography import normalize_dashes


@dataclass(frozen=True)
class Sheet:
    code: str
    caption: str
    kind: str
    spec: dict

    def designation(self, fields):
        return f'{fields["work"]} 2D-{self.code}'

    def draw(self):
        try:
            return KINDS[self.kind][0](self.spec)
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise ValueError(f"Лист {self.code} — {exc}") from exc


def extract_sheets(text, project):
    sheets = []
    codes = set()

    def replace(match):
        language = match["lang"].strip()
        if not language.startswith("sto-") or language[4:] not in KINDS:
            return match.group()
        kind = language[4:]
        spec = parse_object(match["body"])
        if "sheet" not in spec:
            return match.group()
        if not project:
            raise ValueError("Отдельный графический лист доступен только в проекте.")
        code = label(spec["sheet"]).upper()
        if not re.fullmatch(r"[А-ЯA-Z0-9]{1,8}", code):
            raise ValueError("Код листа должен содержать от 1 до 8 букв или цифр.")
        if code in codes:
            raise ValueError(f"Повтор кода графического листа {code}")
        if {"appendix", "status", "id"} & spec.keys():
            raise ValueError(f"Лист {code} — уберите метку рисунка, приложение и статус или очистите код листа.")
        codes.add(code)
        caption = escape(label(spec.get("caption", KINDS[kind][1])))
        sheets.append(Sheet(code, caption, kind, spec))
        # Сохранить номера строк для синхронизации с предпросмотром.
        return "\n" * match.group().count("\n")

    return FENCES.sub(replace, text), sheets


def inventory(fields, sheets, counts):
    rows = [(fields["code"] + "-" + code, title, counts.get(part, 1))
            for part, code, title in (("title", "ТЛ", "Титульный лист"),
                                      ("assignment", "ЗД", "Задание"),
                                      ("note", "ПЗ", "Пояснительная записка"))]
    rows.extend((s.designation(fields), s.caption, 1) for s in sheets)
    body = "".join(f"<tr><td>{i}</td><td>А4</td><td>{code}</td><td>{title}</td>"
                   f"<td>{count}</td><td>–</td><td></td></tr>"
                   for i, (code, title, count) in enumerate(rows, 1))
    stamp = stamps(dict(fields, pz=fields["code"] + "-ВП", doc_title="Ведомость проекта"))
    return stamp + f"""<h1>Ведомость проекта</h1><table>
      <thead><tr><th>№ строки</th><th>Формат</th><th>Обозначение</th>
      <th>Наименование</th><th>Листов</th><th>№ экз.</th><th>Примечание</th></tr></thead>
      <tbody>{body}</tbody></table>"""


def drawing(fields, sheet, svg_dir):
    svg = sheet.draw()
    if svg_dir:
        svg_dir.mkdir(parents=True, exist_ok=True)
        (svg_dir / f"sheet-{sheet.code}.svg").write_text(normalize_dashes(svg), encoding="utf-8")
    stamp = stamps(dict(fields, pz=sheet.designation(fields), short_topic=sheet.caption,
                        doc_title=""), drawing=True)
    return stamp + '<div class="drawing">' + svg + '</div>'
