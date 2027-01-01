"""Опыт 58. Общий справочник. Запуск — python shared_people.py.

Действующая база и пробные установки — разные базы SQLite в памяти.
Сохраняем редакции состава модулей. Сами определения в опыте не меняются.
"""

from contextlib import closing, contextmanager

import _module_paths
from lunch import (ANNA, BORIS, VERA, TODAY, TOMORROW, DAYS, PEOPLE, NAME, HOTEL,
                   KITCHEN, RULES, LUNCH, BY_REQUEST, INCLUDED, add_rule, installation,
                   recipients, register)
from projections import EMPTY, ROLE, PART, add_projections, plan, project, projection, record
from self_description import Model, require
from storage import add_storage, attribute, create_table, create_tables, describe, members


FOOD, PERSONS, LODGING = "Питание", "Лица", "Гостиница"
FULL_NAME, TABLE_NO = "ФИО", "Номер стола"
MODULES, EDITIONS = "Модули", "Редакции состава"
SUPPLIER = "Модуль описания"
PREVIOUS, AUTHOR, MOMENT = "Предыдущая редакция", "Автор редакции", "Время редакции"
V1, V2, V3 = "Р1", "Р2", "Р3"
SHARED = (PEOPLE, NAME, FULL_NAME)


def descriptions(source):
    """Ссылки на пять описаний отношения из № 56."""
    t = source.table
    return (t, t + ".День", t + ".Человек", "Ключ " + t, source.prop)


def owners(m, edition):
    require(m.fits(edition, EDITIONS), f"Нет редакции {edition}")
    return dict(m.rows("SELECT x, v FROM fact WHERE p=? AND ctx=?", SUPPLIER, edition))


def save_edition(m, edition, previous, changes, author, moment):
    """В составе транзакции записываем новый срез, сохраняя прежний."""
    items = owners(m, previous) if previous else {}
    items.update(changes)
    m.register(edition, EDITIONS)
    m.field(edition, AUTHOR, author)
    m.field(edition, MOMENT, moment)
    if previous:
        m.put(edition, PREVIOUS, previous)
    for item, module in items.items():
        m.put(item, SUPPLIER, module, edition)


@contextmanager
def cafe():
    """До обновления все прикладные описания поставляет «Питание»."""
    with installation(KITCHEN, people=((BORIS, "Борис"), (VERA, "Вера"))) as m:
        with m.change():
            m.category(MODULES)
            m.category(EDITIONS)
            for a in (AUTHOR, MOMENT):
                attribute(m, EDITIONS, a, a, "Строки")
            m.prop(PREVIOUS, PREVIOUS, EDITIONS)
            m.assign(EDITIONS, PREVIOUS)
            m.prop(SUPPLIER, SUPPLIER, MODULES)
            for c in ("Категории", "Атрибуты", "Свойства"):
                m.assign(c, SUPPLIER, EDITIONS)

            m.prop(FULL_NAME, FULL_NAME, "Строки")
            m.assign(PEOPLE, FULL_NAME)
            m.prop(TABLE_NO, TABLE_NO, "Целые")
            m.assign(PEOPLE, TABLE_NO, DAYS)
            m.register(FOOD, MODULES)
            items = (*SHARED, TABLE_NO, *descriptions(KITCHEN), RULES, LUNCH)
            save_edition(m, V1, None, dict.fromkeys(items, FOOD), "Разработчик А", "2026-03-01 10:00")

        # Ни значения свойств, ни настройки кухни не входят в перечень поставщика.
        with m.change():
            m.put(BORIS, FULL_NAME, "Белов Борис Иванович")
            m.put(VERA, FULL_NAME, "Орлова Вера Сергеевна")
            m.put(BORIS, TABLE_NO, 7, TODAY)
            m.put(BORIS, TABLE_NO, 3, TOMORROW)
        add_rule(m, BY_REQUEST, KITCHEN.prop)
        register(m, KITCHEN, TODAY, BORIS, VERA)
        register(m, KITCHEN, TOMORROW, BORIS)
        yield m


@contextmanager
def assemble(source, edition, *modules):
    """Проверяем выбранные описания в чистой базе без данных заказчика.

    Для этого примера перечислены все виды записей, входящие в определение.
    Системные категории, дни и установка У1 доступны всем модулям.
    """
    catalog = owners(source, edition)
    require(set(modules) <= set(catalog.values()), "Модуль отсутствует в этой редакции")
    chosen = {x for x, module in catalog.items() if module in modules}

    def check_link(item, target):
        if target in catalog and target not in chosen:
            raise ValueError(f"Для «{item}» требуется «{target}» из модуля «{catalog[target]}»")

    m = Model()
    with closing(m.db):
        add_storage(m)
        add_projections(m)
        with m.change():
            m.register("У1", "Установки")
            m.category(DAYS)
            m.put(DAYS, "Таблица", DAYS, "У1")
            for x in sorted(chosen):
                issuer, = source.rows("SELECT issuer FROM ref WHERE id=?", x)[0]
                require(issuer in ("Категории", "Атрибуты", "Свойства"), f"Не описание: {x}")
                m.register(x, issuer)
            for x in sorted(chosen):
                for a, v in source.rows("SELECT a, v FROM field WHERE x=?", x):
                    if source.attr(a, "А.Тип") == "Категории":
                        check_link(x, v)
                    m.field(x, a, v)
                for (c,) in source.rows("SELECT c FROM extra WHERE x=?", x):
                    if c in chosen or c in ("Бессылочные категории", "Ключи", "Проекции"):
                        m.include(x, c)
                for c, ctx in source.rows("SELECT c, ctx_type FROM assignment WHERE p=?", x):
                    check_link(x, c)
                    check_link(x, ctx)
                    m.assign(c, x, ctx)
                for a, p, v in source.rows("SELECT x, p, v FROM fact WHERE ctx=? AND p IN (?, ?)",
                                           x, ROLE, PART):
                    m.put(a, p, v, x)
                if source.fits(x, "Категории"):
                    table = source.read(x, "Таблица", "У1")
                    if table is not None:
                        m.put(x, "Таблица", table, "У1")

        tables = {c: t for c in members(m, "Категории")
                  if (t := m.read(c, "Таблица", "У1")) is not None}
        for c in tables:
            require(describe(m, c) == describe(source, c), f"Изменился состав категории «{c}»")
        for p in members(m, "Проекции"):
            require(plan(m, p) == plan(source, p), f"Изменилось описание проекции «{p}»")
        create_tables(m, tables)
        yield m


