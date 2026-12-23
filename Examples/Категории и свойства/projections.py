"""Опыт 21. Проекции бессылочной категории. Запуск — python projections.py.

Описания читаем средствами опыта 19, таблицы строим средствами опыта 20.
Источник — сама категория или её подкатегория с отбором по равенству.
Множество ответов возвращаем списком в определённом порядке.
"""

from contextlib import closing
from dataclasses import dataclass

import storage
from self_description import Model, require
from storage import add_storage, attribute, create_tables, describe, key, members, quote


OWNER, CONTEXT, VALUE = "Владелец", "Контекст", "Значение"
ROLE = "Роль в проекции"
PART = "Компонент в проекции"
EMPTY = "Пустой контекст"
SUBSETS = "Подкатегории по равенству"


def add_projections(m):
    with m.change():
        m.category("Проекции")
        m.category("Однозначные проекции")
        m.category(SUBSETS)
        attribute(m, SUBSETS, "ПК.Родитель", "Родитель", "Категории")
        m.category("Роли атрибутов")
        for role in (OWNER, CONTEXT, VALUE):
            m.register(role, "Роли атрибутов")
        attribute(m, "Проекции", "Пр.Источник", "Источник", "Категории")
        for p, t in [(ROLE, "Роли атрибутов"), (PART, "Атрибуты")]:
            m.prop(p, p, t)
            m.assign("Атрибуты", p, "Проекции")


def projection(m, p, source, owner, value, context=None):
    """Для простого значения указываем ссылку на атрибут источника.
    Для составного — соответствие {атрибут источника: атрибут значения}.
    Тем же способом задаём состав владельца и контекста.
    """
    def category(spec):
        if spec is None:
            return EMPTY
        if isinstance(spec, str):
            return m.attr(spec, "А.Тип")
        require(spec, f"Пустой набор атрибутов у {p}")
        return m.attr(next(iter(spec.values())), "А.Категория")

    m.prop(p, p, category(value))
    m.include(p, "Проекции")
    m.field(p, "Пр.Источник", source)
    m.assign(category(owner), p, category(context))
    for role, spec in [(OWNER, owner), (CONTEXT, context), (VALUE, value)]:
        if isinstance(spec, str):
            m.put(spec, ROLE, role, p)
        elif spec is not None:
            for a, component in spec.items():
                m.put(a, ROLE, role, p)
                m.put(a, PART, component, p)
    layout(m, p)


@dataclass(frozen=True)
class Plan:
    source: str
    base: str
    fixed: dict
    groups: dict
    owners: tuple
    single: bool


def selection(m, source, attrs):
    """Отбираем по равенству заданным значениям атрибутов родителя."""
    fixed = {}
    for a, v in m.rows("SELECT p, v FROM fact WHERE x=? AND ctx='()'", source):
        if m.fits(a, "Атрибуты"):
            require(a in attrs, f"Чужой атрибут отбора {a} у {source}")
            require(m.fits(v, attrs[a].value_type), f"Неверный тип отбора {a}")
            fixed[a] = v
    return fixed


def plan(m, p):
    """Читаем условия источника и распределение оставшихся атрибутов по ролям."""
    require(m.fits(p, "Проекции"), f"{p} не является проекцией")
    source = m.attr(p, "Пр.Источник")
    subset = m.fits(source, SUBSETS)
    base = m.attr(source, "ПК.Родитель") if subset else source
    structure = describe(m, base)
    require(not structure.referenced, f"Нужна бессылочная категория для {p}")
    attrs = {col.attribute: col for col in structure.columns}
    fixed = selection(m, source, attrs) if subset else {}

    assignment = m.rows("SELECT c, ctx_type FROM assignment WHERE p=?", p)
    require(len({t for c, t in assignment}) == 1, f"Нужен один состав контекста {p}")
    owners = tuple(c for c, t in assignment)
    types = {OWNER: owners[0], CONTEXT: assignment[0][1], VALUE: m.attr(p, "С.Тип")}
    groups = {r: {} for r in types}
    used = m.rows("SELECT x FROM fact WHERE p IN (?,?) AND ctx=?", ROLE, PART, p)
    require(all(a in attrs for (a,) in used), f"Чужой атрибут в описании {p}")
    require(all(a not in fixed for (a,) in used), f"Условие и роль у одного атрибута в {p}")
    for a, col in attrs.items():
        if a in fixed:
            continue
        role = m.read(a, ROLE, p)
        require(role in groups, f"Не указана роль {a} в {p}")
        part = m.read(a, PART, p)
        require(part not in groups[role], f"Повтор компонента в роли «{role}» у {p}")
        groups[role][part] = col
    for role, group in groups.items():
        t = types[role]
        if not group:
            require(role == CONTEXT and t == EMPTY, f"Не задана роль «{role}» у {p}")
        elif None in group:
            # Колонка может содержать все заказы, а свойство — относиться
            # лишь к срочным и оплаченным. Проверяем обе принадлежности при чтении.
            require(len(group) == 1 and (role == OWNER or group[None].value_type == t),
                    f"Неверный тип в роли «{role}» у {p}")
        else:
            require(role != OWNER or len(owners) == 1, f"Неоднозначный состав владельца {p}")
            target = describe(m, t)
            expected = {col.attribute: col.value_type for col in target.columns}
            actual = {part: col.value_type for part, col in group.items()}
            require(not target.referenced and actual == expected,
                    f"Состав роли «{role}» не соответствует категории {t}")
    # При полном контексте известны значения всех атрибутов, кроме выдаваемых.
    bound = set(attrs) - {col.attribute for col in groups[VALUE].values()}
    single = any(set(k) <= bound for k in structure.keys)
    require(single or not m.fits(p, "Однозначные проекции"), f"Не определён ключ для {p}")
    return Plan(source, base, {attrs[a].name: v for a, v in fixed.items()}, groups, owners, single)


