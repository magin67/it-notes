"""Опыт 23. Одно свойство «Отбор» у подкатегории и у варианта отчёта.

Запуск: python order_filters.py --limit 7 --house 7
Все данные создаются в памяти. Заказы и отчёты взяты из опытов 19–21.
"""

import argparse
import json
from contextlib import closing
from pathlib import Path

import projections as pr
import storage
from self_description import report, require


SUBSET = "Крупные заказы"
VARIANT = "Доставка по выбору"
LINKED = "Доставка крупных заказов"
FILTER = "Отбор"
GREATER = "Больше"
LIST = "Перечень"
INTERVAL = "Интервал"
ANY = "Универсум"


def describe_filters(m, installation):
    """Ключ условия задаёт один ответ при полном контексте отбора."""
    with m.change():
        for c in ("Подкатегории по свойствам", "Варианты отчётов", "Владельцы отбора", "Товары"):
            m.category(c)
        for product in ("Т1", "Т2", "Т3"):
            m.register(product, "Товары")
        m.prop("Товар", "Товар заказа", "Товары")
        m.assign("Заказы", "Товар")
        m.put("З1", "Товар", "Т1")
        m.put("З2", "Товар", "Т2")

        storage.attribute(m, "Подкатегории по свойствам", "Под.Родитель", "Родитель", "Категории")
        storage.attribute(m, "Варианты отчётов", "В.Источник", "Источник", "Категории")
        storage.attribute(m, "Варианты отчётов", "В.Отчёт", "Отчёт", "Отчёты")
        m.category(SUBSET)
        m.include(SUBSET, "Подкатегории по свойствам")
        m.field(SUBSET, "Под.Родитель", "Заказы")
        for variant, source in ((VARIANT, "Заказы"), (LINKED, SUBSET)):
            m.register(variant, "Варианты отчётов")
            m.field(variant, "В.Источник", source)
            m.field(variant, "В.Отчёт", "Доставка")
        for owner in (SUBSET, VARIANT, LINKED):
            m.include(owner, "Владельцы отбора")
        m.put("Товары", "Таблица", "Товары", installation)
    add_filter_projection(m, installation)


def add_filter_projection(m, installation):
    """Общая для опытов 23 и 24 проекция. Владельцев задаёт приложение."""
    with m.change():
        m.category("Виды селекторов")
        for kind in (GREATER, LIST, INTERVAL, ANY):
            m.register(kind, "Виды селекторов")
        context = {"Группа": "Целые", "Показатель": "Свойства"}
        # В этом хранилище аргументы разных видов кодируем в одном строковом поле.
        selector = {"Вид": "Виды селекторов", "Аргумент": "Строки"}
        pr.record(m, "Контекст отбора", "КО.", context)
        pr.record(m, "Селекторы", "Сел.", selector)
        pr.record(m, "Условия отбора", "Усл.",
                  {"Владелец": "Владельцы отбора", **context, **selector},
                  ("Владелец", "Группа", "Показатель"))
        pr.projection(m, FILTER, "Условия отбора", "Усл.Владелец",
                      {"Усл." + name: "Сел." + name for name in selector},
                      {"Усл." + name: "КО." + name for name in context})
        m.include(FILTER, "Однозначные проекции")
        for c in ("Владельцы отбора", "Виды селекторов", "Условия отбора"):
            m.put(c, "Таблица", c, installation)


def example(installation="У1", second=8):
    """Получаем рабочую копию с таблицами и проекциями заданной установки."""
    m = storage.example(second)
    try:
        pr.add_order_projections(m, installation)
        describe_filters(m, installation)
        # Сам срез опыта 20 остаётся доступен только для чтения.
        with closing(storage.snapshot(m, installation).db) as snapshot:
            snapshot.backup(m.db)
        m.db.executescript(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))
        return m
    except Exception:
        m.db.close()
        raise