def extract(m, move=SHARED):
    """Меняем состав в одной транзакции. Таблицы действующей базы не перестраиваем."""
    with m.change():
        current = owners(m, V1)
        require(all(current.get(x) == FOOD for x in move), "Нужны описания из «Питания»")
        m.register(PERSONS, MODULES)
        save_edition(m, V2, V1, dict.fromkeys(move, PERSONS), "Разработчик Б", "2026-04-10 09:00")
        m.validate()  # Ссылки внутри полной базы могут быть верны и при неполном переносе.
        with assemble(m, V2, PERSONS) as separate:
            require(separate.fits(PEOPLE, "Категории") and separate.fits(FULL_NAME, "Свойства")
                    and separate.attr(FULL_NAME, "С.Тип") == "Строки"
                    and separate.rows("SELECT ctx_type FROM assignment WHERE c=? AND p=?",
                                      PEOPLE, FULL_NAME) == [(EMPTY,)],
                    "В общей части нужно свойство «ФИО» физического лица без контекста")
        with assemble(m, V2, PERSONS, FOOD) as combined:
            require(combined.fits(KITCHEN.prop, "Проекции"), "Нет проекции заявок")


def attach_hotel(m):
    """Добавляем только отношение проживаний и его проекцию."""
    with m.change():
        catalog = owners(m, V2)
        require(all(catalog[x] == PERSONS for x in SHARED), "Нужен общий справочник")
        m.register(LODGING, MODULES)
        t = HOTEL.table
        record(m, t, t + ".", {"День": DAYS, "Человек": PEOPLE})
        projection(m, HOTEL.prop, t, t + ".День", t + ".Человек")
        m.put(t, "Таблица", t, "У1")
        tables = {c: m.read(c, "Таблица", "У1") for c in (DAYS, PEOPLE, t)}
        m.db.execute(create_table(t, describe(m, t), tables))
        save_edition(m, V3, V2, dict.fromkeys(descriptions(HOTEL), LODGING),
                     "Разработчик Б", "2026-05-15 12:00")
        with assemble(m, V3, PERSONS, LODGING) as hotel:
            require(not hotel.fits(KITCHEN.table, "Категории"), "Гостиница получила заявки кухни")


def new_person(m, person, name, full_name):
    """Заполняем описание значения и построенную по нему таблицу, как в № 20."""
    with m.change():
        m.register(person, PEOPLE)
        m.field(person, NAME, name)
        m.put(person, FULL_NAME, full_name)
        m.db.execute('INSERT INTO "Физические лица" (Ссылка, Имя) VALUES (?, ?)', (person, name))


def settle(m):
    new_person(m, ANNA, "Анна", "Лукина Анна Петровна")
    register(m, HOTEL, TODAY, ANNA, BORIS)
    add_rule(m, INCLUDED, KITCHEN.prop, HOTEL.prop)


def report(m, edition):
    print(edition, "—", m.attr(edition, MOMENT), "·", m.attr(edition, AUTHOR))
    print("  Справочник поставляет", m.read(PEOPLE, SUPPLIER, edition))
    print(" ", BORIS, m.read(BORIS, FULL_NAME), "— стол", m.read(BORIS, TABLE_NO, TODAY))
    print("  ФИО —", m.read(FULL_NAME, SUPPLIER, edition),
          "· Номер стола —", m.read(TABLE_NO, SUPPLIER, edition))
    print("  По заявкам —", ", ".join(recipients(m, TODAY, BY_REQUEST)))


def main():
    with cafe() as m:
        report(m, V1)
        try:
            extract(m, (PEOPLE,))
        except ValueError as error:
            print("Проба переноса одной категории.", error)
        print("Редакции после отказа —", ", ".join(members(m, EDITIONS)))
        extract(m)
        report(m, V2)
        attach_hotel(m)
        settle(m)
        report(m, V3)
        print("  Проживают —", ", ".join(project(m, HOTEL.prop, TODAY)))
        print("  Обед включён —", ", ".join(recipients(m, TODAY, INCLUDED)))
        try:
            with assemble(m, V3, LODGING):
                pass
        except ValueError as error:
            print("Гостиница без общей части.", error)
        with assemble(m, V3, PERSONS, LODGING) as hotel:
            print("В отдельной гостинице людей —", len(members(hotel, PEOPLE)))
            print("Есть описание заявок —", "да" if hotel.fits(KITCHEN.table, "Категории") else "нет")


if __name__ == "__main__":
    main()
