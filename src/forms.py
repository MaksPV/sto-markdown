"""Бланки курсовой и выпускной работ и основные надписи пояснительной записки ТГТУ."""

from datetime import date
from html import escape
import re

import course_pack
from work_types import LAB_FIELDS, WORKS



DEFAULT_DESIGNATION = "ТГТУ.XX.XX.XX.XX.ХХХ КР ТЭ"
PDF_PARTS = {
    "title": ("Титульный лист", "ТЛ"),
    "inventory": ("Ведомость проекта", "ВП"),
    "assignment": ("Задание", "ЗД"),
    "note": ("Пояснительная записка", "ПЗ"),
    "drawings": ("Графическая часть", "2D"),
    **course_pack.PARTS,
}


FIELDS = {
    "doc_designation": "Обозначение работы или документа",
    "doc_title": "Наименование документа",
    "author": "Автор",
    "group": "Номер группы",
    "department": "Кафедра",
    "department_short": "Сокращение кафедры для штампа",
    "head": "Заведующий кафедрой",
    "supervisor": "Руководитель",
    "controller": "Нормоконтролёр",
    "topic": "Тема работы",
    "short_topic": "Краткая тема для штампа",
    "discipline": "Дисциплина",
    "program": "Код и наименование направления подготовки",
    "year": "Год защиты",
    "deadline": "Срок представления к защите",
    "initial_data": "Исходные данные",
    "question": "Вопрос для разработки (можно повторять)",
    "graphics": "Перечень графического материала",
    "agreed_by": "Согласование с предприятием (ФИО)",
}


COMMISSION = {f"member_{i}": f"Член комиссии {i}" for i in range(1, 4)}
DIPLOMA_FIELDS = {
    "specialization": "Специализация или профиль",
    "order_number": "Номер приказа об утверждении темы",
    "order_date": "Дата приказа",
    **{f"consultant_{i}": f"Консультант {i} (инициалы и фамилия)" for i in range(1, 4)},
    **{f"section_{i}": f"Раздел консультанта {i}" for i in range(1, 4)},
}


def designation_for(kind, value):
    # Код работы всегда берём из document_type.
    designation = value.strip() or DEFAULT_DESIGNATION
    match = re.search(r"\s+(ТЭ|ДЭ)(?:-(?:ПЗ|ТЛ|ЗД|ВП))?$", designation)
    prefix = designation[:match.start()] if match else designation
    prefix = re.sub(r"\s+(?:КР|КП|БР|ДР|ДП|ЛР)$", "", prefix)
    return f"{prefix} {WORKS[kind].code} {match[1] if match else 'ТЭ'}"


ALL_FIELDS = FIELDS | course_pack.FIELDS | DIPLOMA_FIELDS | COMMISSION | LAB_FIELDS


def add_fields(parser):
    parser.add_argument("--full", action="store_true", help="Добавить титульный лист и задание")
    parser.add_argument("--title-page", action="store_true", help="Добавить титульный лист")
    parser.add_argument("--assignment-page", action="store_true", help="Добавить лист задания")
    parser.add_argument("--assignment-duplex", action="store_true",
                        help="Проверить, что задание помещается на двух сторонах листа")
    for field, description in ALL_FIELDS.items():
        parser.add_argument("--" + field.replace("_", "-"), help=description,
                            action="append" if field == "question" else "store")


def load_fields(args, embedded):
    data = embedded.copy()
    kind = data.pop("document_type", "course")
    if data:
        unknown = data.keys() - (ALL_FIELDS.keys() - {"question"} | {"questions"})
        if unknown:
            raise ValueError("Неизвестные поля JSON: " + ", ".join(sorted(unknown)))
    questions = data.pop("questions", [])
    if not isinstance(questions, list) or not all(isinstance(q, str) for q in questions):
        raise ValueError("questions должен быть массивом строк")
    if not all(isinstance(value, str) for value in data.values()):
        raise ValueError("Значения полей, кроме questions, должны быть строками")
    for key in ALL_FIELDS:
        if key != "question":
            data[key] = (getattr(args, key) or data.get(key, "")).strip()
    data["kind"] = kind
    data["year"] = data["year"] or str(date.today().year)
    data["doc_title"] = data["doc_title"] or "Пояснительная записка"
    designation = designation_for(kind, data["doc_designation"])
    match = re.search(r"\s+(ТЭ|ДЭ)(?:-(?:ПЗ|ТЛ|ЗД))?$", designation)
    data["work"] = designation[:match.start()] if match else designation
    data["code"] = data["work"] + " " + (match[1] if match else "ТЭ")
    data["pz"] = data["code"] + "-ПЗ"
    return {key: escape(value) for key, value in data.items()}, [escape(q) for q in args.question or questions]