def layout(m, p):
    description = plan(m, p)
    return description.source, description.groups


def project(m, p, owner, context=None, *, installation="У1"):
    """При свободном контексте возвращаем пары (контекст, значение)."""
    description = plan(m, p)
    groups = description.groups
    conditions = [f"{quote(name)} = ?" for name in description.fixed]
    args = list(description.fixed.values())

    def bind(role, obj):
        group = groups[role]
        parts = {None: obj} if None in group else obj
        require(isinstance(parts, dict) and parts.keys() <= group.keys()
                and (role == CONTEXT or parts.keys() == group.keys()),
                f"Неверный состав аргумента «{role}»")
        for part, v in parts.items():
            col = group[part]
            require(m.fits(v, col.value_type), f"Неверный тип аргумента {col.attribute}")
            conditions.append(f"{quote(col.name)} = ?")
            args.append(v)
        return {part: col for part, col in group.items() if part not in parts}

    bind(OWNER, owner)
    if None in groups[OWNER]:
        require(any(m.fits(owner, c) for c in description.owners),
                f"Свойство {p} неприменимо к {owner}")
    free = groups[CONTEXT]
    if context is not None:
        require(free, f"У {p} пустой контекст")
        free = bind(CONTEXT, context)
    result = groups[VALUE]
    columns = ", ".join(quote(col.name) for col in (*free.values(), *result.values()))
    table = m.read(description.base, "Таблица", installation)
    require(table, f"Не задана таблица для {description.base} в {installation}")
    sql = f"SELECT DISTINCT {columns} FROM {quote(table)} WHERE {' AND '.join(conditions)} ORDER BY {columns}"

    def unpack(group, values):
        return values[0] if None in group else dict(zip(group, values))

    answers = []
    for row in m.rows(sql, *args):
        v = unpack(result, row[len(free):])
        answers.append((unpack(free, row[:len(free)]), v) if free else v)
    return answers


def record(m, c, prefix, fields, keys=None):
    """По умолчанию все атрибуты образуют один ключ."""
    m.category(c)
    m.include(c, "Бессылочные категории")
    for name, t in fields.items():
        attribute(m, c, prefix + name, name, t)
    key(m, c, "Ключ " + c, *(prefix + name for name in (keys or fields)))


def add_order_projections(m, installation):
    """В базе опыта 20 описываем проекции для выбранного размещения."""
    add_projections(m)
    registers = {p: h for h, props in storage.routes(m, installation).items() for p in props}
    with m.change():
        a = "Х1.Свойство"
        m.include(a, "Свойства")
        m.assign(SUBSETS, a)
        for p, subset in (("Дом", "Х1.Дома"), ("Количество", "Х1.Количества")):
            base = registers[p]
            source = base
            if base == "Х1":
                source = subset
                m.category(source)
                m.include(source, "Бессылочные категории")
                m.include(source, SUBSETS)
                m.field(source, "ПК.Родитель", base)
                m.put(source, a, p)

            # Сохраняем ссылки на прежние свойства и все их назначения.
            m.include(p, "Проекции")
            m.include(p, "Однозначные проекции")
            m.field(p, "Пр.Источник", source)
            m.put(f"{base}.Владелец", ROLE, OWNER, p)
            m.put(f"{base}.Значение", ROLE, VALUE, p)
            plan(m, p)