def encode(m, domain, kind, arg):
    """Один код на каждый набор элементов в пределах заданной категории."""
    require(domain in ("Целые", "Товары"), f"Неизвестная область селектора {domain}")
    if kind == LIST:
        require(isinstance(arg, (tuple, list, set, frozenset)), "Нужен перечень")
        require(all(m.fits(v, domain) for v in arg), f"Неверный элемент перечня для {domain}")
        arg = sorted(set(arg))
    elif kind == GREATER:
        require(domain == "Целые" and m.fits(arg, domain), "Нужна целая граница")
    elif kind == INTERVAL:
        require(domain == "Целые" and isinstance(arg, (list, tuple)) and len(arg) == 2
                and all(m.fits(v, domain) for v in arg) and arg[0] < arg[1],
                "Нужны две целые границы по возрастанию")
    else:
        require(kind == ANY and arg is None, "Ожидается универсум без аргумента")
    return json.dumps(arg, ensure_ascii=False, separators=(",", ":"))


def matches(value, kind, arg):
    if kind == GREATER:
        return value > arg
    if kind == INTERVAL:
        return arg[0] < value < arg[1]
    if kind == LIST:
        return value in arg
    require(kind == ANY, f"Неизвестный вид селектора {kind}")
    return True


def replace(m, owner, conditions):
    """Замена всех условий владельца. Одна строка — группа, свойство, вид, аргумент."""
    require(m.fits(owner, "Владельцы отбора"), f"Нельзя задать отбор для {owner}")
    rows = []
    for group, prop, kind, arg in conditions:
        require(type(group) is int and group > 0, "Нужен положительный номер группы")
        domain = m.attr(prop, "С.Тип")
        rows.append((owner, group, prop, kind, encode(m, domain, kind, arg)))
    with m.db:
        m.db.execute("DELETE FROM [Условия отбора] WHERE Владелец=?", (owner,))
        m.db.executemany("""INSERT INTO [Условия отбора]
                            (Владелец, Группа, Показатель, Вид, Аргумент)
                            VALUES (?, ?, ?, ?, ?)""", rows)


def conditions(m, owner, installation="У1", *, group=None, prop=None):
    """Полный либо неполный контекст свойства «Отбор»."""
    ctx = {}
    if group is not None:
        ctx["КО.Группа"] = group
    if prop is not None:
        ctx["КО.Показатель"] = prop
    return pr.project(m, FILTER, owner, ctx, installation=installation)


def read_groups(m, owner, installation="У1"):
    groups = {}
    for ctx, selector in conditions(m, owner, installation):
        prop = ctx["КО.Показатель"]
        kind, raw = selector["Сел.Вид"], selector["Сел.Аргумент"]
        arg = json.loads(raw)
        require(encode(m, m.attr(prop, "С.Тип"), kind, arg) == raw,
                f"Неканоническая запись селектора для {prop}")
        groups.setdefault(ctx["КО.Группа"], []).append((prop, kind, arg))
    return groups


def matching_groups(groups, values):
    return tuple(g for g, tests in groups.items()
                 if all(matches(values[p], k, a) for p, k, a in tests))


def select(m, owner, installation="У1"):
    """Каждый прошедший заказ и номера всех подходящих групп данного владельца."""
    if m.fits(owner, "Варианты отчётов"):
        source = m.attr(owner, "В.Источник")
    else:
        source = m.attr(owner, "Под.Родитель")
    if source == "Заказы":
        orders = storage.members(m, source)
    else:
        require(m.fits(owner, "Варианты отчётов") and m.fits(source, "Подкатегории по свойствам"),
                f"Неподдерживаемый источник {source}")
        orders = select(m, source, installation)

    groups = read_groups(m, owner, installation)
    # Сначала читаем каждый нужный показатель один раз на заказ.
    # В этом опыте нужны однозначные заполненные свойства с пустым контекстом.
    props = {p for group in groups.values() for p, _, _ in group}
    result = {}
    for order in orders:
        values = {}
        for p in props:
            value = m.read(order, p)
            require(value is not None, f"Не заполнено {p} у {order}")
            values[p] = value
        hits = matching_groups(groups, values)
        if hits or not groups:
            result[order] = hits
    return result


