"""Опыт 60. Обновление действующей базы из № 58. Запуск — python split_name.py.

Файлы поставки — этот пример и split_name.sql. База SQLite живёт в памяти.
Список сверенных имён даёт сам пансионат. Его передаём отдельно от обновления.
"""

from contextlib import contextmanager
from pathlib import Path
import sqlite3

import _module_paths
from lunch import ANNA, BORIS, VERA, DAYS, NAME, PEOPLE, TODAY, INCLUDED, recipients
from projections import EMPTY
from self_description import require
from shared_people import (EDITIONS, FULL_NAME, PERSONS, PREVIOUS, TABLE_NO, V1, V2, V3,
                           attach_hotel, cafe, extract, new_person, owners, save_edition, settle)
from storage import members


KIM = "Ф4"
FORMS, TICKET = "Бланки пансионата", "Талон на обед"
PRINT_FIELD, ISSUED = "Печатать на талоне", "Текст выданного талона"
METHOD = "Способ получения ФИО"
V4 = "Р4"
FAMILY, GIVEN, PATRONYMIC = "Лица.Фамилия", "Лица.Имя", "Лица.Отчество"
STATUS = "Лица.Состояние ФИО"
PARTS = (FAMILY, GIVEN, PATRONYMIC)
VERIFIED = {
    ANNA: ("Лукина", "Анна", "Петровна"),
    BORIS: ("Белов", "Борис", "Иванович"),
    VERA: ("Орлова", "Вера", "Сергеевна"),
}


# Дополнения заказчика. О редакции Р4 эти две программы ничего не знают.
def ticket(m, person, day):
    prop = m.read(TICKET, PRINT_FIELD)
    return f"{m.read(person, prop)} — стол {m.read(person, TABLE_NO, day)}"


def import_name(m, person, text):
    """Прежняя загрузка из анкеты передаёт одну строку."""
    with m.change():
        if m.read(person, FULL_NAME) is None:
            m.put(person, FULL_NAME, text)
        else:
            m.db.execute("UPDATE fact SET v=? WHERE x=? AND p=? AND ctx='()'",
                         (text, person, FULL_NAME))


@contextmanager
def client():
    with cafe() as m:
        extract(m)
        attach_hotel(m)
        settle(m)
        with m.change():
            m.category(FORMS)
            m.register(TICKET, FORMS)
            m.prop(PRINT_FIELD, PRINT_FIELD, "Свойства")
            m.assign(FORMS, PRINT_FIELD)
            m.put(TICKET, PRINT_FIELD, FULL_NAME)
            m.prop(ISSUED, ISSUED, "Строки")
            m.assign(PEOPLE, ISSUED, DAYS)
            m.put(BORIS, ISSUED, ticket(m, BORIS, TODAY), TODAY)
        new_person(m, KIM, "Аня", "Ким А. М.")
        import_name(m, KIM, "Ким Анна Мария")
        yield m


def revision(m, person):
    """Номер последней записи об имени человека. Это не редакция поставки."""
    return m.rows("SELECT max(rev) FROM name_log WHERE x=?", person)[0][0]


def by_family(m):
    """Учитываем и тех, чья фамилия пока неизвестна. В список выводим ссылки."""
    known, unknown = [], []
    for person in members(m, PEOPLE):
        family = m.read(person, FAMILY)
        if family is None:
            unknown.append(person)
        else:
            known.append((family, person))
    return sorted(known), unknown


def append_parts(m, person, parts):
    m.db.execute("INSERT INTO name_log(x, family, given_name, patronymic) VALUES (?, ?, ?, ?)",
                 (person, *parts))


def set_parts(m, person, expected, family, given, patronymic):
    """Исправление либо подтверждение. Нет отчества — передаём None."""
    require(not m.db.in_transaction, "Нужна отдельная транзакция")
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        require(m.fits(person, PEOPLE), "Нет физического лица")
        require(revision(m, person) == expected, "Сведения уже изменились. Откройте карточку заново")
        append_parts(m, person, (family, given, patronymic))


def install_storage(db):
    # executescript мог бы зафиксировать предыдущие действия до конца обновления.
    sql = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    statement = ""
    for line in sql.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            db.execute(statement)
            statement = ""
    require(not statement.strip(), "Не закончена команда SQL")


