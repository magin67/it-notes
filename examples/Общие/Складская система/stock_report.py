"""Опыт 24. Ведомость по муке. Запуск: python stock_report.py --plan

Используем неизменный список допустимых фасовок и полную историю с нуля.
Срез на дату берётся на конец дня. Период движений — (начало, конец].
"""

import argparse
from contextlib import closing
from functools import cache

import _warehouse_paths
import order_filters as filters
import projections as pr
import stock_units as stock
import storage
from property_calls import BY, add_calls, bind, generate, plan
from self_description import require


FLOUR, STORE = "Мука", "Основной"
BAG, PACK = "Мешок 25 кг", "Пачка 1 кг"
DATES = ("2026-06-20", "2026-06-21", "2026-06-22", "2026-06-23")
POSITION = "Позиция товара"
BALANCE = "Остаток товара"
CHANGE = "Изменение"
COUNT = "Число движений"
FIRST, LAST, MOVES = "Р.Начальный остаток", "Р.Конечный остаток", "Р.Число движений"
REPORT = "Ведомость"
SOURCE = "Источник строк"
PACKS = "Допустимые фасовки"
BY_PACKAGE = "Товары с аналитикой по складу и фасовке"
DISPLAY = "Роль в отчёте"


def position_shapes(m):
    """Состав выбирается сначала по счёту, затем по данным его аналитики."""
    with m.change():
        for c in ("Банковские счета", "Контрагенты", "Документы", "Позиции"):
            m.category(c)
        storage.attribute(m, "Позиции", "Пз.Открыта", "Открыта", "Целые")
        for account, title, prefix, fields in [
            ("51", "Аналитика денежных средств", "Ден.", {"Банковский счёт": "Банковские счета"}),
            ("62", "Аналитика расчётов", "Расч.",
             {"Контрагент": "Контрагенты", "Расчётный документ": "Документы"}),
        ]:
            pr.record(m, title, prefix, fields)
            m.register(account, "Счета")
            m.put(account, stock.LAYOUT, title)
        m.prop("Позиция", "Позиция", "Позиции")
        m.put("Позиция", BY, stock.LAYOUT, "Счета")
    return generate(m, "Счета", "Позиция", "Счёт", "Обращение за позицией ", "ОП")


def calculations(m, shapes):
    # Владелец проекции — товар, счёт «Запасы» фиксирован. Берём ветвь муки.
    flour, = [s for s in shapes if s.when == {"Счёт": stock.ACCOUNT, "СА.Товар": FLOUR}]
    rest = {k: v for k, v in flour.inputs.items() if k not in ("Счёт", "Товар")}
    with m.change():
        m.category(BY_PACKAGE)
        for s in shapes:
            if s.category == flour.category and s.when["Счёт"] == stock.ACCOUNT:
                m.include(s.when["СА.Товар"], BY_PACKAGE)

        m.category("Даты")
        storage.attribute(m, "Даты", "Дт.Шаг", "Шаг", "Целые")
        for step, day in enumerate(DATES):
            m.register(day, "Даты")
            m.field(day, "Дт.Шаг", step)

        pr.record(m, "Место хранения", "М.", rest)
        pr.record(m, "Срез", "Ср.", {**rest, "Дата": "Даты"})
        pr.record(m, "За период", "П.", {**rest, "Начало": "Даты", "Конец": "Даты"})
        for p, owner, ctx, result in [
            (POSITION, BY_PACKAGE, "Место хранения", "Позиции"),
            ("Остаток позиции", "Позиции", "Даты", "Целые"),
            (BALANCE, BY_PACKAGE, "Срез", "Целые"),
            (COUNT, BY_PACKAGE, "За период", "Целые"),
            ("Разность", "Целые", "Целые", "Целые"),
            (CHANGE, BY_PACKAGE, "За период", "Целые"),
        ]:
            m.prop(p, p, result)
            m.assign(owner, p, ctx)

    generate(m, BY_PACKAGE, BALANCE, "Товар", "Расчёт остатка", "О",
             {"Позиция": POSITION})
    generate(m, BY_PACKAGE, CHANGE, "Товар", "Расчёт изменения", "Р",
             {"Начальный остаток": BALANCE, "Конечный остаток": BALANCE, COUNT: COUNT})

    with m.change():
        # Запишем назначения заведомо не в порядке их выполнения.
        bind(m, "Р.Изменение", "Разность", LAST, {None: FIRST})
        for result, date in ((FIRST, "Р.Начало"), (LAST, "Р.Конец")):
            bind(m, result, BALANCE, "Р.Товар",
                 {"Ср.Склад": "Р.Склад", "Ср.Фасовка": "Р.Фасовка", "Ср.Дата": date})
        bind(m, MOVES, COUNT, "Р.Товар",
             {"П.Склад": "Р.Склад", "П.Фасовка": "Р.Фасовка",
              "П.Начало": "Р.Начало", "П.Конец": "Р.Конец"})
        bind(m, "О.Остаток товара", "Остаток позиции", "О.Позиция", {None: "О.Дата"})
        bind(m, "О.Позиция", POSITION, "О.Товар",
             {"М.Склад": "О.Склад", "М.Фасовка": "О.Фасовка"})


