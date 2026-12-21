"""Тип документа определяет шаблон, бланки и обозначение."""
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Work:
    label: str
    code: str
    assignment: str
    graduate: bool = False
    project: bool = False


WORKS = {
    "lab": Work("Лабораторная работа", "ЛР", ""),
    "course": Work("Курсовая работа", "КР", "курсовую работу"),
    "course_project": Work("Курсовой проект", "КП", "курсовой проект", project=True),
    "bachelor": Work("Бакалаврская работа", "БР", "бакалаврскую работу", graduate=True),
    "diploma": Work("Дипломная работа", "ДР", "дипломную работу", graduate=True),
    "diploma_project": Work("Дипломный проект", "ДП", "дипломный проект", graduate=True, project=True),
}
TYPES = {key: work.label for key, work in WORKS.items()}

LAB_FIELDS = {
    "lab_number": "Номер работы или номера через запятую",
    "discipline": "Дисциплина", "topic": "Тема", "department_short": "Кафедра",
    "group": "Группа", "author": "Автор", "supervisor": "Преподаватель",
    "author_label": "Подпись автора (например, Выполнила)",
    "reviewer_label": "Подпись преподавателя (например, Проверила)",
    "year": "Год",
}


TEMPLATE_DIR = Path(__file__).resolve().parents[1] / "assets" / "templates"


def template_body(kind):
    if kind not in TYPES:
        raise ValueError("Неизвестный тип работы")
    return (TEMPLATE_DIR / ("diploma.md" if kind == "bachelor" else f"{kind}.md")).read_text(encoding="utf-8").strip()



def document_type(metadata):
    kind = metadata.get("document_type", "course")
    if not isinstance(kind, str) or kind not in TYPES:
        raise ValueError("Допустимые значения document_type — " + ", ".join(WORKS))
    return kind


def lab_title(d):
    # Все значения экранированы при загрузке реквизитов.
    number = d["lab_number"] or "___"
    plural = any(c in number for c in ",;–—-")
    kind = "лабораторным работам" if plural else "лабораторной работе"
    return f"""<div class="lab-title">
      <div>Министерство науки и высшего образования Российской Федерации</div>
      <div class="university">ФГБОУ ВО «Тамбовский государственный технический университет»</div>
      <div class="department">Кафедра {d['department_short'] or d['department'] or 'САПР'}</div>
      <div class="subject">Отчёт по {kind} № {number}</div>
      <div class="discipline">по дисциплине «{d['discipline'] or '________________'}»</div>
      <div>{d['topic']}</div>
      <div class="spacer"></div><div class="signatures">{d['author_label'] or 'Выполнил'}: студент{'ка' if d['author_label']=='Выполнила' else ''} группы {d['group'] or '________'}<br>
      {d['author'] or '________________'}<br>
      {d['reviewer_label'] or 'Проверил'}: {d['supervisor'] or '________________'}</div>
      <div>Тамбов {d['year']}</div>
    </div>"""
