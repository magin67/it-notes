"""Часть XI, № 97. Границы поправки к сохранённому итогу.

python -B "examples/II. Описание и вычисление свойств/Табличное представление данных/check_fold_response.py"
"""

from collections import Counter
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

import _table_paths
from check_retroactive import TestWarehouse, changes, correction
from check_saved_totals import ANY, BY_ITEM, FEB, ITEM, JAN, MAR, MONTH
from check_total_order import OP, describe
from property_calls import fixed_context
from self_description import require
from stock_report import STORE
from turnover_data import catalog, kettles
from turnover_forms import create_formation
from turnover_model import SUM
from turnover_query import calculate
from turnover_text import aggregate
from warehouse import equal
from warehouse_store import CORRECTION, Command, create, snapshot, template


MIN, MAX = "Минимум", "Максимум"
FORM, PLAIN, KEYED = "Составы итогов", "Только значение", "Значение и ключ"
LOW, HIGH = "Нижняя граница поправки", "Верхняя граница поправки"
SETS, DELTA, KEY = "Наборы поправок", "Поправка аргумента", "Сохранённый ключ"
TOTAL, LEAST, MOST, AT_KEY = (
    "Сумма поправок", "Наименьшая поправка", "Наибольшая поправка", "Поправка по ключу")
MODES = ("Перенос", "Поправка", "Из месяцев")


def describe_updates(m):
    with m.change():
        m.category(FORM)
        for form in (PLAIN, KEYED):
            m.register(form, FORM)
        for prop in (LOW, HIGH):
            m.prop(prop, prop, "Свойства")
            m.assign("Операции итогов", prop, FORM)

        m.category(SETS)
        m.category("Ключи аргументов")
        for key in ("Т1", "Т2", JAN, FEB, MAR):
            m.include(key, "Ключи аргументов")
        m.prop(KEY, KEY, "Ключи аргументов")
        m.assign(SETS, KEY)
        m.prop(DELTA, DELTA, "Целые")
        m.assign(SETS, DELTA, "Ключи аргументов")
        for prop, op in ((TOTAL, SUM), (LEAST, MIN), (MOST, MAX), (AT_KEY, None)):
            m.prop(prop, prop, "Целые")
            m.assign(SETS, prop)
            if op:
                m.put(prop, "Операция свёртки", op)

        for op, form, low, high in (
            (SUM, PLAIN, TOTAL, TOTAL),
            (MIN, PLAIN, LEAST, MOST),
            (MIN, KEYED, LEAST, AT_KEY),
            (MAX, KEYED, AT_KEY, MOST),
        ):
            m.put(op, LOW, low, form)
            m.put(op, HIGH, high, form)


def bounds(m, op, ref):
    """У обеих границ один владелец — набор поправок к аргументам данной операции."""
    key = m.read(ref, KEY)
    form = PLAIN if key is None else KEYED
    props = [m.read(op, p, form) for p in (LOW, HIGH)]
    if None in props:
        return None
    results = {}
    for prop in set(props):
        require(m.attr(prop, "С.Тип") == "Целые"
                and fixed_context(m, SETS, prop) == "Пустой контекст", "Неверный тип границы")
        if prop == AT_KEY:
            require(key is not None, "Нужен ключ аргумента")
            value = m.read(ref, DELTA, key)
        else:
            operation = m.read(prop, "Операция свёртки")
            values = [v for v, in m.rows("SELECT v FROM fact WHERE x=? AND p=?", ref, DELTA)]
            value = aggregate(operation, values)
        require(type(value) is int, "Нет целочисленной границы")
        results[prop] = value
    low, high = (results[p] for p in props)
    require(low <= high, "Перепутаны границы поправки")
    return low, high


def save(op, values, keep_key):
    result = aggregate(op, list(values.values()))
    key = min(k for k, v in values.items() if v == result) if keep_key else None
    return result, key


