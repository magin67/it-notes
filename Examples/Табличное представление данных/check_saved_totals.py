"""Опыт 5. Как присоединить март к итогам за январь и февраль.

python -B "Examples/Табличное представление данных/check_saved_totals.py"
"""

import json

from check_total_order import (FIXED, FREE, STORE, aggregate, calculate, catalog,
                               check_keys, create_formation, describe, equal, fold,
                               keys, require, source, steps, template, variable)


ITEM, MONTH, STORE_KEY = map(variable, ("Товар", "Месяц", "Склад"))
BY_ITEM, ANY = map(variable, (FIXED, FREE))
JAN, FEB, MAR = "2027-01", "2027-02", "2027-03"


def read_quarter():
    with template() as model, source(model) as db:
        items, _, dates = catalog(db)
        report = describe(model, items)
        ref = create_formation(model, "Ф1", report, STORE, items, *dates)
        result = calculate(model, db, ref)
        check_keys(result.rows, keys(model, ref), (STORE_KEY, ITEM, MONTH))
        plans = {field: [list(step) for step in steps(model, field, (ITEM, MONTH))]
                 for field in (BY_ITEM, ANY)}
        scope = {"Формирование": ref, "Склад": STORE, "Товары": sorted(items),
                 "Регистрация": db.sequence(), "Шаги": plans}
        return scope, result.rows


def number(month):
    year, m = map(int, month.split("-"))
    return 12 * year + m


def save(scope, rows):
    months = sorted({r[MONTH] for r in rows})
    require(months and number(months[-1]) - number(months[0]) + 1 == len(months),
            "Нужны смежные месяцы")
    expected = [{STORE_KEY: scope["Склад"], ITEM: item, MONTH: month}
                for item in scope["Товары"] for month in months]
    check_keys(rows, expected, (STORE_KEY, ITEM, MONTH))
    values = {}
    for field, plan in scope["Шаги"].items():
        require(dict(plan)[MONTH] == "Минимум", "В опыте по месяцам берём минимум")
        partial, total = fold(rows, field, plan)
        # Сохраняем результат именно того шага, на котором объединили месяцы.
        values[field] = partial if plan[0][0] == MONTH else total
    return {"Условия": scope, "С": months[0], "По": months[-1], "Итоги": values}


def join(left, right):
    scope = left["Условия"]
    require(scope == right["Условия"], "Разные условия расчёта")
    require(number(right["С"]) == number(left["По"]) + 1, "Периоды не соседние")
    values = {}
    for field, plan in scope["Шаги"].items():
        a, b = left["Итоги"][field], right["Итоги"][field]
        if plan[0][0] == MONTH:
            require(sorted(a) == sorted(b) == scope["Товары"], "Проверьте набор товаров")
            values[field] = {item: min(a[item], b[item]) for item in a}
        else:
            values[field] = min(a, b)
    return {"Условия": scope, "С": left["С"], "По": right["По"], "Итоги": values}


def answers(saved):
    result = {}
    for field, plan in saved["Условия"]["Шаги"].items():
        value = saved["Итоги"][field]
        if plan[0][0] == MONTH:
            value = aggregate(plan[1][1], list(value.values()))
        result[field] = value
    return result[BY_ITEM], result[ANY]


def experiment():
    scope, rows = read_quarter()
    # База склада закрыта. Изображаем вторую ведомость, изменив только четыре остатка.
    prefix = [r for r in rows if r[MONTH] in (JAN, FEB)]
    march = save(scope, [r for r in rows if r[MONTH] == MAR])
    other = []
    for row in prefix:
        value = row[BY_ITEM] + (10 if row[ITEM] == "Т1" else -10)
        other.append({**row, BY_ITEM: value, ANY: value})
    for group in (prefix, other):
        equal(fold(group, ANY, scope["Шаги"][ANY])[0], {JAN: 280, FEB: 280})

    # Сверяем с прямым расчётом по всем шести записям для любого разбиения квартала.
    parts = [save(scope, [r for r in rows if r[MONTH] == m]) for m in (JAN, FEB, MAR)]
    whole = save(scope, rows)
    jan, feb, mar = parts
    equal(join(join(jan, feb), mar), whole)
    equal(join(jan, join(feb, mar)), whole)
    equal(answers(whole), tuple(fold(rows, f, scope["Шаги"][f])[1] for f in (BY_ITEM, ANY)))

    # За пределы этой функции передаём только итоги с условиями и границами.
    return json.dumps([save(scope, prefix), save(scope, other), march], ensure_ascii=False)


def check():
    first, second, march = json.loads(experiment())
    equal(answers(first), (260, 280))
    equal(answers(second), answers(first))
    equal(first["Итоги"], {BY_ITEM: {"Т1": 80, "Т2": 180}, ANY: 280})
    equal(second["Итоги"], {BY_ITEM: {"Т1": 90, "Т2": 170}, ANY: 280})
    equal(march["Итоги"], {BY_ITEM: {"Т1": 110, "Т2": 170}, ANY: 280})
    print("Период | Минимум Т1 | Минимум Т2 | Минимум суммы | Заданный состав | Свободный состав")
    for title, part in (("Март", march), ("Январь и февраль, А", first),
                        ("Январь и февраль, Б", second), ("Квартал, А", join(first, march)),
                        ("Квартал, Б", join(second, march))):
        values = part["Итоги"]
        print(title, values[BY_ITEM]["Т1"], values[BY_ITEM]["Т2"], values[ANY], *answers(part), sep=" | ")
    equal(answers(join(first, march)), (250, 280))
    equal(answers(join(second, march)), (260, 280))
    print("\nПроверки пройдены.")


if __name__ == "__main__":
    check()
