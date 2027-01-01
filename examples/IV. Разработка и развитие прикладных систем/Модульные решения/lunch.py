"""Опыт 56. Сколько обедов приготовить? Запуск — python lunch.py.

Описания, таблицы и проекции — из опытов 19–21. У каждой поставки своя
база SQLite в памяти. Правило задаём перечнем свойств дня.
"""

from contextlib import closing, contextmanager
from dataclasses import dataclass

import _module_paths
from projections import EMPTY, add_projections, project, projection, record
from self_description import Model, require
from storage import add_storage, attribute, create_tables, members, quote


PEOPLE = "Физические лица"
DAYS = "Дни"
NAME = "Ф.Имя"
ANNA, BORIS, VERA = "Ф1", "Ф2", "Ф3"
SAMPLE_PEOPLE = ((ANNA, "Анна"), (BORIS, "Борис"), (VERA, "Вера"))
TODAY, TOMORROW = "Д1", "Д2"


@dataclass(frozen=True)
class Source:
    table: str
    prop: str


HOTEL = Source("Проживания", "Проживают")
KITCHEN = Source("Заявки", "Подали заявку")
LUNCH = "Получат обед"
RULES = "Правила питания"
BY_REQUEST = "По заявкам"
INCLUDED = "Обед включён"


@contextmanager
def installation(*sources, people=SAMPLE_PEOPLE):
    """Каждый источник добавляет одно отношение и одну проекцию."""
    m = Model()
    with closing(m.db):
        add_storage(m)
        add_projections(m)
        with m.change():
            m.register("У1", "Установки")
            m.category(DAYS)
            for day in (TODAY, TOMORROW):
                m.register(day, DAYS)
            m.category(PEOPLE)
            attribute(m, PEOPLE, NAME, "Имя", "Строки")
            for person, name in people:
                m.register(person, PEOPLE)
                m.field(person, NAME, name)
            for table in (DAYS, PEOPLE):
                m.put(table, "Таблица", table, "У1")

        for source in sources:
            with m.change():
                table = source.table
                prefix = table + "."
                record(m, table, prefix, {"День": DAYS, "Человек": PEOPLE})
                projection(m, source.prop, table, prefix + "День", prefix + "Человек")
                m.put(table, "Таблица", table, "У1")

        if KITCHEN in sources:
            with m.change():
                m.category(RULES)
                m.prop(LUNCH, LUNCH, PEOPLE)
                m.assign(DAYS, LUNCH, RULES)

        create_tables(m, {c: t for c in members(m, "Категории")
                          if (t := m.read(c, "Таблица", "У1")) is not None})
        yield m


def add_rule(m, rule, *properties):
    """Состав категории — ссылки на проекции. Проверяем до ввода заявок."""
    require(properties, f"Для правила «{rule}» не указаны свойства")
    with m.change():
        require(m.fits(LUNCH, "Свойства"), f"Нет свойства «{LUNCH}»")
        m.category(rule)
        m.include(rule, RULES)
        for prop in properties:
            require(m.fits(prop, "Проекции"), f"Для правила «{rule}» нет проекции «{prop}»")
            contexts = m.rows("SELECT ctx_type FROM assignment WHERE c=? AND p=?", DAYS, prop)
            require(contexts == [(EMPTY,)] and m.attr(prop, "С.Тип") == m.attr(LUNCH, "С.Тип"),
                    f"«{prop}» должно возвращать людей по дню без дополнительных условий")
            m.include(prop, rule)


def recipients(m, day, rule):
    m.check_context(day, LUNCH, rule)
    properties = members(m, rule)
    require(properties, f"Для правила «{rule}» не указаны свойства")
    people = set()
    for prop in properties:
        people.update(project(m, prop, day))
    return sorted(people)


def register(m, source, day, *people):
    with m.db:
        m.db.executemany(f"INSERT INTO {quote(source.table)} (День, Человек) VALUES (?, ?)",
                         [(day, person) for person in people])


def cancel(m, source, day, person):
    with m.db:
        m.db.execute(f"DELETE FROM {quote(source.table)} WHERE День=? AND Человек=?",
                     (day, person))


def show(m, rule):
    people = recipients(m, TODAY, rule)
    names = ", ".join(m.attr(x, NAME) for x in people)
    print(f"  {rule} — {names or 'никого'}. Порций: {len(people)}")


def main():
    print("Только «Гостиница»")
    with installation(HOTEL) as m:
        register(m, HOTEL, TODAY, ANNA, BORIS)
        guests = project(m, HOTEL.prop, TODAY)
        print("  Проживают", ", ".join(m.attr(x, NAME) for x in guests))

    print("Только «Питание»")
    with installation(KITCHEN) as m:
        add_rule(m, BY_REQUEST, KITCHEN.prop)
        try:
            add_rule(m, INCLUDED, KITCHEN.prop, HOTEL.prop)
        except ValueError as error:
            print("  Отказ при настройке.", error)
        register(m, KITCHEN, TODAY, BORIS, VERA)
        show(m, BY_REQUEST)

    print("Оба модуля. Проживающих пока нет")
    with installation(HOTEL, KITCHEN) as m:
        add_rule(m, BY_REQUEST, KITCHEN.prop)
        add_rule(m, INCLUDED, KITCHEN.prop, HOTEL.prop)
        register(m, KITCHEN, TODAY, BORIS, VERA)
        show(m, INCLUDED)
        register(m, HOTEL, TODAY, ANNA, BORIS)
        print("Заселились Анна и Борис")
        show(m, BY_REQUEST)
        show(m, INCLUDED)
        for source, event in [(KITCHEN, "Борис отменил заявку"),
                              (HOTEL, "Отменили и проживание Бориса")]:
            cancel(m, source, TODAY, BORIS)
            print(event)
            show(m, BY_REQUEST)
            show(m, INCLUDED)


if __name__ == "__main__":
    main()