def order_example(installation, second=8, *, swap=False):
    m = storage.example(second)
    with closing(m.db):
        add_order_projections(m, installation)
        if swap:
            # Контрольная ошибка только в описаниях. Числа в заказах не меняем.
            require(installation == "У1", "Два отбора есть только в У1")
            with m.change():
                m.db.executemany("UPDATE fact SET v=? WHERE x=? AND p='Х1.Свойство' AND ctx='()'",
                                 [("Количество", "Х1.Дома"), ("Дом", "Х1.Количества")])
        return storage.snapshot(m, installation)


def add_participation(m):
    pair = {"Сотрудник": "Сотрудники", "Проект": "Проекты"}
    with m.change():
        m.register("У1", "Установки")
        for c, values in [("Сотрудники", ("С1", "С2")), ("Проекты", ("П1", "П2")),
                          ("Роли", ("Аналитик", "Руководитель")),
                          ("Даты", ("2026-03-01", "2026-05-01", "2026-06-01",
                                    "2026-07-01", "2026-08-01", "2026-09-01"))]:
            m.category(c)
            for v in values:
                m.register(v, c)

        # Два типа составных значений. Список всех возможных пар не нужен.
        record(m, "Пара", "Пара.", pair)
        record(m, "Проект и роль", "ПР.", {"Проект": "Проекты", "Роль": "Роли"})
        record(m, "Участия", "У.", pair)
        record(m, "Назначения", "Н.", {**pair, "Роль": "Роли"})
        dated = {**pair, "Дата": "Даты"}
        record(m, "Движения", "Д.", {**dated, "Изменение": "Целые"}, dated)
        record(m, "Состояния", "А.", {**dated, "Актуальность": "Целые"}, dated)
        record(m, "Доли", "Дл.", {**dated, "Процентов": "Целые"}, dated)
        record(m, "Участия на дату", "Т.", dated)
        for c in ("Сотрудники", "Проекты", "Роли", "Даты", "Участия", "Назначения",
                  "Движения", "Состояния", "Участия на дату", "Доли"):
            m.put(c, "Таблица", c, "У1")

        projection(m, "Проекты сотрудника", "Участия", "У.Сотрудник", "У.Проект")
        projection(m, "Сотрудники проекта", "Участия", "У.Проект", "У.Сотрудник")
        projection(m, "Проекты на дату", "Участия на дату", "Т.Сотрудник", "Т.Проект", "Т.Дата")
        projection(m, "Сотрудники на дату", "Участия на дату", "Т.Проект", "Т.Сотрудник", "Т.Дата")
        projection(m, "Актуальность участия", "Состояния",
                   {"А.Сотрудник": "Пара.Сотрудник", "А.Проект": "Пара.Проект"},
                   "А.Актуальность", "А.Дата")
        projection(m, "Доля участия", "Доли",
                   {"Дл.Сотрудник": "Пара.Сотрудник", "Дл.Проект": "Пара.Проект"},
                   "Дл.Процентов", "Дл.Дата")

        # Три пары дуальных свойств используют одни и те же четыре назначения.
        for p, owner, value, context in [
            ("Проекты сотрудника по роли", "Сотрудник", "Проект", "Роль"),
            ("Сотрудники проекта по роли", "Проект", "Сотрудник", "Роль"),
            ("Роли сотрудника по проекту", "Сотрудник", "Роль", "Проект"),
            ("Исполнители роли по проекту", "Роль", "Сотрудник", "Проект"),
            ("Роли проекта по сотруднику", "Проект", "Роль", "Сотрудник"),
            ("Проекты по роли и сотруднику", "Роль", "Проект", "Сотрудник"),
        ]:
            projection(m, p, "Назначения", "Н." + owner, "Н." + value, "Н." + context)
        projection(m, "Назначения сотрудника", "Назначения", "Н.Сотрудник",
                   {"Н.Проект": "ПР.Проект", "Н.Роль": "ПР.Роль"})
        projection(m, "Роли участника", "Назначения",
                   {"Н.Сотрудник": "Пара.Сотрудник", "Н.Проект": "Пара.Проект"}, "Н.Роль")


