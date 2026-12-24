"""Опыт 22. Два способа отрезать пять метров от одного запаса.

python stock_units.py
python stock_units.py --plan
"""

import argparse
from contextlib import closing
from pathlib import Path

from projections import record
from self_description import Model, require
from storage import add_storage, attribute, describe, members


ACCOUNT = "Запасы"
CABLE = "Кабель К"
PACKED, CUT = "Заводская упаковка", "Отрезок"
LAYOUT = "Состав аналитики"
EMPTY = "Пустой контекст"


def settings(intersection=True):
    m = Model()
    add_storage(m)
    with m.change():
        for c, items in [
            ("Счета", [ACCOUNT]), ("Склады", ["Основной"]),
            ("Номенклатура", ["Чайник", "Мука", CABLE]),
            ("Виды запаса", [PACKED, CUT]),
            ("Фасовки", ["Мешок 25 кг", "Пачка 1 кг", "Бухта 100 м"]),
            ("Единицы", ["шт.", "м"]),
        ]:
            m.category(c)
            for x in items:
                m.register(x, c)

        record(m, "Складская аналитика", "СА.", {"Склад": "Склады", "Товар": "Номенклатура"})
        record(m, "По длине", "Д.", {"Длина": "Целые"})
        record(m, "По фасовке", "Ф.", {"Фасовка": "Фасовки"})
        record(m, "По виду запаса", "В.", {"Вид": "Виды запаса"})
        m.prop(LAYOUT, LAYOUT, "Категории")
        m.assign("Счета", LAYOUT)
        m.put(ACCOUNT, LAYOUT, "Складская аналитика")
        for a, c in [("СА.Товар", "Измерения по товару"), ("В.Вид", "Измерения по виду запаса")]:
            m.category(c)
            m.include(a, c)
            m.assign(c, LAYOUT, m.attr(a, "А.Тип"))
        m.put("СА.Товар", LAYOUT, EMPTY, "Чайник")
        m.put("В.Вид", LAYOUT, "По фасовке", PACKED)
        m.put("В.Вид", LAYOUT, "По длине", CUT)

        m.category("Мерные")
        m.category("Фасованные")
        m.include(CABLE, "Мерные")
        m.include(CABLE, "Фасованные")
        m.include("Мука", "Фасованные")
        # Значения категории Р1, Р2 или Р3 — все требуемые подкатегории товара.
        m.category("Правила")
        attribute(m, "Правила", "Р.Атрибут", "Атрибут", "Атрибуты")
        attribute(m, "Правила", "Р.Состав", "Состав", "Категории")

        def rule(name, result, *groups):
            m.category(name)
            m.include(name, "Правила")
            m.field(name, "Р.Атрибут", "СА.Товар")
            m.field(name, "Р.Состав", result)
            for group in groups:
                m.include(group, name)

        rule("Р1", "По длине", "Мерные")
        rule("Р2", "По фасовке", "Фасованные")
        if intersection:
            rule("Р3", "По виду запаса", "Мерные", "Фасованные")

        m.prop("Единица", "Единица измерения", "Единицы")
        m.assign("Атрибуты", "Единица")
        m.assign("Свойства", "Единица")
        m.put("Д.Длина", "Единица", "м")
        for p, unit in [("Число отрезков", "шт."), ("Общая длина", "м")]:
            m.prop(p, p, "Целые")
            m.put(p, "Единица", unit)
    return m


def extension(m, a, value):
    """Индивидуальное назначение, затем правила для групп."""
    direct = m.read(a, LAYOUT, value)
    if direct is not None:
        return direct
    matched = {}
    for r in members(m, "Правила"):
        if m.attr(r, "Р.Атрибут") == a:
            groups = set(members(m, r))
            if all(m.fits(value, g) for g in groups):
                matched[r] = groups
    # В опыте есть только конъюнкции двух независимых признаков.
    best = [r for r, groups in matched.items() if not any(groups < t for t in matched.values())]
    results = {m.attr(r, "Р.Состав") for r in best}
    require(results, f"Не задан состав для {value}")
    require(len(results) == 1, f"Коллизия для {value} — {', '.join(best)}")
    return results.pop()


def layouts(m, category, path=()):
    """Разворачиваем конечные ветви при настройке. По одному выбору на каждом шаге."""
    require(category not in path, f"Цикл в составе аналитики — {category}")
    if category == EMPTY:
        yield {}, set()
        return
    columns = describe(m, category).columns
    fields = {col.attribute for col in columns}
    selectors = [col for col in columns if m.rows(
        "SELECT 1 FROM applicable WHERE x=? AND p=?", col.attribute, LAYOUT)]
    if not selectors:
        yield {}, fields
        return
    require(len(selectors) == 1, "В опыте поддержан один выбор на каждом шаге")
    col = selectors[0]
    for value in members(m, col.value_type):
        next_category = extension(m, col.attribute, value)
        for choices, rest in layouts(m, next_category, path + (category,)):
            require(not fields.intersection(rest), "Повтор измерения")
            yield {col.attribute: value, **choices}, fields | rest


