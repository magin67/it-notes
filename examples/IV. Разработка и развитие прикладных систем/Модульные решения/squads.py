"""Опыт 67. Запуск — python squads.py.

Две отдельные установки из № 64–65. Между ними передаём только текст
выпуска. Оба лагеря пользуются одной программой печати по описанию полей.
"""

from contextlib import contextmanager
import json
from pathlib import Path

import _module_paths
import camp_lunch as camp
import kitchen_orders as k
import module_delivery as d
import module_update as u
from lunch import BORIS, DAYS, NAME, PEOPLE, TODAY, TOMORROW
from module_boundary import Reading
from self_description import require
from shared_people import (EDITIONS, FULL_NAME, MODULES, SUPPLIER, TABLE_NO, new_person, owners)
from storage import members


SQUADS, V1, V2 = "Отряды", "О1", "О2"
COLUMNS, NUMBER = "Поля талона", "Отряды.Номер"
CONTENT = "Текст выпуска"
FILTER = "Озеро.Отбирать по свойству"
LENA = "Ф2"  # В первой базе под этим же местным кодом зарегистрирован Борис.


@contextmanager
def recipient(source):
    spec = d.request(source, "Лагерь у озера", d.EXAMPLES[d.CHILDREN])
    with d.build(source, spec) as (plan, m):
        u.remember(m, source, plan)
        with m.change():
            for day in (TODAY, TOMORROW):
                m.register(day, DAYS)
                m.db.execute('INSERT INTO "Дни" VALUES (?)', (day,))
            m.register(camp.S1, camp.SHIFTS)
            m.db.execute('INSERT INTO "Смены" VALUES (?)', (camp.S1,))
            m.db.execute('INSERT INTO "Календарь смен" (Смена, День) VALUES (?, ?)',
                         (camp.S1, TODAY))
        new_person(m, LENA, "Лена", "Лена")
        with m.change():
            m.db.execute('INSERT INTO "Состав смен" (Смена, Человек) VALUES (?, ?)',
                         (camp.S1, LENA))
            m.put(LENA, TABLE_NO, 4, TODAY)
        k.accept(m, k.prepare(m, TODAY))
        yield m


@contextmanager
def camps():
    # Возвращаемся к первой редакции из № 65, пока обе установки ещё не обновлены.
    with d.catalog() as source, u.client(source, d.CHILDREN) as a, recipient(source) as b:
        yield a, b


def describe_form(m):
    """Два обращения из local_ticket раньше были видны только в программе."""
    m.prop(COLUMNS, COLUMNS, "Целые")
    m.assign(u.FORMS, COLUMNS, "Свойства")
    for n, prop in enumerate((FULL_NAME, TABLE_NO, u.EXTRA), 1):
        m.put(u.FORM, COLUMNS, n, prop)


def add_number(m):
    m.prop(NUMBER, "Номер в отряде", "Целые")
    m.assign(PEOPLE, NUMBER, DAYS)
    m.put(u.FORM, COLUMNS, 4, NUMBER)


def ticket(m, person, day):
    fields = k.values(m, u.FORM, COLUMNS)
    parts = []
    for prop, index in sorted(fields.items(), key=lambda pair: pair[1]):
        if prop == u.EXTRA:
            prop = m.read(u.FORM, prop)
        value = m.read(person, prop) if index == 1 else m.read(person, prop, day)
        if value is not None:
            parts.append(str(value) if index == 1 else f"{m.attr(prop, 'С.Имя')} {value}")
    return " · ".join(parts)


def definition(m, item, kind):
    """У свойств в опыте по одному назначению. При иных условиях остановимся."""
    if kind == "Свойства":
        assignments = m.rows("SELECT c, ctx_type FROM assignment WHERE p=?", item)
        require(len(assignments) == 1, f"Уточните назначения свойства «{item}»")
        return [item, kind, m.attr(item, "С.Имя"), m.attr(item, "С.Тип"), *assignments[0]]
    if kind == "Категории":
        require(item == u.FORMS and m.attr(item, "К.Имя") == item, "Неизвестная категория")
    else:
        require(item == u.FORM and kind == u.FORMS, f"Нет правила поставки «{item}»")
    return [item, kind]