def report_settings(m):
    """Проекция для исходного перечня, два видимых столбца и три условия."""
    with m.change():
        m.register("У1", "Установки")
        pr.record(m, "Фасовки товара", "ФТ.", {"Товар": "Номенклатура", "Фасовка": "Фасовки"})
        m.put("Фасовки товара", "Таблица", "Фасовки", "У1")
        pr.projection(m, PACKS, "Фасовки товара", "ФТ.Товар", "ФТ.Фасовка")

        m.category("Отчёты")
        m.category("Владельцы отбора")
        m.register(REPORT, "Отчёты")
        m.include(REPORT, "Владельцы отбора")
        m.prop(SOURCE, SOURCE, "Свойства")
        m.assign("Отчёты", SOURCE)
        m.put(REPORT, SOURCE, PACKS)

        # Как в опыте 21, используем ссылки на атрибуты ещё и в роли свойств.
        m.category("Роли в отчёте")
        m.register("Колонка", "Роли в отчёте")
        m.prop(DISPLAY, DISPLAY, "Роли в отчёте")
        m.assign("Свойства", DISPLAY, "Отчёты")
        for a in (FIRST, LAST, MOVES, "Р.Изменение"):
            m.include(a, "Свойства")
        for a in (FIRST, LAST):
            m.put(a, DISPLAY, "Колонка", REPORT)

    filters.add_filter_projection(m, "У1")
    storage.create_tables(m, {c: c for c in ("Категории", "Свойства", "Владельцы отбора",
                                             "Виды селекторов", "Условия отбора")})
    filters.replace(m, REPORT, [(1, FIRST, filters.GREATER, 0), (2, LAST, filters.GREATER, 0),
                                (3, MOVES, filters.GREATER, 0)])


def post(m, step, pack, qty):
    """Позицию регистрируем при первом движении. Вызывается внутри m.change()."""
    number = stock.position(m, FLOUR, pack=pack)
    ref = f"П{number}"
    if not m.fits(ref, "Позиции"):
        m.register(ref, "Позиции")
        m.field(ref, "Пз.Открыта", step)
    require(m.attr(ref, "Пз.Открыта") <= step, "Позиция ещё не открыта")
    m.db.execute("INSERT INTO Движения VALUES (?,?,?)", (step, number, qty))


def example(*, opening=True):
    """В складской системе первый приход проводим вместе с документом в файловой базе."""
    m = stock.settings()
    try:
        pr.add_projections(m)
        add_calls(m)
        shapes = position_shapes(m)
        calculations(m, shapes)
        stock.prepare(m)
        report_settings(m)
        if opening:
            with m.change():
                post(m, 0, BAG, 1)
        return m, shapes
    except Exception:
        m.db.close()
        raise


def repack(m):
    with m.change():
        post(m, 1, BAG, -1)
        post(m, 1, PACK, 25)


def sell(m):
    with m.change():
        post(m, 2, PACK, -25)


class NotOpened(Exception):
    """Допустимая аналитика, по которой к моменту среза ещё не открыли позицию."""


def stock_reader(m, product, warehouse):
    """Общие для среза и периода операции. Кэш поиска живёт в пределах одного запроса."""
    require(m.fits(product, BY_PACKAGE), "Для этого товара нужен другой состав аналитики")
    require(m.fits(warehouse, "Склады"), "Неизвестный склад")
    step = {d: m.attr(d, "Дт.Шаг") for d in storage.members(m, "Даты")}
    allowed = pr.project(m, PACKS, product)
    level = plan(m, "Расчёт остатка")

    @cache
    def lookup(item, store, package):
        # Только поиск. Открывать новую позицию при чтении нельзя.
        rows = m.rows(stock.EXACT, stock.ACCOUNT, store, item, None, package, None)
        return rows[0][0] if rows else None

    def position(item, ctx):
        n = lookup(item, ctx["М.Склад"], ctx["М.Фасовка"])
        if n is None:
            raise NotOpened
        return f"П{n}"

    def balance(ref, date):
        if step[date] < m.attr(ref, "Пз.Открыта"):
            raise NotOpened
        return m.rows(stock.BALANCE, int(ref[1:]), step[date])[0][0]

    def stock_level(item, ctx):
        args = {"О.Товар": item, "О.Склад": ctx["Ср.Склад"],
                "О.Фасовка": ctx["Ср.Фасовка"], "О.Дата": ctx["Ср.Дата"]}
        try:
            return level.run(m, args, methods)["О.Остаток товара"]
        except NotOpened:
            # Проверены фасовка и склад, история полная, до первой записи остаток нулевой.
            return 0

    def movement_count(item, ctx):
        n = lookup(item, ctx["П.Склад"], ctx["П.Фасовка"])
        if n is None:
            return 0
        return m.rows("SELECT count(*) FROM Движения WHERE Позиция=? AND Шаг>? AND Шаг<=?",
                      n, step[ctx["П.Начало"]], step[ctx["П.Конец"]])[0][0]

    methods = {POSITION: position, "Остаток позиции": balance, BALANCE: stock_level,
               COUNT: movement_count, "Разность": lambda final, initial: final - initial}
    return step, allowed, methods


