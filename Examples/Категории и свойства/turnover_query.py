"""Свёртки по журналу склада. Все разные обращения выполняет один запрос SQLite."""

from dataclasses import dataclass
import json

from property_calls import VIA
from self_description import require
from stock_report import SOURCE, FLOUR
from turnover_data import journal_dimension
from turnover_forms import GOODS_SOURCE, MONTH_SOURCE
from turnover_model import AS_OF, CONTEXT, DURING, SUM, FIRST, LAST, STATS, prepare


# В части X исправить можно только продажу. Обе записи относятся к расходу.
CONTRIBUTIONS = {
    "Изменение количества": "ж.Штук",
    "Вклад в приход": "CASE WHEN д.Операция <> 'Исправление' AND ж.Штук > 0 THEN ж.Штук ELSE 0 END",
    "Вклад в расход": "CASE WHEN д.Операция = 'Исправление' OR ж.Штук < 0 THEN -ж.Штук ELSE 0 END",
    "Единица строки": "1",
}


@dataclass(frozen=True)
class Resource:
    field: str
    name: str
    label: str
    by_item: str
    by_month: str


def resources(m, report, folds, item, month):
    selected = []
    for a, call in folds.items():
        order = m.read(a, "Порядок вывода", report)
        if order is None:
            continue
        goods = m.read(a, "Операция получения итога", item)
        time = m.read(a, "Операция получения итога", month)
        source = m.read(call.prop, SOURCE)
        allowed = SUM
        if source == AS_OF:
            bound = call.context[CONTEXT[source][1] + "Дата"]
            allowed = {"Начальная граница": FIRST, "Конечная граница": LAST}[m.read(bound, VIA)]
        require(goods in (SUM, *STATS) and time in (allowed, *STATS),
                f"Недопустимый итог у {a} по товарам или месяцам")
        selected.append((order, Resource(a, m.attr(a, "А.Имя"), m.read(a, "Подпись ресурса"),
                                         goods, time)))
    require(selected, "Не выбраны ресурсы отчёта")
    return [res for _, res in sorted(selected)]


def statement(dimension, indicators):
    # В запрос попадают только операции исполнителя. Все пользовательские значения
    # (включая ключи, границы и счёт) передаём как параметры.
    match = {"Товар": "п.Товар = к.Предмет AND п.Фасовка IS NULL",
             "Фасовка": "п.Товар = :flour AND п.Фасовка = к.Предмет"}[dimension]
    expressions = "\n              ".join(
        f"WHEN {number} THEN {CONTRIBUTIONS[name]}" for name, number in indicators.items())
    return f"""WITH Обращения AS (
    SELECT key AS Номер, json_extract(value,'$[0]') AS Предмет,
           json_extract(value,'$[1]') AS Склад, json_extract(value,'$[2]') AS Начало,
           json_extract(value,'$[3]') AS Конец, json_extract(value,'$[4]') AS Показатель
    FROM json_each(:requests)
), Вклады AS (
    SELECT к.Номер, к.Предмет, д.Дата, д.Ссылка, ж.Строка, д.Регистрация,
           CASE к.Показатель
              {expressions}
           END AS Вклад
    FROM Обращения к
    JOIN Позиции п ON п.Счёт = :account AND п.Склад = к.Склад AND {match}
        AND п.Вид IS NULL AND п.Длина IS NULL
    JOIN Движения ж ON ж.Позиция = п.Номер
    JOIN Документы д ON д.Регистрация = ж.Регистрация
    WHERE д.Дата > к.Начало AND д.Дата <= к.Конец
)
SELECT Номер, sum(Вклад),
       json_group_array(json_array(Дата, Регистрация, Ссылка, Строка, Предмет, Вклад))
         FILTER (WHERE Вклад <> 0 AND Номер IN (SELECT value FROM json_each(:details)))
FROM Вклады GROUP BY Номер"""


@dataclass
class Result:
    rows: list
    resources: list
    item: str
    month: str
    details: list
    sql: str
    requests: int


def calculate(m, db, formation, detail=None):
    report, inputs, rows, folds = prepare(m, formation)
    item, month = inputs[GOODS_SOURCE], inputs[MONTH_SOURCE]
    output = resources(m, report, folds, item, month)
    visible = {r.field for r in output}
    explain = None
    if detail:
        explain = next((a for a in folds if m.attr(a, "А.Имя") == detail), None)
        require(explain and m.read(folds[explain].prop, SOURCE) == DURING,
                "Расшифровать можно показатель за период")
        require(all(m.read(explain, "Операция получения итога", key) == SUM for key in (item, month)),
                "Расшифровка по движениям предусмотрена для суммарных оборотов и числа движений")

    indicators, requests, uses, details = {}, {}, [], set()
    for a, call in folds.items():
        if a not in visible and a != explain:
            continue
        source = m.read(call.prop, SOURCE)
        require(m.read(call.prop, "Операция свёртки") == SUM, "Нужна свёртка сложением")
        indicator = m.read(call.prop, "Показатель строки")
        number = indicators.setdefault(indicator, len(indicators))
        prefix = CONTEXT[source][1]
        ctx = {k.removeprefix(prefix): v for k, v in call.context.items()}
        for row in rows:
            left = "" if source == AS_OF else row[ctx["Начало"]]
            right = row[ctx["Дата" if source == AS_OF else "Конец"]]
            require(left <= right, "Проверьте привязки границ периода")
            key = (row[call.owner], row[ctx["Склад"]], left, right, number)
            # Два соседних месяца запрашивают один остаток на общей границе.
            index = requests.setdefault(key, len(requests))
            uses.append((row, a, index))
            if a == explain:
                details.add(index)

    sql = statement(journal_dimension(db), indicators)
    args = dict(account=m.read(report, "Счёт ведомости"), flour=FLOUR,
                requests=json.dumps(list(requests)), details=json.dumps(sorted(details)))
    answers, lines = {}, []
    for index, quantity, trace in db.db.execute(sql, args):
        answers[index] = quantity
        lines.extend(json.loads(trace))
    # История полная, источник допустимых товаров проверен до обращения к журналу.
    for row, a, index in uses:
        row[a] = answers.get(index, 0)
    return Result(rows, output, item, month, sorted(lines), sql, len(requests))
