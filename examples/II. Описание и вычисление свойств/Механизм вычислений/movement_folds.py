"""Опыты 26 и 27. В одном журнале проверяем две проекции и свёртку движений.

python movement_folds.py
Начальные движения взяты из заметки 26. Четвёртая дата нужна для пустого дня.
Вариант без продажи используется в опыте с повторной командой.
"""

from contextlib import contextmanager
from operator import itemgetter

import _calculation_paths
from self_description import Model
from storage import add_storage, create_tables
from projections import add_projections, record, projection, plan, project

by_reg = "Движения регистратора"
by_pos = "Движения позиции"
key = {"Регистратор": "Регистраторы", "Номер": "Целые"}
amount = {"Дата": "Даты", "Штук": "Целые"}
line = {"Позиция": "Позиции", **amount}
days = ("2026-06-20", "2026-06-21", "2026-06-22", "2026-06-23")
lengths = {"К5": 5, "К10": 10, "К20": 20, "К25": 25}


def post(m, reg, day, *rows):
    for n, (pos, qty) in enumerate(rows, 1):
        m.db.execute("""INSERT INTO Движения
            (Регистратор, Номер, Дата, Позиция, Штук) VALUES (?,?,?,?,?)""",
            (reg, n, day, pos, qty))


def prepare(m, extra_docs, sold):
    add_storage(m)
    add_projections(m)
    def parts(prefix, fields):
        return {"Д." + a: prefix + a for a in fields}

    with m.change():
        m.register("У1", "Установки")
        for c in ("Документы", "Загрузки", "Регистраторы", "Позиции", "Даты"):
            m.category(c)
        for doc in ("Д1", "Д2", "Д3", "Д5", "Д6", *extra_docs):
            m.register(doc, "Документы")
            m.include(doc, "Регистраторы")
        m.register("З1", "Загрузки")
        m.include("З1", "Регистраторы")
        for p in ("П1", "П2", *lengths):
            m.register(p, "Позиции")
        for day in days:
            m.register(day, "Даты")
        record(m, "Движения", "Д.", {**key, **line}, keys=key)
        record(m, "Ключ движения", "К.", key)
        record(m, "Строка регистратора", "Р.", line)
        record(m, "Строка позиции", "П.", amount)
        m.put("Движения", "Таблица", "Движения", "У1")
        projection(m, by_reg, "Движения", "Д.Регистратор",
                   parts("Р.", line), "Д.Номер")
        projection(m, by_pos, "Движения", "Д.Позиция",
                   parts("П.", amount), parts("К.", key))
        for prop in (by_reg, by_pos):
            m.include(prop, "Однозначные проекции")
            assert plan(m, prop).single

    tables = ("Регистраторы", "Позиции", "Даты", "Движения")
    create_tables(m, {c: c for c in tables})

    with m.db:
        post(m, "Д1", days[0], ("П1", 1))
        post(m, "Д2", days[1], ("П1", -1), ("П2", 25))
        if sold:
            post(m, "Д3", days[2], ("П2", -25))
        post(m, "З1", days[0], ("К10", 3), ("К20", 1), ("К25", 2))
        post(m, "Д5", days[1], ("К10", -1), ("К5", 1), ("К5", 1))
        post(m, "Д6", days[2], ("К5", -1))


@contextmanager
def journal(*, extra_docs=(), sold=True):
    m = Model()
    try:
        prepare(m, extra_docs, sold)
        yield m
    finally:
        m.db.close()


def fold(x, source, indicator, operation):
    seen = set()
    values = []
    for key, row in source(x):
        if key in seen:
            raise ValueError(f"Повтор ключа {key} у {x}")
        seen.add(key)
        values.append(indicator(row))
    return operation(values)


def one(row):
    return 1


def check_projections(m):
    assert len(project(m, by_reg, "З1")) == 3
    print(project(m, by_reg, "Д2"))
    print(project(m, by_pos, "П2"))
    print(project(m, by_pos, "К5", {"К.Регистратор": "Д5"}))
    meters = sum(length * row["П.Штук"] for pos, length in lengths.items()
                 for _, row in project(m, by_pos, pos))
    short = m.rows("SELECT DISTINCT Дата, Позиция, Штук FROM Движения")
    after_distinct = sum(lengths[p] * qty for _, p, qty in short if p in lengths)
    print(meters, after_distinct)
    assert (meters, after_distinct) == (95, 90)


def check_totals(m):
    def movements(x):
        pos, a, b = x
        if a > b:
            raise ValueError("Начало позже конца")
        for key, row in project(m, by_pos, pos):
            if a < row["П.Дата"] <= b:
                yield (key["К.Регистратор"], key["К.Номер"]), row

    qty = itemgetter("П.Штук")
    found = []
    for a, b in ((days[0], days[2]), (days[1], days[2]), (days[2], days[3])):
        x = ("П2", a, b)
        values = fold(x, movements, qty, sum), fold(x, movements, one, sum)
        print(x[0], a, b, *values)
        found.append(values)
    assert found == [(0, 2), (-25, 1), (0, 0)]
    assert fold(("К5", days[0], days[2]), movements, qty, sum) == 1
    assert fold(("К5", days[0], days[2]), movements, one, sum) == 3


if __name__ == "__main__":
    with journal() as model:
        check_projections(model)
        check_totals(model)
