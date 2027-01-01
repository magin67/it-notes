"""Опыт 66. Запуск — python medicine_history.py.

В установке лагеря из № 65 меняем состав действующих модулей. Старые задания
объясняем по сохранённым ссылкам, без пересчёта по сегодняшним правилам.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
import sqlite3

import _module_paths
import camp_lunch as camp
import kitchen_orders as k
import module_delivery as d
import module_update as u
from lunch import BORIS, DAYS, INCLUDED, PEOPLE, TODAY
from module_boundary import Reading
from self_description import require
from shared_people import MODULES, EDITIONS, MOMENT, SUPPLIER, owners
from storage import members


D1, D2, D3, D4 = TODAY, "Д2", "Д3", "Д4"
STAMP, CLOSED = "Редакция задания", "Обед закрыт по заданию"
WITHDRAWN = "Отзыв назначения"
CONNECT, DISCONNECT, RETURN = "2026-08-11 08:00", "2026-08-12 08:00", "2026-08-19 08:00"


def install_history(m):
    with k.transaction(m):
        k.properties(m, k.SHEETS, [(STAMP, EDITIONS)])
        k.properties(m, DAYS, [(CLOSED, k.SHEETS)])
        # Это единственное задание в исходном примере. Его выдали до обновления № 65.
        sheet, = k.sheets(m, D1)
        m.put(sheet, STAMP, u.FIRST)
        for day in (D3, D4):
            m.register(day, DAYS)
            m.db.execute('INSERT INTO "Дни" VALUES (?)', (day,))
            m.db.execute('INSERT INTO "Календарь смен" (Смена, День) VALUES (?, ?)', (camp.S2, day))
        sql = Path(__file__).with_suffix(".sql").read_text(encoding="utf8")
        statement = ""
        for line in sql.splitlines(keepends=True):
            statement += line
            if sqlite3.complete_statement(statement):
                m.db.execute(statement)
                statement = ""
        require(not statement.strip(), "Не закончена команда SQL")


@contextmanager
def base():
    with d.catalog() as source, u.client(source, d.CHILDREN) as m:
        try:
            u.update(m)
        except u.Conflict as error:
            u.update(m, keep=error.choice, author="Разработчик лагеря")
        install_history(m)
        close_day(m, D1)
        yield source, m


def close_day(m, day):
    """Закрытие расчёта обеда — явное действие ответственного в этом опыте."""
    with k.transaction(m):
        require(not m.read(day, CLOSED), "День уже закрыт")
        sheets = k.sheets(m, day)
        require(sheets and m.read(sheets[-1], k.SIGN), "Кухня ещё не приняла последнее задание")
        k.check_current(m, sheets[-1])
        m.put(day, CLOSED, sheets[-1])
        return sheets[-1]


def open_reviews(m):
    """Проверяем только незакрытые дни, пока для них действует то же правило."""
    result = []
    for day in members(m, DAYS):
        if m.read(day, CLOSED):
            continue
        sheets = k.sheets(m, day)
        if sheets:
            menus, _, need = k.demand(m, day)
            if not k.matches(m, sheets[-1], menus, need):
                result.append(sheets[-1])
    return result


def serve(m, day):
    require(not m.read(day, CLOSED), "День уже закрыт")
    sheet = k.prepare(m, day)
    k.accept(m, sheet)
    return close_day(m, day)


def withdraw(m, order, reason):
    """Врач явно отзывает ещё не использованное будущее назначение."""
    with k.transaction(m):
        require(k.MEDICINE in u.versions(m), "Медицина отключена")
        person, day = m.read(order, k.PATIENT), m.read(order, k.DATE)
        require(m.read(person, k.ACTIVE, day) == order, "Назначение уже не действует")
        require(not m.read(day, CLOSED) and not k.sheets(m, day), "По дню уже есть задание")
        require(reason.strip(), "Укажите основание отзыва")
        m.put(order, WITHDRAWN, reason)
        m.db.execute("DELETE FROM fact WHERE x=? AND p=? AND ctx=? AND v=?",
                     (person, k.ACTIVE, day, order))


def medical_items(source, m):
    """При первом включении переносим определения М1 из К1 и добавляем свойство М2."""
    items = {x for x, a in owners(source, d.CATALOG).items() if a == k.MEDICINE}
    if not m.fits(k.MEDICINE, MODULES):
        m.register(k.MEDICINE, MODULES)
        u.add_version(m, k.MEDICINE, u.MED2.parent)
        u.add_version(m, k.MEDICINE, u.MED2.ref, u.MED2.parent)
        m.register(d.DIET, d.METHODS)
        for c in (k.ORDERS, k.DIETS):
            m.category(c)
        # Три свойства связи с кухней из № 62 остаются дополнением лагеря.
        for prop in sorted((items - {k.ORDERS, k.DIETS}) | {k.MATCH, k.BY_DIET, k.REASON}):
            m.prop(prop, source.attr(prop, "С.Имя"), source.attr(prop, "С.Тип"))
            for owner, ctx in source.rows("SELECT c, ctx_type FROM assignment WHERE p=?", prop):
                m.assign(owner, prop, ctx)
        k.properties(m, k.ORDERS, [(u.COMMENT, "Строки"), (WITHDRAWN, "Строки")])
        for diet in members(source, k.DIETS):
            m.register(diet, k.DIETS)
            m.put(diet, k.MATCH, source.read(diet, k.MATCH))
    else:
        require(m.read(u.MED2.ref, u.VENDOR) == k.MEDICINE, "Не совпадает поставщик М2")
        previous = {e for e in members(m, EDITIONS) if u.versions(m, e).get(k.MEDICINE) == u.MED2.ref}
        require(previous, "Нет совместимой прежней установки М2")
        for x in items | {u.COMMENT}:
            require(all(owners(m, e).get(x) == k.MEDICINE for e in previous),
                    f"Не подтверждено происхождение «{x}»")
    Reading(k.ACTIVE, k.ORDERS, DAYS).check(m, PEOPLE)
    Reading(k.DIET, k.DIETS).check(m, k.ORDERS)
    Reading(k.MATCH, k.MENUS).check(m, k.DIETS)
    Reading(k.BY_DIET, k.MENUS, DAYS).check(m, PEOPLE)
    Reading(k.REASON, k.ORDERS, PEOPLE).check(m, k.SHEETS)
    for diet in members(m, k.DIETS):
        require(m.read(diet, k.MATCH), f"Не задан обед для «{diet}»")
    return dict.fromkeys(items | {u.COMMENT}, k.MEDICINE)


def edition_at(m, moment):
    """Время редакций в опыте строго возрастает, формат ГГГГ-ММ-ДД ЧЧ:ММ."""
    rows = m.rows("""SELECT x FROM field WHERE a=? AND v<=?
                     ORDER BY v DESC LIMIT 1""", MOMENT, moment)
    require(rows, "На этот момент установка ещё не создана")
    return rows[0][0]


def switch(source, m, choice, moment, *, exclude=()):
    """Выбираем состав как в № 64. Переход выполняем между закрытыми расчётами."""
    answers = d.EXAMPLES[d.CHILDREN] | {d.CHOICE: choice}
    spec = d.request(source, f"Состав {len(members(source, d.SPECS))}", answers, exclude)
    plan = d.choose(source, spec)
    enable = k.MEDICINE in plan.modules
    with k.transaction(m):
        old = u.current(m)
        versions = u.versions(m)
        require(moment > m.attr(old, MOMENT), "Нарушен порядок редакций")
        require(enable != (k.MEDICINE in versions), "Этот состав уже действует")
        require(set(plan.modules) ^ set(versions) == {k.MEDICINE}, "Изменился и другой модуль")
        require(u.methods(m, old)[0] == plan.who, "Изменилось правило отбора смен")
        for day in members(m, DAYS):
            if k.sheets(m, day):
                require(m.read(day, CLOSED), f"Не закрыт обед за {day}")
        if enable:
            changes = medical_items(source, m)
            versions[k.MEDICINE] = u.MED2.ref
            m.put(INCLUDED, k.CHOICE, k.BY_DIET)
        else:
            for day, order in m.rows("SELECT ctx, v FROM fact WHERE p=?", k.ACTIVE):
                require(m.read(day, CLOSED), f"Действует назначение {order} на {day}")
            changes = {}
            del versions[k.MEDICINE]
            m.db.execute("DELETE FROM fact WHERE x=? AND p=?", (INCLUDED, k.CHOICE))

        edition = f"Установка {len(members(m, EDITIONS)) + 1}"
        u.record(m, edition, old, changes, versions, (plan.who, plan.what),
                 "Разработчик лагеря", moment)
        if not enable:
            # record скопировал состав предыдущей редакции. Убираем только новые копии.
            m.db.execute("DELETE FROM fact WHERE p=? AND ctx=? AND v=?",
                         (SUPPLIER, edition, k.MEDICINE))
        u.check_target(m, edition)
        return edition


@dataclass(frozen=True)
class Answer:
    day: str
    edition: str
    method: str
    version: str | None
    menu: str
    prescription: str | None
    diet: str | None


def history(m, sheet, person):
    rows = m.rows("""SELECT day, edition, method, version, menu, prescription, diet
                     FROM meal_history WHERE sheet=? AND person=?""", sheet, person)
    require(len(rows) == 1, "Не найдена единственная строка задания")
    answer = Answer(*rows[0])
    if answer.method == d.DIET:
        require(answer.version == u.MED2.ref, "Не подтверждена версия Медицины")
    else:
        require(answer.method == d.USUAL and not answer.version and not answer.prescription,
                "Не совпадают правило и основание")
    if answer.prescription:
        ref = answer.prescription
        require(answer.diet and m.read(ref, k.PATIENT) == person and m.read(ref, k.DATE) == answer.day,
                "Не подтверждено назначение")
    return answer


def main():
    with base() as (source, m):
        switch(source, m, d.PRESCRIBED, CONNECT)
        k.prescribe(m, BORIS, D2, k.B)
        future = k.prescribe(m, BORIS, D4, k.B)
        sheet = serve(m, D2)
        try:
            switch(source, m, d.REGULAR, DISCONNECT)
        except ValueError as error:
            print("Остановка.", error)
        # В учебном примере врач принял отдельное решение по будущему назначению.
        withdraw(m, future, "Врач отозвал назначение на Д4")
        switch(source, m, d.REGULAR, DISCONNECT, exclude=[k.MEDICINE])
        print("В перерыве —", ", ".join(u.versions(m)))
        print("По правилу, действующему сейчас, —", k.demand(m, D2)[0][BORIS])
        print("В принятом задании за Д2 —", history(m, sheet, BORIS).menu)
        serve(m, D3)

        switch(source, m, d.PRESCRIBED, RETURN)
        print("Вернули М2. До нового назначения на Д4 —", k.demand(m, D4)[0][BORIS])
        k.prescribe(m, BORIS, D4, k.B)
        serve(m, D4)
        for day in (D1, D2, D3, D4):
            doc = m.read(day, CLOSED)
            saved = history(m, doc, BORIS)
            print(day, doc, saved.edition, saved.version or "без Медицины",
                  saved.menu, saved.prescription or "—", saved.diet or "—", sep=" · ")


if __name__ == "__main__":
    main()