def collect(m, version, parent):
    """Состав находим по ссылкам. Чужие определения заменяем требованиями к ним."""
    sql = Path(__file__).with_suffix(".sql").read_text(encoding="utf8")
    params = dict(form=u.FORM, columns=COLUMNS, extra=u.EXTRA, module=SQUADS,
                  supplier=SUPPLIER, edition=u.current(m))
    items, needs = [], []
    for x, kind, supplier in m.db.execute(sql, params):
        if supplier is None or supplier == SQUADS:
            items.append(definition(m, x, kind))
        elif kind == "Свойства":
            # Наименование у двух клиентов может отличаться.
            needs.append([x, supplier, *definition(m, x, kind)[3:]])
        else:
            require(kind == "Категории", f"Неизвестный вход «{x}»")
            needs.append([x, supplier])
    settings = m.rows("""SELECT p, ctx, v FROM fact WHERE x=? AND p IN (?, ?)
                         ORDER BY p, ctx""", u.FORM, u.EXTRA, COLUMNS)
    return json.dumps(dict(module=SQUADS, version=version, parent=parent, items=items,
                           needs=needs, settings=settings), ensure_ascii=False, sort_keys=True)


def check_inputs(m, packet):
    current = owners(m, u.current(m))
    for item, module, *reading in packet["needs"]:
        require(current.get(item) == module, f"Для «{item}» нужен модуль «{module}»")
        if reading:
            result, owner, context = reading
            Reading(item, result, context).check(m, owner)
        else:
            require(m.fits(item, "Категории"), f"Нет категории «{item}»")


def baseline(m):
    version = u.versions(m).get(SQUADS)
    if version is None:
        return None
    stored = m.read(version, CONTENT)
    parent = m.read(version, u.PREDECESSOR)
    require(stored == collect(m, version, parent), "Изменено поставленное описание или настройка")
    return json.loads(stored)


def finish(m, packet, author, moment):
    old = u.current(m)
    require(moment > m.attr(old, u.MOMENT), "Проверьте время установки")
    version, parent = packet["version"], packet["parent"]
    check_inputs(m, packet)
    if parent is None:
        m.register(SQUADS, MODULES)
        # Поставляется и предопределённый бланк, а не все значения его категории.
        m.assign(u.FORMS, SUPPLIER, EDITIONS)
        k.properties(m, u.VERSIONS, [(CONTENT, "Строки")])
    u.add_version(m, SQUADS, version, parent)
    edition = f"Установка {len(members(m, EDITIONS)) + 1}"
    items = {item[0]: SQUADS for item in packet["items"]}
    u.record(m, edition, old, items, u.versions(m, old) | {SQUADS: version},
             u.methods(m, old), author, moment)
    u.check_target(m, edition)
    # Прочитаем выпуск заново, на этот раз из установленной базы.
    saved = collect(m, version, parent)
    require(json.loads(saved) == packet, "Состав или настройки не совпадают с выпуском")
    fields = k.values(m, u.FORM, COLUMNS)
    require(sorted(fields.values()) == list(range(1, len(fields) + 1)), "Неверный порядок полей")
    Reading(m.read(u.FORM, u.EXTRA), "Строки", DAYS).check(m, PEOPLE)
    require(fields.get(FULL_NAME) == 1 and fields.get(TABLE_NO) == 2 and fields.get(u.EXTRA) == 3,
            "Нужны ФИО, номер стола и дополнение бланка")
    Reading(FULL_NAME, "Строки").check(m, PEOPLE)
    Reading(TABLE_NO, "Целые", DAYS).check(m, PEOPLE)
    if NUMBER in fields:
        Reading(NUMBER, "Целые", DAYS).check(m, PEOPLE)
    m.put(version, CONTENT, saved)
    return saved