def balance_on(m, date, *, product=FLOUR, warehouse=STORE, pack=None):
    """Одно число при полной аналитике, пары (фасовка, остаток) при свободной фасовке."""
    step, allowed, methods = stock_reader(m, product, warehouse)
    require(date in step, "Неизвестная дата")

    def value(package):
        return methods[BALANCE](product, {"Ср.Склад": warehouse, "Ср.Фасовка": package, "Ср.Дата": date})

    if pack is None:
        return [(f, value(f)) for f in allowed]
    require(pack in allowed, "Недопустимая фасовка")
    return value(pack)


def calculate(m, start=DATES[0], end=DATES[2], *, product=FLOUR, warehouse=STORE,
              pack=None, source=PACKS):
    """Полный контекст возвращает запись. Свободная фасовка — таблицу с тем же расчётом."""
    step, allowed, methods = stock_reader(m, product, warehouse)
    require(start in step and end in step and step[start] <= step[end], "Неверный период")
    change = plan(m, "Расчёт изменения")

    def row(package):
        require(package in allowed, "Недопустимая фасовка")
        return change.run(m, {"Р.Товар": product, "Р.Склад": warehouse, "Р.Фасовка": package,
                              "Р.Начало": start, "Р.Конец": end}, methods)

    if pack is not None:
        return row(pack)
    candidates = allowed if source == PACKS else pr.project(m, source, product)
    return [row(f) for f in candidates]


def report(m, start=DATES[0], end=DATES[2]):
    """Отбор по значениям строки предшествует проекции на видимые колонки."""
    groups = filters.read_groups(m, REPORT)
    columns = [a for a in (FIRST, LAST, MOVES, "Р.Изменение")
               if m.read(a, DISPLAY, REPORT) == "Колонка"]
    rows = []
    for row in calculate(m, start, end, source=m.read(REPORT, SOURCE)):
        if not groups or filters.matching_groups(groups, row):
            rows.append((row["Р.Фасовка"], *(row[a] for a in columns)))
    return ("Фасовка", *(m.attr(a, "А.Имя") for a in columns)), rows


def show_plan(m, shapes):
    print("Какой состав ключа выбрать")
    for shape in shapes:
        print(", ".join(shape.when.values()), "→", ", ".join(shape.inputs))
    for c in ("Расчёт остатка", "Расчёт изменения"):
        print("\n" + c)
        for a, call in plan(m, c).calls.items():
            print(a, "←", call.prop, "|", call.owner, "|", ", ".join(call.context.values()))


def show_report(m, label, start, end):
    print(f"\n{label} ({start}, {end}]")
    columns, rows = report(m, start, end)
    print(*columns, sep=" | ")
    for row in rows:
        print(*row, sep=" | ")
    if not rows:
        print("Нет строк")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Остатки муки по фасовкам")
    parser.add_argument("--plan", action="store_true", help="показать ключи и порядок обращений")
    args = parser.parse_args()
    model, variants = example()
    with closing(model.db):
        if args.plan:
            show_plan(model, variants)
        repack(model)
        print("\nРасчёт после фасовки")
        print("Фасовка | Начало | Конец | Изменение | Движений")
        for r in calculate(model, end=DATES[1]):
            print(r["Р.Фасовка"], r[FIRST], r[LAST], r["Р.Изменение"], r[MOVES], sep=" | ")
        sell(model)
        show_report(model, "После продажи", DATES[0], DATES[2])
        show_report(model, "Следующий период", DATES[2], DATES[3])
        filters.replace(model, REPORT, [(1, FIRST, filters.GREATER, 0), (2, LAST, filters.GREATER, 0)])
        show_report(model, "Убрали условие по движениям", DATES[0], DATES[2])