def line(label, value="", extra=""):
    return f'<div class="line {extra}"><span>{label}</span><i>{value}</i></div>'


def signature(label, name):
    return f"""<div class="signature"><span>{label}</span>
        <div class="sign">подпись, дата</div>
        <div class="name"><i>{name}</i>инициалы, фамилия</div></div>"""


def approval(label, role, name):
    return f"""<div class="approval">{label}<br>{role}
        <div class="signature"><div class="sign">подпись</div>
        <div class="name"><i>{name}</i>инициалы, фамилия</div></div>
        «____» ______________ 20___ г.</div>"""


def course_task(d, questions):
    """Нижняя часть задания на курсовую работу."""
    deadline = d["deadline"] or f'«____» ______________ {d["year"]} г.'

    items = "".join(
        f'<div class="task-question"><span>{i}</span><i>{q}</i></div>'
        for i, q in enumerate(questions or [""] * 4, 1))
    return f"""
        <div class="task-deadline">Срок представления работы к защите    {deadline}</div>
        <div class="task-entry"><span>Исходные данные для проектирования (исследования)</span> <i>{d["initial_data"]}</i></div>
        <div class="prompt">Перечень подлежащих разработке вопросов:</div>
        {items}
        <div class="signatures">
        {signature("Руководитель работы", d["supervisor"])}
        {signature("Задание принял к исполнению", d["author"])}
        </div>"""


def form(d, questions, *, assignment, compact=False):
    work = WORKS[d["kind"]]
    noun = "проекта" if work.project else "работы"
    agreed = ""
    if d["agreed_by"] and (assignment or not work.project):
        agreed = approval("СОГЛАСОВАНО", "Главный специалист предприятия", d["agreed_by"])
    approved = approval("УТВЕРЖДАЮ", "Заведующий кафедрой", d["head"])
    if assignment:
        kind, suffix, title = "assignment", "ЗД", "ЗАДАНИЕ<br>НА " + work.assignment.upper()
        author = ""
        if not work.project:
            kind += " course-task compact" if compact else " course-task"
            end = course_task(d, questions)
        else:
            items = "".join(line("", f"{n}  {q}") for n, q in enumerate(questions, 1))
            graphics = ('<div class="assignment-back">Перечень графического материала для разработки</div>'
                        + line("", d["graphics"]) + line("") * 3)
            end = f"""
                {line(f"Срок представления {noun} к защите", d["deadline"], "deadline")}
                {line("Исходные данные для проектирования (исследования)", d["initial_data"])}
                <div class="prompt">Перечень подлежащих разработке вопросов:</div>
                {items or line("") * 4}
                {graphics}
                <div class="signatures">
                {signature(f"Руководитель {noun}", d["supervisor"])}
                {signature("Задание принял к исполнению", d["author"])}
                </div>"""
    else:
        kind, suffix, title = "title", "ТЛ", work.label.upper()
        committee = ""
        if work.project:
            committee = '<div class="prompt">Члены комиссии</div>' + "".join(
                signature("", d[key]) for key in COMMISSION)
        author = f"""<div class="author">{signature(f"Автор {noun}", d["author"])}
            {line("Группа", d["group"])}</div>"""
        end = f"""<div class="signatures">
            {signature("Руководитель курсового проекта" if work.project else "Руководитель курсовой работы", d["supervisor"])}
            {signature("Нормоконтролёр", d["controller"])}
            {line("Проект защищён с оценкой" if work.project else "Работа защищена с оценкой", "", "grade")}
            {committee}
            </div><div class="city">Тамбов {d["year"]}</div>"""

    return f"""<section class="{kind}{" course-project" if work.project else ""}">
        <header>Министерство науки и высшего образования Российской Федерации<br>
        Федеральное государственное бюджетное образовательное учреждение высшего образования<br>
        «ТАМБОВСКИЙ ГОСУДАРСТВЕННЫЙ ТЕХНИЧЕСКИЙ УНИВЕРСИТЕТ»</header>
        {line("Кафедра", d["department"], "department")}
        <div class="approvals">{agreed}{approved}</div>
        <h1>{title}</h1>
        {line("по дисциплине", d["discipline"], "discipline")}
        <div class="topic">на тему:</div>
        {line("", d["topic"], "subject")}
        {line("Направление подготовки (специальность)", d["program"], "program")}
        <div class="hint">код, наименование направления подготовки (специальности)</div>
        {author}
        {line(f"Обозначение {noun}", d["work"], "designation")}
        {line("Обозначение документа", d["code"] + "-" + suffix, "designation")}
        {end}
        </section>"""