def correction_bounds(m, ref, op, key, changes_by_key):
    """Ключи неизменны. В набор включаем и нулевые поправки."""
    require(changes_by_key and (key is None or key in changes_by_key), "Проверьте ключи поправок")
    m.register(ref, SETS)
    for k, change in changes_by_key.items():
        m.put(ref, DELTA, change, k)
    if key is not None:
        m.put(ref, KEY, key)
    return bounds(m, op, ref)


def update(m, ref, op, old, changes_by_key, reread):
    value, key = old
    limits = correction_bounds(m, ref, op, key, changes_by_key)
    if limits is None or limits[0] != limits[1]:
        return save(op, reread(), key is not None), "Из месяцев", limits
    change = limits[0]
    return (value + change, key), "Поправка" if change else "Перенос", limits


def readings(m, rows):
    """Три последовательности остатков из № 96. Операции берём у переменных ведомости."""
    result = {r[ITEM]: {} for r in rows}
    result[ANY] = {}
    for row in rows:
        result[row[ITEM]][row[MONTH]] = row[BY_ITEM]
    for month in (JAN, FEB, MAR):
        result[ANY][month] = aggregate(m.read(ANY, OP, ITEM),
                                       [r[ANY] for r in rows if r[MONTH] == month])
    return result


def save_periods(m, data, keep_key):
    saved = {}
    for label, values in data.items():
        op = m.read(ANY if label == ANY else BY_ITEM, OP, MONTH)
        for a in values:
            for b in values:
                if a <= b:
                    saved[label, a, b] = save(op, {k: v for k, v in values.items() if a <= k <= b},
                                              keep_key)
    return saved


def refresh(m, form, saved, impact):
    months = (JAN, FEB, MAR)
    items = ("Т1", "Т2")
    changes_by_month = {item: {k: impact.get((item, k, BY_ITEM), 0) for k in months}
                        for item in items}
    counts = Counter()
    new = {}
    with m.change():
        # Для общего остатка нужна поправка к сумме по товарам за каждый месяц.
        changes_by_month[ANY] = {}
        for month in months:
            changes_by_item = {t: impact.get((t, month, ANY), 0) for t in items}
            limits = correction_bounds(m, f"{form} по товарам {month}", m.read(ANY, OP, ITEM),
                                       None, changes_by_item)
            require(limits and limits[0] == limits[1], "Нужны исходные остатки товаров")
            changes_by_month[ANY][month] = limits[0]

        # Сначала обновим каждый месяц, чтобы при необходимости собрать крупный период.
        for label, a, b in sorted(saved, key=lambda k: k[1] != k[2]):
            op = m.read(ANY if label == ANY else BY_ITEM, OP, MONTH)
            corrections = {k: d for k, d in changes_by_month[label].items() if a <= k <= b}

            def reread():
                return {k: new[label, k, k][0] for k in corrections}

            ref = f"{form} {label} {a} {b}"
            total, mode, limits = update(m, ref, op, saved[label, a, b], corrections, reread)
            new[label, a, b] = total
            counts[mode] += 1
            if (a, b) == (JAN, MAR) and label != "Т1":
                print(form, label, saved[label, a, b], limits, mode, total, sep=" | ")

        # По товарам суммируем их минимумы. Повторяющиеся поправки учитываем по каждому ключу.
        op = m.read(BY_ITEM, OP, ITEM)
        initial = {t: saved[t, JAN, MAR][0] for t in items}
        actual = {t: new[t, JAN, MAR][0] for t in items}
        delta = {t: actual[t] - initial[t] for t in items}
        total, mode, limits = update(m, form + " заявка", op, save(op, initial, False),
                                     delta, lambda: actual)
        equal(total, save(op, actual, False))
        equal(limits, (sum(delta.values()),) * 2)
        print(form, op, sum(initial.values()), limits, mode, total[0], sep=" | ")
    return new, tuple(counts[mode] for mode in MODES)


