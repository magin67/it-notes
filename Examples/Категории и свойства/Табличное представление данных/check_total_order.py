"""Часть XI, № 94. Порядок получения итогов задан у каждого ресурса ведомости.

python -B "Examples/Категории и свойства/Табличное представление данных/check_total_order.py"
"""

from collections import defaultdict
import json
from pathlib import Path
import sys

MKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MKS))

from self_description import require
from stock_report import STORE
from turnover_data import catalog, source
from turnover_forms import create_formation
from turnover_model import install, keys, variable
from turnover_query import calculate
from turnover_text import aggregate
from warehouse import equal
from warehouse_store import template


STEP = "Номер шага свёртки"
OP = "Операция получения итога"
FIXED, FREE = "Заданный состав", "Свободный состав"
CLOSING, RECEIPTS = "Конечный остаток", "Приход"


def describe(model, items):
    spec = json.loads((MKS / "turnover.json").read_text(encoding="utf-8"))
    for name in (FIXED, FREE):
        spec["Обращения"][name] = spec["Обращения"][CLOSING]
        spec["Ресурсы"][name] = {"Подпись": name, "Товар": "Сумма", "Месяц": "Минимум"}
    order = {
        FIXED: ("Месяц", "Товар"),
        FREE: ("Товар", "Месяц"),
        RECEIPTS: ("Месяц", "Товар"),
        CLOSING: ("Месяц", "Товар"),
    }
    spec["Вывод"] = list(order)
    report = install(model, spec, items)
    with model.change():
        model.prop(STEP, STEP, "Целые")
        model.assign("Атрибуты", STEP, "Атрибуты")
        for name, dimensions in order.items():
            for number, dimension in enumerate(dimensions, 1):
                model.put(variable(name), STEP, number, variable(dimension))
    return report


def steps(model, field, dimensions):
    numbers = {d: model.read(field, STEP, d) for d in dimensions}
    require(set(numbers.values()) == {1, 2}, f"Нужны шаги 1 и 2 для {field}")
    return tuple((d, model.read(field, OP, d)) for d in sorted(dimensions, key=numbers.get))


def fold(rows, field, plan):
    # Склад один. На первом шаге у каждого значения второй переменной свой итог.
    (first, op), (second, final_op) = plan
    groups = defaultdict(list)
    for row in rows:
        groups[row[second]].append((row[first], row[field]))
    # Месяц записан в виде ГГГГ-ММ. Для остатков нужен календарный порядок.
    partial = {key: aggregate(op, [v for _, v in sorted(groups[key])]) for key in sorted(groups)}
    return partial, aggregate(final_op, list(partial.values()))


def check_keys(rows, expected, dimensions):
    def key(row):
        return tuple(row[d] for d in dimensions)
    require(sorted(map(key, rows)) == sorted(map(key, expected)), "Проверьте состав ключей")


def check():
    with template() as model:
        with source(model) as db:
            items, _, dates = catalog(db)
            report = describe(model, items)
            formation = create_formation(model, "Ф1", report, STORE, items, *dates)
            expected = keys(model, formation)
            result = calculate(model, db, formation)
        dimensions = (result.item, result.month)
        plans = {r.field: steps(model, r.field, dimensions) for r in result.resources}

    rows = result.rows
    equal((len(rows), result.requests), (6, 12))
    check_keys(rows, expected, (variable("Склад"), *dimensions))
    fixed, free, closing = map(variable, (FIXED, FREE, CLOSING))
    for row in rows:
        equal((row[fixed], row[free]), (row[closing], row[closing]))
    print("Товар | Месяц | Конечный остаток | Приход")
    for row in rows:
        print(row[result.item], row[result.month], row[closing], row[variable(RECEIPTS)], sep=" | ")

    print("\nРесурс | Сначала | Затем | Промежуточные итоги | Результат")
    for field, plan in plans.items():
        partial, value = fold(rows, field, plan)
        stages = [f"{dimension} ({op})" for dimension, op in plan]
        values = ", ".join(f"{key} — {v}" for key, v in partial.items())
        print(field, *stages, values, value, sep=" | ")
        equal(fold(rows[::-1], field, plan), (partial, value))
        if field in (closing, variable(RECEIPTS)):
            equal(fold(rows, field, plan[::-1])[1], value)
    equal(fold(rows, fixed, plans[fixed]), ({"Т1": 80, "Т2": 170}, 250))
    equal(fold(rows, free, plans[free]), ({"2027-01": 280, "2027-02": 280, "2027-03": 280}, 280))
    equal(fold(rows, closing, plans[closing])[1], 280)
    equal(fold(rows, variable(RECEIPTS), plans[variable(RECEIPTS)])[1], 70)

    # Меняем один месячный остаток в копии таблицы. У обоих товаров минимум теперь в январе.
    changed = [dict(r) for r in rows]
    for row in changed:
        if (row[result.item], row[result.month]) == ("Т2", "2027-01"):
            for field in (fixed, free, closing):
                row[field] = 170
    alternate = [fold(changed, f, plans[f])[1] for f in (fixed, free)]
    equal(alternate, [250, 250])
    print("\nПри остатке Т2 на конец января 170 получаем", *alternate)
    print("Проверки пройдены.")


if __name__ == "__main__":
    check()