def note_cells(d, first):
    """Формы 2 и 2а для PDF и Word. Координаты и размеры в миллиметрах."""
    for y in (0, 5, 10):
        for x, w, label in [(0, 9, "Изм."), (9, 11, "Лист"), (20, 25, "№ докум."),
                            (45, 15, "Подп."), (60, 10, "Дата")]:
            yield x, y, w, 5, label if y == 10 else "", ""
    if not first:
        yield 70, 0, 105, 15, d["pz"], "code"
        yield 175, 0, 10, 5, "Лист", ""
        yield 175, 5, 10, 10, "", "sheet"
        return
    for i, (role, key) in enumerate([("Разраб.", "author"), ("Пров.", "supervisor"),
                                     ("", ""), ("Н. контр.", "controller"), ("Утв.", "head")]):
        y = 15 + i * 5
        surname = re.sub(r"\b[А-ЯЁA-Z]\.\s*", "", d.get(key, "")).strip().split(" ")[0]
        yield 0, y, 20, 5, role, ""
        yield 20, y, 25, 5, surname, ""
        yield 45, y, 15, 5, "", ""
        yield 60, y, 10, 5, "", ""
    topic = d["short_topic"] or d["topic"]
    yield 70, 0, 115, 15, d["pz"], "code"
    yield 70, 15, 61, 25, (topic + "<br>" if topic else "") + d["doc_title"], "caption"
    yield 131, 15, 15, 5, "Лит.", ""
    yield 146, 15, 15, 5, "Лист", ""
    yield 161, 15, 24, 5, "Листов", ""
    for x in (131, 136, 141):
        yield x, 20, 5, 5, "", ""
    yield 146, 20, 15, 5, "1", ""
    yield 161, 20, 24, 5, "", "total"
    yield 131, 25, 54, 15, stamp_group(d), "group"


def stamp_group(d):
    return ", ".join(filter(None, [d["department_short"] or d["department"],
                                   "гр. " + d["group"] if d["group"] else ""]))


def stamps(d, *, drawing=False):
    """Формы 2 и 2а. Размеры ячеек в миллиметрах, отсчёт от левого верхнего угла."""
    def cell(x, y, w, h, content="", cls=""):
        return (f'<div class="cell {cls}" style="left:{x}mm;top:{y}mm;width:{w}mm;'
                f'height:{h}mm"><span>{content}</span></div>')

    if not drawing:
        return "".join(f'<div class="stamp {name}">'
                       + "".join(cell(*spec) for spec in note_cells(d, first)) + "</div>"
                       for first, name in [(True, "first"), (False, "next")])

    group = stamp_group(d)
    topic = d["short_topic"] or d["topic"]
    # Основная надпись графического листа, 185 × 55 мм.
    roles = [("Разраб.", "author"), ("Пров.", "supervisor"), ("Т. контр.", ""),
             ("", ""), ("Н. контр.", "controller"), ("Утв.", "head")]
    sign = ""
    for i, (role, key) in enumerate(roles):
        y = 25 + i * 5
        name = re.sub(r"\b[А-ЯЁA-Z]\.\s*", "", d.get(key, "")).strip().split(" ")[0]
        sign += cell(0, y, 17, 5, role) + cell(17, y, 23, 5, name)
        sign += cell(40, y, 15, 5) + cell(55, y, 10, 5)
    grid = "".join(cell(x, y, w, 5, title if y == 20 else "")
                   for y in range(0, 25, 5)
                   for x, w, title in [(0, 7, "Изм."), (7, 10, "Лист"), (17, 23, "№ докум."),
                                       (40, 15, "Подп."), (55, 10, "Дата")])
    return f"""<div class="stamp first">{grid}{sign}
      {cell(65,0,120,15,d["pz"],"code")}{cell(65,15,70,25,topic,"caption")}
      {cell(65,40,70,15)}{cell(135,15,15,5,"Лит.")}{cell(150,15,17,5,"Масса")}
      {cell(167,15,18,5,"Масштаб")}{cell(135,20,5,10)}{cell(140,20,5,10)}
      {cell(145,20,5,10)}{cell(150,20,17,10)}{cell(167,20,18,10)}
      {cell(135,30,20,5,"Лист 1")}{cell(155,30,30,5,"Листов 1")}
      {cell(135,35,50,20,group,"group")}</div>"""


