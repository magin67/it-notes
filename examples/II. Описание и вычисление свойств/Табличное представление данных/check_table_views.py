"""Часть XI, № 99. Одна программа вывода для ведомости, журнала и движений.

python -B "examples/II. Описание и вычисление свойств/Табличное представление данных/check_table_views.py"
"""

from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import _table_paths
from check_calculation_plan import Plan
from check_query import description
from check_total_order import OP, STEP
from projections import record
from property_calls import VIA
from self_description import require
from stock_report import BAG, PACK, SOURCE, STORE
from turnover_data import catalog
from turnover_forms import FORMS, create_formation
from turnover_model import AXES, DURING, ITEMS, MONTHS, SUM, install, variable
from turnover_query import prepare_batch
from turnover_text import axis
from warehouse import ARRIVE, DAY21, DAY22, FIX, SELL, SPLIT, connect, equal, prepare
from warehouse_store import Warehouse, create, snapshot, template


JOURNAL, LINES = "Журнал документов", "Расшифровка по движениям"
BASIC, LINKED = "Записи ведомости", "Записи по выбранному показателю"
LINK, FILTER = "Открыть по показателю", "Отбор по участию"
PERIOD, DOCS, MOVES = "Все документы периода", "По документам", "По движениям"
RECEIPT, EXPENSE = variable("Приход"), variable("Расход")
DOC, LINE, DATE, KIND, QTY, VALUE = (
    "Вк.Документ", "Вк.Номер", "Вк.Дата", "Вк.Операция", "Вк.Количество", "Вк.Вклад")


def layout(m, report, fields):
    """Один уровень с несколькими разворотами. Горизонтальная ось без разворотов."""
    for axis_name in AXES:
        root = f"{report}.{axis_name}"
        m.register(root, "Группировки")
        m.put(report, "Корень группировок", root, axis_name)
        m.put(root, "Расположение итога", "Нет")
        if axis_name == "Строки":
            group = root + ".1"
            m.register(group, "Группировки")
            m.put(group, "Родитель группировки", root)
            m.put(group, "Расположение итога", "Нет")
            m.put(group, "Свёрнута", 0)
            for n, field in enumerate(fields, 1):
                m.put(group, "Номер разворота", n, field)


def describe_views(m, items):
    spec = description()
    spec["Строки"] = {"Общий итог": False, "Группировки": [{"Развороты": ["Товар"]}]}
    spec["Колонки"] = {"Общий итог": False, "Группировки": [{"Развороты": ["Месяц"]}]}
    report = install(m, spec, items)
    with m.change():
        m.prop(STEP, STEP, "Целые")
        m.assign("Атрибуты", STEP, "Атрибуты")
        for name in spec["Вывод"]:
            for i, key in enumerate(("Месяц", "Товар"), 1):
                m.put(variable(name), STEP, i, variable(key))
        relation = "Вклады движений"
        record(m, relation, "Вк.",
               {"Документ": "Документы", "Номер": "Целые", "Дата": "Даты",
                "Операция": "Строки", "Количество": "Целые", "Вклад": "Целые"},
               ("Документ", "Номер"))
        describe_selections(m)
        for prop, result in ((BASIC, m.read(report, "Категория расчёта")), (LINKED, relation)):
            m.prop(prop, prop, result)
            m.assign(FORMS, prop, SELECTIONS if prop == LINKED else "Пустой контекст")
        m.put(report, SOURCE, BASIC)
        for view, fields in ((JOURNAL, (DATE, DOC, KIND, QTY)), (LINES, (DOC, LINE))):
            m.register(view, "Отчёты")
            m.put(view, "Категория расчёта", relation)
            m.put(view, SOURCE, LINKED)
            m.put(VALUE, "Порядок вывода", 1, view)
            layout(m, view, fields)
        m.put(VALUE, "Подпись ресурса", "Вклад")
        for i, dim in enumerate((LINE, DOC), 1):
            m.put(VALUE, STEP, i, dim)
            m.put(VALUE, OP, SUM, dim)

        routes = "Варианты перехода"
        m.category(routes)
        m.prop(LINK, LINK, "Отчёты")
        m.assign("Атрибуты", LINK, routes)
        m.prop(FILTER, FILTER, "Целые")
        m.assign(routes, FILTER)
        for route, target, restrict in ((PERIOD, JOURNAL, 0), (DOCS, JOURNAL, 1), (MOVES, LINES, 1)):
            m.register(route, routes)
            m.put(route, FILTER, restrict)
            for field in (RECEIPT, EXPENSE):
                m.put(field, LINK, target, route)
        m.put(VALUE, LINK, LINES, MOVES)
    return report


