"""Опыт 57. Кто обедает в детском лагере? Запуск — python camp_lunch.py.

У «Питания» остаётся прежняя функция recipients из опыта 56.
В SQLite две проекции связывает представление. База создаётся в памяти.
"""

import _module_paths
from lunch import (ANNA, BORIS, VERA, SAMPLE_PEOPLE, DAYS, PEOPLE, NAME, TODAY,
                   TOMORROW, KITCHEN, INCLUDED, BY_REQUEST, add_rule, installation,
                   recipients, register)
from projections import CONTEXT, OWNER, VALUE, plan, project, projection, record
from self_description import require
from storage import attribute, create_table, describe, members, quote


GLEB = "Ф4"
PEOPLE_IN_EXAMPLE = SAMPLE_PEOPLE + ((GLEB, "Глеб"),)
SHIFTS = "Смены"
S1, S2 = "С1", "С2"
CALENDAR = "Календарь смен"
ROSTER = "Состав смен"
SHIFT_DAYS = "Дни смены"
PARTICIPANTS = "Участники смены"


def add_camp(m):
    """Исходные описания лагеря. Обе проекции принадлежат смене."""
    with m.change():
        m.category(SHIFTS)
        for shift in (S1, S2):
            m.register(shift, SHIFTS)
        record(m, CALENDAR, "К.", {"Смена": SHIFTS, "День": DAYS})
        record(m, ROSTER, "С.", {"Смена": SHIFTS, "Человек": PEOPLE})
        projection(m, SHIFT_DAYS, CALENDAR, "К.Смена", "К.День")
        projection(m, PARTICIPANTS, ROSTER, "С.Смена", "С.Человек")

        # Таблицы дней и людей уже есть в общей базе.
        for c in (SHIFTS, CALENDAR, ROSTER):
            m.put(c, "Таблица", c, "У1")
        tables = {c: m.read(c, "Таблица", "У1")
                  for c in (DAYS, PEOPLE, SHIFTS, CALENDAR, ROSTER)}
        for c in (SHIFTS, CALENDAR, ROSTER):
            m.db.execute(create_table(c, describe(m, c), tables))
        m.db.executemany('INSERT INTO "Смены" (Ссылка) VALUES (?)',
                         [(x,) for x in members(m, SHIFTS)])


# Дополнение. У новой проекции два атрибута со ссылками на исходные свойства.
ON_DAY = "Смены дня"
AT_LUNCH = "Смены на обеде"
DAILY = "Участники на день"
PAIRS = "Участия по дням"
COMPOSED = "Композиции двух проекций"
FIRST, SECOND = "Первое свойство", "Второе свойство"


def columns(m, prop):
    """Только простые проекции на всю категорию, без отбора и контекста."""
    p = plan(m, prop)
    groups = p.groups
    require(p.source == p.base and not groups[CONTEXT]
            and all(set(groups[r]) == {None} for r in (OWNER, VALUE)),
            f"Нужна простая проекция без контекста и отбора: {prop}")
    owner, value = groups[OWNER][None], groups[VALUE][None]
    require(p.owners == (owner.value_type,), f"Уточните владельца «{prop}»")
    table = m.read(p.base, "Таблица", "У1")
    require(table, f"Нет размещения для «{prop}»")
    return quote(table), owner, value


def create_view(m, prop):
    """Имена таблиц и колонок берём из описаний трёх проекций."""
    left, a, b = columns(m, m.attr(prop, FIRST))
    right, c, d = columns(m, m.attr(prop, SECOND))
    view, x, y = columns(m, prop)
    require(b.value_type == c.value_type, "Результат первого обращения не подходит второму")
    require((a.value_type, d.value_type) == (x.value_type, y.value_type),
            "Проверьте владельца и результат новой проекции")
    m.db.execute(f"""
        CREATE VIEW {view} AS
        SELECT DISTINCT l.{quote(a.name)} AS {quote(x.name)},
                        r.{quote(d.name)} AS {quote(y.name)}
        FROM {left} AS l JOIN {right} AS r ON l.{quote(b.name)} = r.{quote(c.name)}
    """)
    # SQLite разрешает создать представление даже при отсутствии исходной таблицы.
    m.db.execute(f"SELECT * FROM {view} LIMIT 0")