def prepare(m):
    """Четыре состава одного счёта размещаем в общей таблице."""
    rows = []
    for values, fields in layouts(m, m.read(ACCOUNT, LAYOUT)):
        rows.append((ACCOUNT, values["СА.Товар"], values.get("В.Вид", ""),
                     "Ф.Фасовка" in fields, "Д.Длина" in fields))
    m.db.executescript(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))
    with m.db:
        m.db.executemany("INSERT INTO Составы VALUES (?,?,?,?,?)", rows)
        m.db.executemany("INSERT INTO Фасовки VALUES (?,?)", [
            ("Мука", "Мешок 25 кг"), ("Мука", "Пачка 1 кг"), (CABLE, "Бухта 100 м")])

# Для точного поиска задаём все применимые поля. Поиск по префиксу — другой запрос.
EXACT = """SELECT Номер FROM Позиции
    WHERE Счёт=? AND Склад=? AND Товар=? AND coalesce(Вид,'')=coalesce(?,'')
    AND coalesce(Фасовка,'')=coalesce(?,'') AND coalesce(Длина,0)=coalesce(?,0)"""
BY_PRODUCT = "SELECT Номер FROM Позиции WHERE Счёт=? AND Склад=? AND Товар=?"
BALANCE = "SELECT coalesce(sum(Штук),0) FROM Движения WHERE Позиция=? AND Шаг<=?"
SAMPLES = [
    ("Чайник", None, None, None),
    ("Мука", None, "Мешок 25 кг", None),
    ("Мука", None, "Пачка 1 кг", None),
    (CABLE, PACKED, "Бухта 100 м", None),
    (CABLE, CUT, None, 25),
    (CABLE, CUT, None, 20),
]


def position(m, product, kind=None, pack=None, length=None, warehouse="Основной"):
    """Найти или открыть позицию внутри транзакции вызывающей стороны."""
    require(kind != "" and pack != "", "Недопустимая пустая ссылка")
    require(length is None or type(length) is int and length > 0, "Нужна целая положительная длина")
    args = (ACCOUNT, warehouse, product, kind, pack, length)
    found = m.rows(EXACT, *args)
    if found:
        return found[0][0]
    return m.db.execute("""INSERT INTO Позиции (Счёт,Склад,Товар,Вид,Фасовка,Длина)
                           VALUES (?,?,?,?,?,?)""", args).lastrowid


def example():
    m = settings()
    prepare(m)
    with m.db:
        for args in SAMPLES:
            position(m, *args)
        for length, count in [(10, 3), (20, 1), (25, 2)]:
            p = position(m, CABLE, CUT, length=length)
            m.db.execute("INSERT INTO Движения VALUES (0,?,?)", (p, count))
    return m


def issue(m, source, size=5):
    """Одна продажа из начального остатка. Шаг 1 — разделка, шаг 2 — отпуск."""
    require(type(size) is int and type(source) is int and 0 < size <= source,
            "Нельзя получить такой отрезок")

    def move(step, length, delta):
        p = position(m, CABLE, CUT, length=length)
        m.db.execute("INSERT INTO Движения VALUES (?,?,?)", (step, p, delta))

    with m.db:
        require(not m.rows("SELECT 1 FROM Движения WHERE Шаг>0"), "Продажа уже выполнена")
        p = position(m, CABLE, CUT, length=source)
        require(m.rows(BALANCE, p, 0)[0][0] > 0, "Нет такого отрезка на складе")
        if size < source:
            move(1, source, -1)
            move(1, size, 1)
            move(1, source - size, 1)
        move(2, size, -1)


def pieces(m, step):
    return dict(m.rows("""
        SELECT п.Длина, sum(д.Штук)
        FROM Позиции п JOIN Движения д ON д.Позиция=п.Номер
        WHERE п.Счёт=? AND п.Склад=? AND п.Товар=? AND п.Вид=? AND д.Шаг<=?
        GROUP BY п.Длина HAVING sum(д.Штук)<>0 ORDER BY п.Длина
    """, ACCOUNT, "Основной", CABLE, CUT, step))


def totals(stock, size=25):
    require(type(size) is int and size > 0, "Нужна целая положительная длина")
    return (sum(stock.values()), sum(n * length for length, n in stock.items()),
            sum(n * (length // size) for length, n in stock.items()))


def show_plans():
    m = settings()
    with closing(m.db):
        prepare(m)
        with m.db:
            for i in range(1001):
                for args in SAMPLES:
                    position(m, *args, warehouse=f"С{i}")
        m.db.execute("ANALYZE Позиции")
        print("Число позиций", m.rows("SELECT count(*) FROM Позиции")[0][0])
        prefix = (ACCOUNT, "С0", CABLE)
        for sql, args in [(EXACT, (*prefix, CUT, None, 25)), (BY_PRODUCT, prefix)]:
            print(m.rows("EXPLAIN QUERY PLAN " + sql, *args)[0][-1])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Складские позиции и длины отрезков")
    parser.add_argument("--plan", action="store_true", help="Показать планы поиска позиций")
    args = parser.parse_args()
    print("Длина в метрах → число отрезков | Всего штук | Метраж | Можно выдать по 25 м")
    for source in (10, 25):
        model = example()
        with closing(model.db):
            issue(model, source)
            print(f"Отпускаем 5 м из {source} м")
            for step, label in enumerate(("До разделки", "После разделки", "После отпуска")):
                stock = pieces(model, step)
                print(label, stock, *totals(stock), sep=" | ")
    if args.plan:
        show_plans()