def delivery(m, variant, installation="У1"):
    orders = select(m, variant, installation)
    return report(m, m.attr(variant, "В.Отчёт"), orders)


def add_discount(m, products, percent):
    code = encode(m, "Товары", LIST, products)
    with m.db:
        return m.db.execute("INSERT INTO Скидки (Вид, Аргумент, Процент) VALUES (?,?,?)",
                            (LIST, code, percent)).lastrowid


def exact_discount(m, products):
    code = encode(m, "Товары", LIST, products)
    rows = m.rows("SELECT Процент FROM Скидки WHERE Вид=? AND Аргумент=?", LIST, code)
    return rows[0][0] if rows else None


def candidates(m, product):
    """Здесь возвращаем все подходящие правила, без выбора скидки при коллизии."""
    return m.rows("""SELECT Номер, Процент FROM [Товары правил]
                     JOIN Скидки ON Правило=Номер WHERE Товар=? ORDER BY Номер""", product)


def show(m, u, limit, house):
    print(f"\n{u}. Заказ | Дом | Количество | Товар")
    for order in storage.members(m, "Заказы"):
        print(order, m.read(order, "Дом"), m.read(order, "Количество"),
              m.read(order, "Товар"), sep=" | ")

    def show_report(variant):
        orders = select(m, variant, u)
        rows = report(m, m.attr(variant, "В.Отчёт"), orders)
        print(" ", variant, "—", ", ".join(orders) or "нет строк")
        for number, row in rows.items():
            print(f"    Дом {number} | Заказов {row['Заказов']} | Всего {row['Количество']} шт.")

    count = (1, "Количество", GREATER, limit)
    replace(m, SUBSET, [count])
    replace(m, VARIANT, [count])
    print(f"Количество > {limit}. Подкатегория и два отчёта")
    print(" ", SUBSET, "—", ", ".join(select(m, SUBSET, u)) or "нет заказов")
    show_report(VARIANT)
    show_report(LINKED)
    print(f"Поднимем границу подкатегории до {limit + 1}")
    replace(m, SUBSET, [(1, "Количество", GREATER, limit + 1)])
    show_report(VARIANT)
    show_report(LINKED)

    for group, op in ((1, "И"), (2, "ИЛИ")):
        replace(m, VARIANT, [count, (group, "Дом", LIST, [house])])
        print(f"Количество > {limit} {op} дом = {house}")
        for order, groups in select(m, VARIANT, u).items():
            print(" ", order, "подошёл по группам", ", ".join(map(str, groups)))
        show_report(VARIANT)

    print("Пустой перечень товаров")
    replace(m, VARIANT, [(1, "Товар", LIST, [])])
    show_report(VARIANT)
    print("Сняли отбор")
    replace(m, VARIANT, [])
    show_report(VARIANT)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Один отбор для подкатегории и отчёта")
    parser.add_argument("--limit", type=int, default=7, help="строгая нижняя граница количества")
    parser.add_argument("--house", type=int, default=7, help="номер дома для второй проверки")
    args = parser.parse_args()
    for installation in ("У1", "У2"):
        model = example(installation)
        with closing(model.db):
            show(model, installation, args.limit, args.house)
            add_discount(model, ["Т1", "Т2"], 5)
            add_discount(model, ["Т2", "Т3"], 7)
            print("Скидка для перечня Т2, Т1, Т1 —", exact_discount(model, ["Т2", "Т1", "Т1"]), "%")
            for number, rate in candidates(model, "Т2"):
                print(f"  Т2 подходит под правило № {number} со скидкой {rate} %")
