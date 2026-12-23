"""Проекции бессылочной категории. Запуск — python projections.py.

Описания читаем средствами опыта 19, таблицы строим средствами опыта 20.
Для каждой проекции в опыте одно назначение. Результат — множество значений
одного типа. В списке для печати сохраняем определённый порядок.
"""

from contextlib import closing

from self_description import Model, require
from storage import add_storage, attribute, create_tables, describe, key, members, quote


OWNER, CONTEXT, VALUE = "Владелец", "Контекст", "Значение"
ROLE = "Роль в проекции"
PART = "Компонент в проекции"
EMPTY = "Пустой контекст"


def add_projections(m):
    with m.change():
        m.category("Проекции")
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


def layout(m, p):
    """Восстанавливаем распределение атрибутов только по записям базы."""
    require(m.fits(p, "Проекции"), f"{p} не является проекцией")
    source = m.attr(p, "Пр.Источник")
    structure = describe(m, source)
    require(not structure.referenced, f"Нужна бессылочная категория для {p}")
    assignment = m.rows("SELECT c, ctx_type FROM assignment WHERE p=?", p)
    require(len(assignment) == 1, f"Нужно одно назначение {p}")
    owner, context = assignment[0]
    types = {OWNER: owner, CONTEXT: context, VALUE: m.attr(p, "С.Тип")}
    groups = {r: {} for r in types}
    attrs = {col.attribute: col for col in structure.columns}
    used = m.rows("SELECT x FROM fact WHERE p IN (?,?) AND ctx=?", ROLE, PART, p)
    require(all(a in attrs for (a,) in used), f"Чужой атрибут в описании {p}")
    for a, col in attrs.items():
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
            require(len(group) == 1 and group[None].value_type == t,
                    f"Неверный тип в роли «{role}» у {p}")
        else:
            target = describe(m, t)
            expected = {col.attribute: col.value_type for col in target.columns}
            actual = {part: col.value_type for part, col in group.items()}
            require(not target.referenced and actual == expected,
                    f"Состав роли «{role}» не соответствует категории {t}")
    return source, groups


def project(m, p, owner, context=None):
    """При свободном контексте возвращаем пары (контекст, значение)."""
    source, groups = layout(m, p)
    conditions, args = [], []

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
    free = groups[CONTEXT]
    if context is not None:
        require(free, f"У {p} пустой контекст")
        free = bind(CONTEXT, context)
    result = groups[VALUE]
    columns = ", ".join(quote(col.name) for col in (*free.values(), *result.values()))
    table = m.read(source, "Таблица", "У1")
    require(table, f"Не задана таблица для {source}")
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