SELECTIONS, MEMBERS = "Выборы показателей", "Элементы выбора"
ATTR, PARENT, FORM, SEQ, AMOUNT = ("Переменная выбора", "Предыдущий выбор", "Формирование выбора",
                                  "Граница регистрации", "Выбранное число")
INCLUDED = "Ключ включён в выбор"
FIRST_KEY = ("Предмет выбора", "Месяц выбора")
NEXT_KEY = ("Документ выбора", "Номер движения в выборе")


def describe_selections(m):
    m.category(SELECTIONS)
    m.category(MEMBERS)
    for prop, category in ((FORM, FORMS), (SEQ, "Целые"), (ATTR, "Атрибуты"),
                           (AMOUNT, "Целые"), (PARENT, SELECTIONS)):
        m.prop(prop, prop, category)
        m.assign(SELECTIONS, prop)
    m.prop(INCLUDED, INCLUDED, "Целые")
    m.assign(SELECTIONS, INCLUDED, MEMBERS)
    for prop, category in zip(FIRST_KEY + NEXT_KEY, (ITEMS, MONTHS, "Документы", "Целые")):
        m.prop(prop, prop, category)
        m.assign(MEMBERS, prop)


@dataclass(frozen=True)
class Cell:
    formation: str
    registration: int
    field: str
    keys: tuple
    value: int
    parent: str | None


def select(m, ref, cell):
    """До закрытия таблицы запишем выбор. Для перехода останется только ссылка."""
    with m.change():
        m.register(ref, SELECTIONS)
        for prop, value in ((FORM, cell.formation), (SEQ, cell.registration),
                            (ATTR, cell.field), (AMOUNT, cell.value)):
            m.put(ref, prop, value)
        if cell.parent:
            m.put(ref, PARENT, cell.parent)
        for i, pair in enumerate(cell.keys, 1):
            key = f"{ref}.{i}"
            m.register(key, MEMBERS)
            m.put(ref, INCLUDED, 1, key)
            if cell.parent and not m.fits(pair[0], "Документы"):
                # Копируем в базу описаний только ссылку из прочитанного среза.
                m.register(pair[0], "Документы")
            for prop, value in zip(NEXT_KEY if cell.parent else FIRST_KEY, pair):
                m.put(key, prop, value)
    return ref


def selected_keys(m, ref, fields):
    return {tuple(m.read(key, p) for p in fields)
            for key, in m.rows("SELECT ctx FROM fact WHERE x=? AND p=? AND v=1", ref, INCLUDED)}