def add_meal_calendar(m):
    """Для заезда после обеда храним только исключения из календаря смен."""
    with m.change():
        record(m, "Без обеда", "Б.", {"Смена": SHIFTS, "День": DAYS})
        m.put("Без обеда", "Таблица", "Без обеда", "У1")
        # Исключение относится к существующей паре, поэтому ключ внешний и составной.
        m.db.execute("""
            CREATE TABLE "Без обеда" (
                Смена TEXT NOT NULL, День TEXT NOT NULL, PRIMARY KEY (Смена, День),
                FOREIGN KEY (Смена, День) REFERENCES "Календарь смен" (Смена, День)
                    ON DELETE CASCADE
            ) WITHOUT ROWID
        """)
        record(m, "Календарь обедов", "О.", {"Смена": SHIFTS, "День": DAYS})
        projection(m, AT_LUNCH, "Календарь обедов", "О.День", "О.Смена")
        m.put("Календарь обедов", "Таблица", "Календарь обедов", "У1")
        m.db.execute("""
            CREATE VIEW "Календарь обедов" AS
            SELECT Смена, День FROM "Календарь смен"
            EXCEPT
            SELECT Смена, День FROM "Без обеда"
        """)


def add_daily(m, *, first=ON_DAY, second=PARTICIPANTS):
    """Дописываем обратную проекцию и описание двух последовательных обращений."""
    with m.change():
        _, shift, day = columns(m, SHIFT_DAYS)
        projection(m, ON_DAY, m.attr(SHIFT_DAYS, "Пр.Источник"), day.attribute, shift.attribute)

        record(m, PAIRS, "УД.", {"День": DAYS, "Человек": PEOPLE})
        projection(m, DAILY, PAIRS, "УД.День", "УД.Человек")
        m.put(PAIRS, "Таблица", PAIRS, "У1")
        m.category(COMPOSED)
        for a in (FIRST, SECOND):
            attribute(m, COMPOSED, a, a, "Проекции")
        m.include(DAILY, COMPOSED)
        m.field(DAILY, FIRST, first)
        m.field(DAILY, SECOND, second)
        create_view(m, DAILY)


def by_shifts(m, day, first=ON_DAY):
    """Проверка без обращения к «Участникам на день»."""
    people = set()
    for shift in project(m, first, day):
        people.update(project(m, PARTICIPANTS, shift))
    return sorted(people)


def fill(m):
    with m.db:
        m.db.executemany('INSERT INTO "Календарь смен" (Смена, День) VALUES (?, ?)',
                         [(S1, TODAY), (S2, TODAY), (S2, TOMORROW)])
        m.db.executemany('INSERT INTO "Состав смен" (Смена, Человек) VALUES (?, ?)',
                         [(S1, ANNA), (S1, BORIS), (S2, BORIS), (S2, VERA)])
    register(m, KITCHEN, TODAY, BORIS, GLEB)


def show(m, day):
    print(f"{day}. Смены —", ", ".join(project(m, ON_DAY, day)) or "нет")
    if m.attr(DAILY, FIRST) == AT_LUNCH:
        print("  Из них обедают —", ", ".join(project(m, AT_LUNCH, day)) or "нет")
    for rule in (BY_REQUEST, INCLUDED):
        people = recipients(m, day, rule)
        names = ", ".join(m.attr(x, NAME) for x in people)
        print(f"  {rule} — {names or 'никого'}. Порций: {len(people)}")


def main():
    with installation(KITCHEN, people=PEOPLE_IN_EXAMPLE) as m:
        add_camp(m)
        add_rule(m, BY_REQUEST, KITCHEN.prop)
        try:
            add_rule(m, INCLUDED, KITCHEN.prop, PARTICIPANTS)
        except ValueError as error:
            print("Отказ при прямом подключении.", error)
        fill(m)
        add_daily(m)
        add_rule(m, INCLUDED, KITCHEN.prop, DAILY)
        for day in (TODAY, TOMORROW):
            show(m, day)
        print("Начало второй смены перенесли на Д2")
        with m.db:
            m.db.execute('DELETE FROM "Календарь смен" WHERE Смена=? AND День=?', (S2, TODAY))
        for day in (TODAY, TOMORROW):
            show(m, day)

    print("Другой вариант. Вторая смена заезжает в Д1 после обеда")
    with installation(KITCHEN, people=PEOPLE_IN_EXAMPLE) as m:
        add_camp(m)
        fill(m)
        add_meal_calendar(m)
        add_daily(m, first=AT_LUNCH)
        add_rule(m, BY_REQUEST, KITCHEN.prop)
        add_rule(m, INCLUDED, KITCHEN.prop, DAILY)
        with m.db:
            m.db.execute('INSERT INTO "Без обеда" (Смена, День) VALUES (?, ?)', (S2, TODAY))
        for day in (TODAY, TOMORROW):
            show(m, day)


if __name__ == "__main__":
    main()