def example():
    m = Model()
    add_storage(m)
    add_projections(m)
    add_participation(m)
    create_tables(m, {c: name for c in members(m, "Категории")
                      if (name := m.read(c, "Таблица", "У1")) is not None})
    with m.db:
        # Подготовка учебных срезов. До начала наблюдения участия отсутствуют.
        m.db.executemany("""INSERT INTO Движения (Сотрудник, Проект, Дата, Изменение)
                            VALUES (?, ?, ?, ?)""", [
            ("С1", "П1", "2026-03-01", 1), ("С1", "П1", "2026-06-01", -1),
            ("С1", "П1", "2026-08-01", 1), ("С1", "П2", "2026-03-01", 1),
            ("С2", "П1", "2026-03-01", 1),
        ])
        # Для двух сотрудников, двух проектов и шести дат перебираем все 24 случая.
        m.db.execute("""
            INSERT INTO Состояния (Сотрудник, Проект, Дата, Актуальность)
            SELECT с.Ссылка, п.Ссылка, д.Ссылка, coalesce(sum(м.Изменение), 0)
            FROM Сотрудники с CROSS JOIN Проекты п CROSS JOIN Даты д
            LEFT JOIN Движения м ON м.Сотрудник=с.Ссылка AND м.Проект=п.Ссылка
                                  AND м.Дата<=д.Ссылка
            GROUP BY с.Ссылка, п.Ссылка, д.Ссылка
        """)
        require(not m.rows("SELECT 1 FROM Состояния WHERE Актуальность NOT IN (0,1)"),
                "Неверная история участия")
        m.db.execute("""INSERT INTO [Участия на дату] (Сотрудник, Проект, Дата)
                        SELECT Сотрудник, Проект, Дата FROM Состояния WHERE Актуальность=1""")
        m.db.execute("""INSERT INTO Участия (Сотрудник, Проект)
                        SELECT Сотрудник, Проект FROM [Участия на дату] WHERE Дата='2026-05-01'""")
        # Доли указаны только на 1 мая. Из одного факта участия их получить нельзя.
        m.db.executemany("""INSERT INTO Доли (Сотрудник, Проект, Дата, Процентов)
                            VALUES (?, ?, '2026-05-01', ?)""", [
            ("С1", "П1", 60), ("С1", "П2", 40), ("С2", "П1", 100),
        ])
        m.db.executemany("INSERT INTO Назначения (Сотрудник, Проект, Роль) VALUES (?, ?, ?)", [
            ("С1", "П1", "Аналитик"), ("С1", "П2", "Аналитик"),
            ("С1", "П2", "Руководитель"), ("С2", "П1", "Руководитель"),
        ])
    return m


if __name__ == "__main__":
    model = example()
    with closing(model.db):
        print("Назначения на 1 мая. Роли атрибутов")
        print("Свойство | Владелец | Контекст | Значение")
        for p in members(model, "Проекции"):
            source, roles = layout(model, p)
            if source == "Назначения":
                parts = [", ".join(col.name for col in group.values()) or "—" for group in roles.values()]
                print(" | ".join([p, *parts]))
        print("\nПроекты сотрудника С1", project(model, "Проекты сотрудника", "С1"))
        print("Сотрудники проекта П1", project(model, "Сотрудники проекта", "П1"))
        print("Все назначения С1", project(model, "Назначения сотрудника", "С1"))
        print("С1 как аналитик", project(model, "Проекты сотрудника по роли", "С1", "Аналитик"))
        pair = {"Пара.Сотрудник": "С1", "Пара.Проект": "П1"}
        print("Доля С1 в П1 на 1 мая, %", project(model, "Доля участия", pair, "2026-05-01")[0])
        print("\nДата | Актуальность пары С1, П1 | Проекты С1 | Сотрудники П1")
        for day in members(model, "Даты"):
            print(day, project(model, "Актуальность участия", pair, day)[0],
                  project(model, "Проекты на дату", "С1", day),
                  project(model, "Сотрудники на дату", "П1", day), sep=" | ")

    print("\nУстановка | Свойство | Источник | Отбор | З1 | З2")
    for u in ("У1", "У2"):
        model = order_example(u)
        with closing(model.db):
            for p in ("Дом", "Количество"):
                description = plan(model, p)
                condition = " и ".join(f"{a} = {v}" for a, v in description.fixed.items())
                values = [project(model, p, x, installation=u)[0] for x in ("З1", "З2")]
                print(u, p, description.source, condition or "—", *values, sep=" | ")

    print("\nВ У1 перепутали отборы. В каждой паре сначала дом, затем количество.")
    print("Заказ | Прежнее чтение | Проекции")
    model = order_example("У1", swap=True)
    with closing(model.db):
        for x in ("З1", "З2"):
            props = ("Дом", "Количество")
            print(x, tuple(model.read(x, p) for p in props),
                  tuple(project(model, p, x)[0] for p in props), sep=" | ")