def publish(m, version, moment):
    """Выпускающий лагерь получает тот же состав, что и его заказчики."""
    with k.transaction(m):
        previous = baseline(m)
        parent = previous["version"] if previous else None
        if (parent, version) == (None, V1):
            describe_form(m)
        elif (parent, version) == (V1, V2):
            add_number(m)
        else:
            raise ValueError("Нет такого перехода для Отрядов")
        packet = json.loads(collect(m, version, parent))
        return finish(m, packet, "Разработчик первого лагеря", moment)


def install(m, text, moment):
    """Установка по тексту выпуска. К базе разработчика обращения нет."""
    packet = json.loads(text)
    require(packet["module"] == SQUADS, "Чужой модуль")
    with k.transaction(m):
        old = baseline(m)
        if old == packet:
            return u.current(m)
        predecessor = old["version"] if old else None
        require(packet["parent"] == predecessor and packet["version"] != predecessor,
                "Нужна другая исходная версия")
        check_inputs(m, packet)
        # В этом опыте поддерживаем только дополнение прежнего выпуска.
        prior = old or {"items": [], "settings": []}
        for group in ("items", "settings"):
            require(all(x in packet[group] for x in prior[group]), "Изменено прежнее определение")
        new = [x for x in packet["items"] if x not in prior["items"]]
        for item, kind, *args in new:
            require(not m.rows("SELECT 1 FROM ref WHERE id=?", item), f"Ссылка «{item}» уже занята")
            require(kind in ("Категории", "Свойства", u.FORMS), f"Неизвестный вид «{kind}»")
            if kind == "Категории":
                m.category(item)
        for item, kind, *args in new:
            if kind == "Свойства":
                caption, result, owner, context = args
                m.prop(item, caption, result)
                m.assign(owner, item, context)
            elif kind == u.FORMS:
                m.register(item, kind)
        for row in packet["settings"]:
            if row not in prior["settings"]:
                prop, ctx, value = row
                require(prop in (u.EXTRA, COLUMNS), "Чужая настройка")
                m.put(u.FORM, prop, value, ctx)
        finish(m, packet, "Разработчик второго лагеря", moment)
        return u.current(m)


def customize(m):
    """Собственное дополнение второго лагеря. Список ссылается на полученное свойство."""
    with m.change():
        prop = m.read(u.FORM, u.EXTRA)
        m.put(LENA, prop, "Маяк", TODAY)
        k.properties(m, "Установки", [(FILTER, "Свойства")])
        m.put("У1", FILTER, prop)


def roster(m, squad, day):
    prop = m.read("У1", FILTER)
    return [x for x in members(m, PEOPLE) if m.read(x, prop, day) == squad]


def main():
    with camps() as (a, b):
        first = publish(a, V1, "2026-07-10 09:00")
        packet = json.loads(first)
        print("Передали —", ", ".join(x[0] for x in packet["items"]))
        print("Требуются —", ", ".join(x[0] for x in packet["needs"]))
        install(b, first, "2026-07-12 10:00")
        print("До ввода отряда —", ticket(b, LENA, TODAY))
        customize(b)
        print("Первый лагерь —", ticket(a, BORIS, TODAY))
        print("Второй лагерь —", ticket(b, LENA, TODAY))

        # У первого лагеря О2 появляется раньше обновления исходной поставки.
        second = publish(a, V2, "2026-08-01 09:00")
        try:
            u.update(a)
        except u.Conflict as error:
            u.update(a, keep=error.choice, author="Разработчик первого лагеря")
        # У второго основная поставка обновляется первой.
        u.update(b)
        install(b, second, "2026-08-12 10:00")
        for m, person, number in ((a, BORIS, 12), (b, LENA, 3)):
            with m.change():
                m.put(person, NUMBER, number, TODAY)
            print("После обновлений —", ticket(m, person, TODAY))
        print("Копия талона —", a.read(BORIS, u.COPY, TODAY))
        print("Список второго лагеря —", [b.attr(x, NAME) for x in roster(b, "Маяк", TODAY)])


if __name__ == "__main__":
    main()
