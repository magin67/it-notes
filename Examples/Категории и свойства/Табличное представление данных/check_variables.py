"""Часть XI, № 93. Три переменные ведомости и одно свойство «Остаток товара».

python -B "Examples/Категории и свойства/Табличное представление данных/check_variables.py"
"""

import json
from pathlib import Path
import sys

MKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MKS))

from property_calls import plan
from stock_report import STORE
from turnover_data import catalog, source
from turnover_forms import create_formation
from turnover_model import install, variable
from turnover_query import calculate
from turnover_text import table, totals
from warehouse import equal
from warehouse_store import template


OPENING, CLOSING, MINIMUM = "Начальный остаток", "Конечный остаток", "Минимум"


def description():
    spec = json.loads((MKS / "turnover.json").read_text(encoding="utf-8"))
    spec["Строки"]["Группировки"] = [{"Развороты": ["Товар"]}]
    spec["Вывод"] = [OPENING, CLOSING]
    # То же обращение, что у конечного остатка. Меняем способ получения итога за период.
    spec["Обращения"][MINIMUM] = spec["Обращения"][CLOSING]
    spec["Ресурсы"][MINIMUM] = {"Подпись": "Мин", "Товар": "Сумма", "Месяц": "Минимум"}
    return spec


def bindings(model, report):
    calc = plan(model, model.read(report, "Категория расчёта"))
    opening, closing, minimum = map(variable, (OPENING, CLOSING, MINIMUM))
    equal(set(calc.inputs), set(map(variable, ("Склад", "Товар", "Месяц"))))
    equal(calc.calls[closing], calc.calls[minimum])
    print("Переменная | Свойство | Источник даты | Итог по месяцам | Подпись")
    for field, bound, operation in (
        (opening, "Начало", "На начало периода"),
        (closing, "Конец", "На конец периода"),
        (minimum, "Конец", "Минимум"),
    ):
        call = calc.calls[field]
        equal(calc.types[field], "Целые")
        equal((call.prop, call.owner), ("Остаток товара", variable("Товар")))
        equal(call.context, {"СТ.Склад": variable("Склад"), "СТ.Дата": variable(bound)})
        by_month = model.read(field, "Операция получения итога", variable("Месяц"))
        equal(by_month, operation)
        equal(model.read(field, "Операция получения итога", variable("Товар")), "Сумма")
        print(field, call.prop, call.context["СТ.Дата"], by_month,
              model.read(field, "Подпись ресурса"), sep=" | ")


def check():
    with template() as model, source(model) as db:
        items, _, dates = catalog(db)
        report = install(model, description(), items)
        bindings(model, report)
        formation = create_formation(model, "Ф1", report, STORE, items, *dates)
        before = calculate(model, db, formation)
        with model.change():
            model.put(variable(MINIMUM), "Порядок вывода", 3, report)
        after = calculate(model, db, formation)
        print("\n" + table(model, report, after))

    equal((len(before.resources), len(after.resources)), (2, 3))
    equal((before.requests, after.requests), (8, 8))
    print("\nРазных обращений за остатком при двух и трёх переменных", before.requests, after.requests)
    equal(len(after.rows), 6)
    for old, new in zip(before.rows, after.rows, strict=True):
        equal(new, {**old, variable(MINIMUM): old[variable(CLOSING)]})

    def select(field, value):
        return [i for i, row in enumerate(after.rows) if row[field] == value]

    # Две переменные соседних месяцев используют один и тот же остаток на общей границе.
    for item, quarter in (("Т1", (100, 110, 80)), ("Т2", (200, 170, 170))):
        indexes = select(after.item, item)
        equal(totals(after, indexes), quarter)
        rows = sorted((after.rows[i] for i in indexes), key=lambda row: row[after.month])
        for left, right in zip(rows, rows[1:]):
            equal(left[variable("Конец")], right[variable("Начало")])
            equal(left[variable(CLOSING)], right[variable(OPENING)])

    # Исполнитель сначала получает итог по месяцам каждого товара, затем по товарам.
    overall = totals(after, range(len(after.rows)))
    equal(overall, (300, 280, 250))
    by_month = [totals(after, select(after.month, month))[1]
                for month in ("2027-01", "2027-02", "2027-03")]
    equal(by_month, [280, 280, 280])
    print("Сумма минимумов по двум товарам", overall[2])
    print("Минимум из трёх суммарных остатков", min(by_month))
    print("\nПроверки пройдены.")


if __name__ == "__main__":
    check()