def linked_rows(m, db, ref, restrict):
    """Сначала восстановим исходные обращения. Заголовки и движения читаем на их срезе."""
    base, seen = ref, set()
    while parent := m.read(base, PARENT):
        require(parent not in seen, "Цикл переходов")
        seen.add(parent)
        base = parent
    require(db.sequence() == m.read(base, SEQ), "Границы регистрации различаются")
    field = m.read(base, ATTR)
    require(m.read(m.read(field, VIA), SOURCE) == DURING, "Нужны движения за период")
    batch = prepare_batch(m, m.read(base, FORM), fields=(field,))
    require(all(m.read(field, OP, d) == SUM for d in (batch.item, batch.month)),
            "Для расшифровки вкладами нужна сумма")
    keys = selected_keys(m, base, FIRST_KEY)
    indexes = {j for i, _, j in batch.uses
               if (batch.rows[i][batch.item], batch.rows[i][batch.month]) in keys}
    require(indexes and len(indexes) == len(keys), "Изменился состав ключей")
    movements = selected_keys(m, ref, NEXT_KEY) if ref != base else None
    _, lines, _ = batch.read(db, explain=indexes)
    amounts = {(doc, line): amount for _, _, doc, line, _, amount in lines}
    require(len(amounts) == len(lines), "Одно движение попало в несколько обращений")
    intervals = {batch.requests[i][2:4] for i in indexes}
    start, end = min(a for a, _ in intervals), max(b for _, b in intervals)
    headers = db.rows("""
        SELECT д.Ссылка, ж.Строка, д.Дата, д.Операция, д.Количество
        FROM Документы д JOIN Движения ж USING (Регистрация)
        WHERE д.Дата > ? AND д.Дата <= ? ORDER BY д.Дата, д.Регистрация, ж.Строка
    """, start, end)
    rows, inputs = [], {}
    for doc, line, day, kind, quantity in headers:
        if not any(a < day <= b for a, b in intervals):
            continue
        key = doc, line
        if movements is not None and key not in movements:
            continue
        if restrict and key not in amounts:
            continue
        inputs[len(rows)] = amounts.get(key, 0)
        rows.append({DOC: doc, LINE: line, DATE: day, KIND: kind, QTY: quantity})
    require(sum(inputs.values()) == m.read(ref, AMOUNT), "Расшифровка не объясняет выбранное число")
    uses = [(i, VALUE, i) for i in inputs]
    return Plan(rows, (DOC, LINE), uses, len(inputs)), inputs


def present(m, path, ref, route=None):
    """Для всех трёх представлений выбираем источник, строим группы и исполняем план."""
    if m.fits(ref, FORMS):
        report, formation, seq = m.read(ref, "Отчёт"), ref, None
    else:
        report = m.read(m.read(ref, ATTR), LINK, route)
        require(report, "Для переменной не задан такой переход")
        formation, seq = m.read(ref, FORM), m.read(ref, SEQ)
    source = m.read(report, SOURCE)
    require(m.attr(source, "С.Тип") == m.read(report, "Категория расчёта"),
            "Источник не соответствует категории расчёта")
    with snapshot(path, seq) as db:
        if source == BASIC:
            batch = prepare_batch(m, formation)
            plan = Plan.from_batch(batch)
            inputs, _, _ = batch.read(db)
        else:
            require(source == LINKED and route, "Нужен выбор показателя")
            plan, inputs = linked_rows(m, db, ref, m.read(route, FILTER))
        registration = db.sequence()

    fields = [a for a, in m.rows("SELECT x FROM fact WHERE p='Порядок вывода' AND ctx=? ORDER BY v",
                                 report)]
    print(f"\n{report} · по № {registration}" + (f" · {route}" if route else ""))
    if not plan.rows:
        print("Нет записей.")
        return []
    (vertical, names), (horizontal, columns) = [axis(m, report, a, plan.rows) for a in AXES]
    titles = [" · ".join(group) for group in (names, columns) if group]
    print(*titles, *(m.read(f, "Подпись ресурса") for f in fields), sep=" | ")
    cells = []
    for row in vertical:
        for col in horizontal:
            indexes = sorted(row.indexes & col.indexes)
            if indexes:
                roots = {f: plan.total(m, f, indexes) for f in fields}
                cells.append((row, col, indexes, roots))
    state = plan.run(inputs)
    result = []
    for row, col, indexes, roots in cells:
        values = {f: state[root][0] for f, root in roots.items()}
        labels = [band.title for band, group in ((row, names), (col, columns)) if group]
        print(*labels, *values.values(), sep=" | ")
        keys = tuple(tuple(plan.rows[i][d] for d in plan.dimensions) for i in indexes)
        for f, v in values.items():
            result.append(Cell(formation, registration, f, keys, v, ref if route else None))
    return result