def diploma_form(d, questions, *, assignment):
    """СТО 07–2017, приложения В1–В3, Г1–Г3."""
    work = WORKS[d["kind"]]
    bachelor = d["kind"] == "bachelor"
    noun = "проекта" if work.project else "работы"
    program = "по направлению подготовки" if bachelor else "по специальности"
    profile = "Профиль" if bachelor else "Специализация"
    agreed = approval("СОГЛАСОВАНО", "Главный специалист предприятия", d["agreed_by"]) if d["agreed_by"] else ""
    header = f"""<header>Министерство науки и высшего образования Российской Федерации<br>
        Федеральное государственное бюджетное образовательное учреждение высшего образования<br>
        «ТАМБОВСКИЙ ГОСУДАРСТВЕННЫЙ ТЕХНИЧЕСКИЙ УНИВЕРСИТЕТ»</header>
        {line("Кафедра", d["department"], "department")}
        <div class="approvals">{agreed}{approval("УТВЕРЖДАЮ", "Заведующий кафедрой", d["head"])}</div>"""
    education = line(program, d["program"], "degree") + line(profile, d["specialization"], "degree")
    suffix = "ЗД" if assignment else "ТЛ"
    author = f"""<div class="author">{signature(f"Автор {noun}", d["author"])}
        {line("Группа", d["group"])}</div>
        {line(f"Обозначение {noun}", d["work"], "designation")}
        {line("Обозначение документа", d["code"] + "-" + suffix, "designation")}"""
    if not assignment:
        name = work.label.upper()
        supervisor = "Руководитель дипломной работы" if d["kind"] == "diploma" else f"Руководитель {noun}"
        consultants = "".join(
            signature(f"{i}. " + (d[f"section_{i}"] or "______________________"), d[f"consultant_{i}"])
            for i in range(1, 4))
        return f"""<section class="degree-title">{header}<h1>{name}</h1>
            <div class="topic">на тему</div>{line("", d["topic"], "subject")}
            {education}{author}<div class="signatures">{signature(supervisor, d["supervisor"])}
            <div class="prompt">Консультанты по разделам</div>{consultants}
            {signature("Нормоконтролёр", d["controller"])}</div>
            <div class="city">Тамбов {d["year"]}</div></section>"""

    name = work.assignment.upper()
    items = "".join(line("", f"{i}.  {q}") for i, q in enumerate(questions, 1))
    order = f'№ {d["order_number"] or "_____"} от {d["order_date"] or "«____» __________ 20___ г."}'
    return f"""<section class="degree-assignment">{header}
        <h1>ЗАДАНИЕ<br>НА {name}</h1>{education}
        {line("Тема", d["topic"], "subject")}{line("Утверждена приказом", order)}
        {author}{line(f"Срок представления {noun} к защите", d["deadline"])}
        {line("Исходные данные для проектирования (исследования)", d["initial_data"], "initial")}
        <div class="prompt">Перечень подлежащих разработке вопросов</div>
        {items or "".join(line("", str(i)) for i in range(1, 9))}
        <div class="assignment-back">Перечень графического материала для разработки</div>
        {line("", d["graphics"], "graphics")}
        <div class="signatures">{signature(f"Руководитель {noun}", d["supervisor"])}
        {signature("Задание принял к исполнению", d["author"])}</div></section>"""
