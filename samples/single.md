<!-- Демонстрационный документ. Реквизиты работы условные. -->

```sto-metadata
{
  "doc_designation": "ТГТУ.09.03.01.999 КР ТЭ",
  "department": "Системы автоматизированной поддержки принятия решений",
  "department_short": "САПР",
  "head": "А.А. Примеров",
  "program": "09.03.01 Информатика и вычислительная техника",
  "discipline": "Разработка информационного обеспечения",
  "topic": "Сравнение публикаций об электроэнцефалографии",
  "author": "Б.Б. Примеров",
  "group": "БВТ999",
  "supervisor": "В.В. Примеров",
  "controller": "В.В. Примеров",
  "year": "2026",
  "deadline": "«01» июня 2026 г.",
  "initial_data": "Две статьи из открытых публикаций",
  "questions": [
    "Сопоставить сведения о публикациях",
    "Рассчитать разность годов публикации",
    "Построить схему проверки данных"
  ]
}
```

# ВВЕДЕНИЕ

В примере разобраны две публикации об электроэнцефалографии (ЭЭГ). Первая посвящена выявлению стресса в виртуальной реальности [@kaminska], вторая рассматривает применение ЭЭГ для визуализации работы мозга [@michel, с. 371–385].

Порядок работы описан [@sec:review|в разделе], проверка печати описана в [@sec:check]. Проверка данных вынесена [@app:validation|в приложение] (см. [@fig:validation]).

# Сравнение публикаций {#sec:review}

## Исходные данные {#sec:data}

Годы публикаций приведены [@tab:years|в таблице]. Оба источника можно указать в одной ссылке [@kaminska; @michel].

Сведения о публикациях
{: #tab:years}

| Первый автор | Журнал | Год |
| --- | --- | --- |
| Kamińska D. | Electronics | 2021 |
| Michel C. M. | Neuroimage | 2012 |

Разность между годами публикации вычисляется по формуле [@eq:years].

Δt = t<sub>2</sub> − t<sub>1</sub>
{: #eq:years}

Здесь t<sub>2</sub> и t<sub>1</sub> — годы выхода более поздней и более ранней статей. По данным из [@sec:data] разность составляет девять лет.

\newpage

## Проверка отображения {#sec:check}

Проверка полей описана в приложении (см. [@fig:validation]).

```sto-flow
{
  "appendix": "validation",
  "status": "справочное",
  "id": "validation",
  "caption": "Проверка записи о публикации",
  "steps": [
    "Прочитать запись",
    {"if": "Год указан?", "yes": ["Добавить запись в таблицу"], "no": ["Запросить год публикации"]}
  ]
}
```

```sto-bibliography
{
  "michel": {
    "type": "article",
    "authors": "Michel C. M., Murray M. M.",
    "title": "Towards the utilization of EEG as a brain imaging tool",
    "journal": "Neuroimage",
    "year": 2012,
    "volume": 61,
    "issue": 2,
    "pages": "371–385",
    "url": "https://doi.org/10.1016/j.neuroimage.2011.12.039",
    "accessed": "12.10.2023"
  },
  "kaminska": {
    "type": "article",
    "authors": "Kamińska D., Smółka K., Zwoliński G.",
    "title": "Detection of Mental Stress through EEG Signal in Virtual Reality Environment",
    "journal": "Electronics",
    "year": 2021,
    "volume": 10,
    "issue": 22,
    "pages": "2840",
    "url": "https://doi.org/10.3390/electronics10222840",
    "accessed": "12.10.2023"
  }
}
```