def check_sale(corrected_quantity):
    with template() as m, TemporaryDirectory() as folder:
        path = prepare(m, Path(folder) / "склад.sqlite", ARRIVE, SPLIT, SELL)
        with snapshot(path) as db:
            items, _, _ = catalog(db)
        report = describe_views(m, items)
        f = create_formation(m, "Ф1", report, STORE, [PACK], DAY21, DAY22)

        def open_view(ref, route=None):
            return present(m, path, ref, route)

        def choice(table, field):
            cell, = [c for c in table if c.field == field]
            return cell

        def documents(table):
            result = []
            for cell in table:
                doc, = {doc for doc, _ in cell.keys}
                result.append((doc, cell.value))
            return result

        def movements(table):
            return [(key, c.value) for c in table for key in c.keys]

        initial = open_view(f)
        income = select(m, "В1", choice(initial, RECEIPT))
        expense = select(m, "В2", choice(initial, EXPENSE))
        equal((m.read(income, AMOUNT), m.read(expense, AMOUNT)), (25, 25))
        del initial
        equal(documents(open_view(income, DOCS)), [("Д2", 25)])
        equal(documents(open_view(expense, DOCS)), [("Д3", 25)])
        with connect(path) as db:
            change = FIX._replace(quantity=corrected_quantity)
            equal(db.post(change), "Д4")
            equal(db.post(change), "Д4")

        # Исходной таблицы уже нет, исправление проведено. Объясняем прежнее число.
        equal(movements(open_view(expense, MOVES)), [(("Д3", 1), 25)])
        updated = open_view(f)
        current = select(m, "В3", choice(updated, EXPENSE))
        equal((m.read(expense, SEQ), m.read(current, SEQ)), (3, 4))
        equal([c.value for c in updated], [0, 25, corrected_quantity, 25 - corrected_quantity])
        delta = corrected_quantity - 25
        whole = open_view(current, PERIOD)
        journal = open_view(current, DOCS)
        equal(documents(whole), [("Д2", 0), ("Д3", 25), ("Д4", delta)])
        equal(documents(journal), [("Д3", 25), ("Д4", delta)])
        detail = open_view(current, MOVES)
        adjustment = [(("Д4", 1), -25), (("Д4", 2), corrected_quantity)]
        equal(movements(detail), [(("Д3", 1), 25), *adjustment])
        equal(sum(c.value for c in journal), m.read(current, AMOUNT))
        equal(sum(c.value for c in detail), m.read(current, AMOUNT))
        selected, = [c for c in journal if ("Д4", 1) in c.keys]
        correction = select(m, "В4", selected)
        del journal
        equal(movements(open_view(correction, MOVES)), adjustment)
        equal(open_view(select(m, "В5", whole[0]), MOVES), [])


def check_reopen():
    """После закрытия соединения восстанавливаем две расшифровки одной переменной."""
    with TemporaryDirectory() as folder:
        path = Path(folder) / "склад.sqlite"
        saved = Path(folder) / "выборы.sqlite"
        with template() as m:
            prepare(m, path, ARRIVE, SPLIT, SELL)
            with snapshot(path) as db:
                items, _, _ = catalog(db)
            report = describe_views(m, items)
            f = create_formation(m, "Ф2", report, STORE, [BAG, PACK], DAY21, DAY22)
            table = present(m, path, f)
            for pack, ref in ((BAG, "С1"), (PACK, "С2")):
                cell, = [c for c in table if c.field == EXPENSE and c.keys[0][0] == pack]
                select(m, ref, cell)
            create(m, saved)
        del table, cell
        with connect(path) as db:
            db.post(FIX)
        restored = Warehouse(saved, readonly=True)
        with closing(restored.db):
            for ref, key, qty in (("С1", ("Д2", 1), 1), ("С2", ("Д3", 1), 25)):
                item, = present(restored, path, ref, MOVES)
                equal((item.registration, item.keys, item.value), (3, (key,), qty))


if __name__ == "__main__":
    check_sale(24)
    check_sale(25)
    check_reopen()
    print("Все три проверки пройдены.")