def upgrade(m, verified):
    """Один известный переход. При неподходящей исходной редакции ничего не меняем."""
    require(not m.db.in_transaction, "Сначала закончите работу с документом")
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        require(members(m, EDITIONS) == [V1, V2, V3] and m.read(V3, PREVIOUS) == V2
                and m.read(V2, PREVIOUS) == V1, "Нужна исходная редакция Р3")
        require(m.rows("SELECT type FROM sqlite_schema WHERE name='fact'") == [("table",)]
                and owners(m, V3).get(FULL_NAME) == PERSONS
                and m.attr(FULL_NAME, "С.Тип") == "Строки"
                and m.rows("SELECT c, ctx_type FROM assignment WHERE p=?",
                           FULL_NAME) == [(PEOPLE, EMPTY)],
                "Изменено исходное описание ФИО")
        m.validate()
        before = set(m.rows("SELECT * FROM fact"))
        schema = set(m.rows("SELECT name, sql FROM sqlite_schema WHERE sql IS NOT NULL AND name<>'fact'"))
        # Известную нам реализацию Р3 описываем до смены способа хранения.
        m.prop(METHOD, METHOD, "Строки")
        m.assign("Свойства", METHOD, EDITIONS)
        m.put(FULL_NAME, METHOD, "Введённая строка", V3)
        for prop in (*PARTS, STATUS):
            m.prop(prop, prop.split(".", 1)[1], "Строки")
            m.assign(PEOPLE, prop)
        install_storage(m.db)
        # SQLite при переименовании таблицы может переписать и чужое представление.
        require(schema <= set(m.rows("SELECT name, sql FROM sqlite_schema")),
                "Обнаружена зависимость от физической таблицы fact")

        for person, parts in verified.items():
            original = m.read(person, FULL_NAME)
            if original is not None and original == " ".join(v for v in parts if v is not None):
                append_parts(m, person, parts)

        save_edition(m, V4, V3, dict.fromkeys((*PARTS, STATUS), PERSONS),
                     "Разработчик В", "2026-06-01 09:00")
        m.put(FULL_NAME, METHOD, "Из частей либо введённая строка", V4)
        require(before <= set(m.rows("SELECT * FROM fact")), "Изменилось прежнее значение")
        require(not m.rows("PRAGMA foreign_key_check"), "Нарушены ссылки")
        # Перед фиксацией m.change() проверит также все назначения, типы и контексты.


def main():
    with client() as m:
        print(V3, ticket(m, BORIS, TODAY))
        upgrade(m, VERIFIED)
        print(V4, ticket(m, BORIS, TODAY))
        print("Кухня сохранила список —", ", ".join(recipients(m, TODAY, INCLUDED)))
        for version in (V3, V4):
            print(version, "·", m.read(FULL_NAME, METHOD, version))
        known, unknown = by_family(m)
        print("По фамилиям —", ", ".join(f"{x} {f}" for f, x in known))
        print("Без подтверждённой фамилии —", ", ".join(unknown))
        print(KIM, m.read(KIM, FULL_NAME), "·", m.read(KIM, STATUS))
        set_parts(m, KIM, revision(m, KIM), "Ким", "Анна Мария", None)
        print(KIM, m.read(KIM, FULL_NAME), "·", m.read(KIM, STATUS),
              "· имя", m.read(KIM, GIVEN), "· обращение", m.attr(KIM, NAME))
        set_parts(m, BORIS, revision(m, BORIS), "Беляев", "Борис", "Иванович")
        print("Новый талон —", ticket(m, BORIS, TODAY))
        print("Выданный талон —", m.read(BORIS, ISSUED, TODAY))
        import_name(m, BORIS, "Беляев Борис Иванович")
        print("После повторной загрузки —", m.read(BORIS, STATUS))
        import_name(m, BORIS, "Беляев Б. И.")
        print("После загрузки анкеты —", ticket(m, BORIS, TODAY), "·", m.read(BORIS, STATUS))
        print("История ФИО у", BORIS)
        for row in m.rows("SELECT rev, raw, family, given_name, patronymic FROM name_log "
                          "WHERE x=? ORDER BY rev", BORIS):
            print("  ", *("—" if v is None else v for v in row))


if __name__ == "__main__":
    main()
