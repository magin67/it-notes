"""Опыт 65. Запуск — python module_update.py.

У каждого клиента своя работающая база из № 64. Редакции состава и версии
модулей записываем в ней средствами МКС. Поддержаны конкретные переходы.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import sqlite3

import _module_paths
import camp_lunch as camp
import kitchen_orders as k
import module_delivery as d
from lunch import BORIS, DAYS, PEOPLE, TODAY, KITCHEN
from module_boundary import Reading, dependencies, links
from projections import plan as projection_plan, projection, record as relation
from self_description import require
from shared_people import (AUTHOR, EDITIONS, FOOD, FULL_NAME, LODGING, MODULES, MOMENT,
                           PERSONS, PREVIOUS, SUPPLIER, TABLE_NO, owners, save_edition)
from storage import attribute, describe, members


VERSIONS, VERSION = "Версии модулей", "Версия в редакции"
PREDECESSOR, VENDOR = "Предыдущая версия", "Модуль версии"
CAPTION, DECISION = "Подпись поставщика", "Решение по подписи"
LIST, MENU = "Как получаем список", "Как выбираем обед"
FIRST = "Установка 1"

SHORT, ROOM = "Имя для талона", "Комната гостя"
COMMENT, MEETING = "Комментарий к назначению", "Место сбора смены"
NEW_LABEL, OWN_LABEL = "Обеденный стол", "Стол отряда"
LOG, CHANNEL = "Регистрация заявок", "Источник заявки"
LOG_ITEMS = (LOG, "Ключ " + LOG, "РЗ.День", "РЗ.Человек", "РЗ.Источник", CHANNEL)


@dataclass(frozen=True)
class Release:
    module: str
    ref: str
    parent: str
    # Новое строковое свойство и его владелец. У «Питания» отдельная программа.
    prop: str = ""
    owner: str = ""
    context: str = "Пустой контекст"


# Ссылки версий сравниваем на равенство. По номеру преемственность не определяем.
START = {PERSONS: "Л1", FOOD: "П1", LODGING: "Г1", k.MEDICINE: "М1", d.CAMP: "ДЛ1"}
PEOPLE2 = Release(PERSONS, "Л2", "Л1", SHORT, PEOPLE)
FOOD2 = Release(FOOD, "П2", "П1")
HOTEL2 = Release(LODGING, "Г2", "Г1", ROOM, PEOPLE, DAYS)
MED2 = Release(k.MEDICINE, "М2", "М1", COMMENT, k.ORDERS)
CAMP2 = Release(d.CAMP, "ДЛ2", "ДЛ1", MEETING, camp.SHIFTS)
RELEASES = (FOOD2, HOTEL2, MED2, PEOPLE2, CAMP2)


def add_version(m, module, version, parent=None):
    m.register(version, VERSIONS)
    m.put(version, VENDOR, module)
    if parent:
        m.put(version, PREDECESSOR, parent)


def record(m, edition, previous, items, versions, methods, author, moment):
    save_edition(m, edition, previous, items, author, moment)
    for module, version in versions.items():
        require(m.read(version, VENDOR) == module, f"Чужая версия «{version}»")
        m.put(module, VERSION, version, edition)
    m.put(edition, LIST, methods[0])
    m.put(edition, MENU, methods[1])


def remember(m, source, plan):
    """Фиксируем поставку один раз, ещё до правок клиента. Состав как в № 58."""
    initial = {x: a for x, a in owners(source, d.CATALOG).items() if a in plan.modules}
    with m.change():
        for c in (MODULES, EDITIONS, VERSIONS, d.METHODS):
            m.category(c)
        for a in (AUTHOR, MOMENT):
            attribute(m, EDITIONS, a, a, "Строки")
        k.properties(m, EDITIONS, [(PREVIOUS, EDITIONS), (LIST, d.METHODS),
                                   (MENU, d.METHODS), (DECISION, "Строки")])
        k.properties(m, MODULES, [(VERSION, VERSIONS, EDITIONS)])
        k.properties(m, VERSIONS, [(VENDOR, MODULES), (PREDECESSOR, VERSIONS)])
        k.properties(m, "Свойства", [(CAPTION, "Строки", VERSIONS)])
        m.prop(SUPPLIER, SUPPLIER, MODULES)
        for c in ("Категории", "Атрибуты", "Свойства"):
            m.assign(c, SUPPLIER, EDITIONS)
        for a in plan.modules:
            m.register(a, MODULES)
            add_version(m, a, START[a])
        m.put(TABLE_NO, CAPTION, m.attr(TABLE_NO, "С.Имя"), START[FOOD])
        methods = plan.who, plan.what
        for x in methods:
            m.register(x, d.METHODS)
        record(m, FIRST, None, initial, {a: START[a] for a in plan.modules}, methods,
               "Установщик", "2026-07-02 09:00")


def current(m):
    previous = {x for x, in m.rows("SELECT v FROM fact WHERE p=?", PREVIOUS)}
    last = set(members(m, EDITIONS)) - previous
    require(len(last) == 1, "Нужна одна действующая редакция")
    return last.pop()


def versions(m, edition=None):
    return dict(m.rows(
        "SELECT x, v FROM fact WHERE p=? AND ctx=? ORDER BY x", VERSION, edition or current(m)))


def methods(m, edition):
    return m.read(edition, LIST), m.read(edition, MENU)


# Местные описания, значения и программа печати. В поставку они не входят.
FORMS, FORM = "Местные бланки", "Талон клиента"
EXTRA, COPY = "Добавить в талон", "Копия выданного талона"
CUSTOM = {d.CAFE: ("Окно выдачи", "Б"), d.HOUSE: ("Зал", "Летний"),
          d.SPA: ("Корпус", "Северный"), d.CHILDREN: ("Отряд", "Сокол")}


def local_ticket(m, person, day):
    prop = m.read(FORM, EXTRA)
    return (f"{m.read(person, FULL_NAME)} · {m.attr(TABLE_NO, 'С.Имя')} "
            f"{m.read(person, TABLE_NO, day)} · {m.attr(prop, 'С.Имя')} {m.read(person, prop, day)}")


def set_caption(m, text):
    m.db.execute("UPDATE field SET v=? WHERE x=? AND a='С.Имя'", (text, TABLE_NO))


@contextmanager
def client(source, name):
    spec = d.request(source, name, d.EXAMPLES[name])
    with d.build(source, spec) as (plan, m):
        remember(m, source, plan)
        d.sample(m)
        k.accept(m, k.prepare(m, TODAY))
        label, value = CUSTOM[name]
        prop = "Местное." + label
        with m.change():
            m.category(FORMS)
            m.register(FORM, FORMS)
            k.properties(m, FORMS, [(EXTRA, "Свойства")])
            k.properties(m, PEOPLE, [(COPY, "Строки", DAYS)])
            m.prop(prop, label, "Строки")
            m.assign(PEOPLE, prop, DAYS)
            m.put(FORM, EXTRA, prop)
            m.put(BORIS, prop, value, TODAY)
            m.put(BORIS, TABLE_NO, 7, TODAY)
            if name == d.CHILDREN:
                set_caption(m, OWN_LABEL)
            m.put(BORIS, COPY, local_ticket(m, BORIS, TODAY), TODAY)
        yield m


def standard_ticket(m, person, day):
    """Новый бланк из П2. У клиента остаётся и собственный бланк."""
    require(versions(m)[FOOD] == FOOD2.ref, "Нужна версия П2")
    name = m.read(person, SHORT) or m.read(person, FULL_NAME)
    return f"{name} · {m.attr(TABLE_NO, 'С.Имя')} {m.read(person, TABLE_NO, day)}"


def select(m, releases):
    """Из доступных переходов выбираем только относящиеся к этой установке."""
    installed = versions(m)
    pending = {}
    for r in releases:
        if r.module not in installed:
            continue
        old = installed[r.module]
        if old != r.ref:
            require(old == r.parent, f"Для «{r.ref}» нужна «{r.parent}», установлена «{old}»")
        require(r in RELEASES, f"Неизвестный переход «{r.ref}»")
        if old != r.ref:
            require(r.module not in pending, f"Два перехода для «{r.module}»")
            pending[r.module] = r

    # П2 читает новое свойство из Л2. Проверяем будущий состав целиком.
    target = installed | {a: r.ref for a, r in pending.items()}
    if target[FOOD] == FOOD2.ref:
        require(target[PERSONS] == PEOPLE2.ref, f"Для П2 нужно свойство «{SHORT}» из Л2")
    return pending


def merge(base, local, incoming):
    """Результат сравнения одного атрибута. None — нужны указания клиента."""
    if local == base:
        return incoming
    if incoming == base or local == incoming:
        return local
    return None


class Conflict(ValueError):
    def __init__(self, edition, base, local, incoming):
        self.choice = (edition, base, local, incoming)
        super().__init__(f"Было «{base}», у клиента «{local}», предлагается «{incoming}»")


def extend_requests(m):
    """К одной таблице обращаемся через две категории с разным составом атрибутов."""
    relation(m, LOG, "РЗ.", {"День": DAYS, "Человек": PEOPLE, "Источник": "Строки"},
             keys=("День", "Человек"))
    m.put(LOG, "Таблица", LOG, "У1")
    projection(m, CHANNEL, LOG, "РЗ.Человек", "РЗ.Источник", "РЗ.День")
    m.include(CHANNEL, "Однозначные проекции")

    # При переименовании SQLite может переписать SQL чужого представления.
    schema = "SELECT name, sql FROM sqlite_schema WHERE sql IS NOT NULL AND name <> ?"
    before = set(m.rows(schema, KITCHEN.table))
    sql = Path(__file__).with_suffix(".sql").read_text(encoding="utf8")
    statement = ""
    for line in sql.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            m.db.execute(statement)
            statement = ""
    require(not statement.strip(), "Незавершённая команда SQL")
    require(before <= set(m.rows(schema, KITCHEN.table)), "Изменилось чужое описание SQLite")


def migrate_food(m, previous, keep):
    base = m.read(TABLE_NO, CAPTION, FOOD2.parent)
    require(base is not None, "Не сохранена исходная подпись")
    local = m.attr(TABLE_NO, "С.Имя")
    label = merge(base, local, NEW_LABEL)
    if label is None:
        conflict = Conflict(previous, base, local, NEW_LABEL)
        if keep != conflict.choice:
            raise conflict
        label = local

    Reading(TABLE_NO, "Целые", DAYS).check(m, PEOPLE)
    require(owners(m, previous).get(TABLE_NO) == FOOD, "Изменился поставщик номера стола")
    require(m.read(KITCHEN.table, "Таблица", "У1") == KITCHEN.table,
            "Изменилось размещение заявок")
    extend_requests(m)
    set_caption(m, label)
    # Сохраняем исходник следующего сравнения, даже если клиент оставил свою подпись.
    m.put(TABLE_NO, CAPTION, NEW_LABEL, FOOD2.ref)
    return label


def check_target(m, edition):
    modules = versions(m, edition)
    catalog = owners(m, edition)
    require(set(catalog.values()) == set(modules), "Не совпадают поставщики и состав установки")
    dependencies(catalog, links(m))
    for prop in members(m, "Проекции"):
        projection_plan(m, prop)
    if modules[FOOD] == FOOD2.ref:
        require(catalog.get(SHORT) == PERSONS, "Нет поставщика имени для талона")
        Reading(SHORT, "Строки").check(m, PEOPLE)
        structure = describe(m, KITCHEN.table)
        require(structure.keys == (("Заявки.День", "Заявки.Человек"),), "Изменён ключ заявки")
        require(m.rows('SELECT 1 FROM "Регистрация заявок" WHERE Источник IS NULL') == [],
                "Не заполнен источник")
    require(not m.rows("PRAGMA foreign_key_check"), "Нарушены ссылки")


def update(m, releases=RELEASES, *, keep=None, author="Установщик", moment="2026-08-10 09:00"):
    """Одна транзакция на одну базу. После ошибки остаётся прежняя редакция."""
    require(not m.db.in_transaction, "Завершите предыдущую транзакцию")
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        previous = current(m)
        pending = select(m, releases)
        if not pending:
            return previous

        target = versions(m, previous)
        prior = set(m.rows("SELECT * FROM fact"))
        requests = set(m.rows('SELECT День, Человек FROM "Заявки"'))
        meals = {day: k.demand(m, day) for day in members(m, DAYS)}
        items = {}
        for module, r in pending.items():
            add_version(m, module, r.ref, r.parent)
            target[module] = r.ref
            if r.prop:
                require(not m.rows("SELECT 1 FROM ref WHERE id=?", r.prop),
                        f"Ссылка «{r.prop}» уже занята")
                m.prop(r.prop, r.prop, "Строки")
                m.assign(r.owner, r.prop, r.context)
                items[r.prop] = module

        if FOOD in pending:
            label = migrate_food(m, previous, keep)
            items.update(dict.fromkeys(LOG_ITEMS, FOOD))

        edition = f"Установка {len(members(m, EDITIONS)) + 1}"
        record(m, edition, previous, items, target, methods(m, previous), author, moment)
        if FOOD in pending and label != NEW_LABEL:
            m.put(edition, DECISION, f"Оставить «{label}»")
        check_target(m, edition)
        require(prior <= set(m.rows("SELECT * FROM fact")), "Изменены прежние значения")
        require(requests == set(m.rows('SELECT День, Человек FROM "Заявки"')),
                "Изменились заявки")
        require(all(k.demand(m, day) == data for day, data in meals.items()),
                "Изменились списки, основания или состав обедов")
        return edition


def main():
    with d.catalog() as source:
        for name in d.EXAMPLES:
            with client(source, name) as m:
                print(name, "·", ", ".join(versions(m).values()))
                if name == d.HOUSE:
                    update(m, [HOTEL2], moment="2026-08-06 12:00")
                    print("  Обновили только гостиницу —", ", ".join(versions(m).values()))
                try:
                    edition = update(m)
                except Conflict as error:
                    print("  Остановка.", error)
                    # В этом опыте заказчик решил сохранить именно эту местную подпись.
                    edition = update(m, keep=error.choice, author="Разработчик лагеря")
                print(" ", edition, "·", ", ".join(versions(m).values()))
                print("  Копия —", m.read(BORIS, COPY, TODAY))
                print("  Бланк —", local_ticket(m, BORIS, TODAY))
                print("  Заявки —", m.rows(
                    'SELECT * FROM "Регистрация заявок" ORDER BY День, Человек'))


if __name__ == "__main__":
    main()