def experiment(m, path, document, quantity, expected):
    commands = kettles(m)
    create(m, path)
    writer = TestWarehouse(path)
    with closing(writer.db):
        for command in commands:
            writer.post(command)
        with snapshot(path) as db:
            known = db.sequence()
            items, _, dates = catalog(db)
            report = describe(m, items)
            f = create_formation(m, "Ф1", report, STORE, items, *dates)
            before = readings(m, calculate(m, db, f).rows)
        describe_updates(m)
        if document == "Д3":
            print("Операция | Состав итога | Нижняя граница | Верхняя граница")
            for op, form in ((SUM, PLAIN), (MIN, PLAIN), (MIN, KEYED), (MAX, KEYED)):
                print(op, form, m.read(op, LOW, form), m.read(op, HIGH, form), sep=" | ")
        saved = {form: save_periods(m, before, form == KEYED) for form in (PLAIN, KEYED)}
        sale = writer.document(document).command
        writer.post(Command("К10", CORRECTION, sale.day, sale.pack, quantity,
                            "Кладовщик", "Акт от 02.04.2027", document))
    with snapshot(path) as db:
        impact = changes(m, f, correction(db, known))

    print(f"\n{document}. Продажа {sale.quantity} → {quantity}")
    print("Состав итога | Показатель | Было | Границы | Способ | Стало")
    # Склад закрыт. После обновления сверяем и числа, и ключи с полным расчётом.
    for form, counts in zip((PLAIN, KEYED), expected):
        new, actual = refresh(m, form, saved[form], impact)
        print(form, dict(zip(MODES, actual)))
        equal(actual, counts)
        with snapshot(path) as db:
            after = readings(m, calculate(m, db, f).rows)
        equal(new, save_periods(m, after, form == KEYED))


def examples(m):
    months = (JAN, FEB, MAR)
    delta = dict(zip(months, (0, 5, 5)))
    with m.change():
        for jan, answer, key in ((200, 175, MAR), (172, 172, JAN)):
            values = dict(zip(months, (jan, 180, 170)))
            old = save(MIN, values, True)
            equal(old, (170, MAR))
            result = update(m, f"Проба {jan}", MIN, old, delta,
                            lambda: {k: values[k] + delta[k] for k in months})
            equal(result, ((answer, key), "Из месяцев", (0, 5)))
            print("Остатки", list(values.values()), "→", result[0])

        def unexpected():
            raise AssertionError("Повторное чтение не требуется")

        equal(update(m, "Проба максимума", MAX, (200, FEB), delta, unexpected),
              ((205, FEB), "Поправка", (5, 5)))
        equal(update(m, "Две пятёрки", SUM, (20, None), delta, unexpected),
              ((30, None), "Поправка", (10, 10)))
        # Повторим один расчёт до и после добавления двух значений свойств операции.
        uniform = dict.fromkeys(months, 5)
        old = (200, None)
        before = update(m, "Без правила", MAX, old, uniform,
                        lambda: dict(zip(months, (205, 185, 175))))
        equal(before, ((205, None), "Из месяцев", None))
        m.put(MAX, LOW, LEAST, PLAIN)
        m.put(MAX, HIGH, MOST, PLAIN)
        after = update(m, "С правилом", MAX, old, uniform, unexpected)
        equal(after, ((205, None), "Поправка", (5, 5)))
        print("Максимум без ключа | До добавления правила", before, "| После", after)


def check():
    for ref, qty, counts in (
        ("Д3", 15, ((6, 12, 0), (6, 12, 0))),
        ("Д7", 15, ((8, 6, 4), (10, 6, 2))),
        ("Д7", 25, ((8, 6, 4), (8, 8, 2))),
    ):
        with template() as m, TemporaryDirectory() as folder:
            experiment(m, Path(folder) / "склад.sqlite", ref, qty, counts)
            if qty == 25:
                examples(m)
    print("\nПроверки пройдены.")


if __name__ == "__main__":
    check()
