"""№ 74. Требование И2 и обновление «Лиц» и «Питания».

В каждом опыте своя база SQLite в памяти, один писатель. Исполнители
действий известны заранее. Новая редакция действует со следующей транзакции.
"""

from contextlib import contextmanager

import _authority_paths
import module_update as u
import ticket_authority as a
import ticket_requirements as t
from kitchen_orders import properties
from self_description import require
from storage import members
from ticket_labels import blocked, checked_update

RULES = "Редакции требования И2"
T1, T2 = "Т1", "Т2"
MODE, EDITOR = "Требуемая реакция", "Кто утвердил требование"
ACTIVE, APPLIED = "Действующая редакция требования", "По какому требованию проверили И2"


@contextmanager
def example():
    with t.example() as m:
        face, = [e for e in t.preview(m, t.P2) if e.action == t.ASK]
        a.prepare(m, face)
        with m.change():
            m.category(RULES)
            properties(m, RULES, [(MODE, t.MODES), (EDITOR, a.ACTORS)])
            properties(m, t.USES, [(ACTIVE, RULES, t.FEATURES)])
            properties(m, t.EDITIONS, [(APPLIED, RULES)])
            m.register(T1, RULES)
            m.put(T1, MODE, m.read(t.U2, t.RULE, t.NAME))
            m.put(t.U2, ACTIVE, T1, t.NAME)
        yield m


def active(m):
    version = m.read(t.U2, ACTIVE, t.NAME)
    require(m.read(version, MODE) == m.read(t.U2, t.RULE, t.NAME),
            "Требование не соответствует редакции")
    return version


def amend(m, actor):
    """Запись без собственной фиксации. Обе строки относятся только к подписи И2."""
    require(m.db.in_transaction, "Нет общей транзакции")
    require(actor == t.PERSON, "Нет права менять требование И2")
    require(active(m) == T1, "Ожидалась Т1")
    m.register(T2, RULES)
    m.put(T2, MODE, t.WARN)
    m.put(T2, EDITOR, actor)
    for prop, value in ((ACTIVE, T2), (t.RULE, t.WARN)):
        cursor = m.db.execute("UPDATE other_facts SET v=? WHERE x=? AND p=? AND ctx=?",
                              (value, t.U2, prop, t.NAME))
        require(cursor.rowcount == 1, "Не найдена строка И2")


def install(m, actor, *, editor=None, fail=False):
    """editor — кто утвердил правку требования в составе той же операции."""
    require(actor == a.ADMIN, "Нет права установки")
    initial, version = u.current(m), active(m)
    before = t.read_conditions(m)
    copy = m.read(t.BORIS, u.COPY, t.TODAY)
    warnings = []

    def update(model):
        u.update(model, [u.PEOPLE2, u.FOOD2], author=actor, moment="2026-08-10 12:00")

    def examine():
        # Модули уже обновлены внутри транзакции. Местные требования ещё прежние.
        require(active(m) == version, "Требование изменилось после подготовки")
        events = t.inspect(m, before, initial)
        if editor is not None:
            amend(m, editor)
            require(active(m) == T2 and before[t.U2, t.NAME][0] == t.ASK,
                    "Утрачено условие, действовавшее до правки")
        # Даже если в текущей строке уже Т2, проверяем по сохранённой редакции.
        for event in events:
            require(event.action != t.STOP, "Несовместимое использование")
            if event.action == t.WARN:
                warnings.append(event.use)
            if event.action == t.ASK:
                decisions = [s for s in members(m, t.DOCS) if a.covers(m, s, event)]
                require(len(decisions) == 1, f"Нет решения для {event.use} по {version}")
                m.put(decisions[0], t.USED, u.current(m))
        m.put(u.current(m), APPLIED, version)

    def verify():
        require(m.read(t.BORIS, u.COPY, t.TODAY) == copy, "Изменилась копия")
        for use in members(m, t.USES):
            t.render(m, use)
        require(not fail, "Сбой до фиксации")

    checked_update(m, update, examine, verify)
    return warnings


def check(m, current_rule, applied=None):
    versions = u.versions(m)
    pair = versions["Лица"], versions[t.FOOD]
    require(pair == (("Л2", "П2") if applied else ("Л1", "П1")), "Неверные версии")
    require(active(m) == current_rule and m.read(u.current(m), APPLIED) == applied,
            "Перепутаны действующая и применённая редакции")
    require(m.read(T1, MODE) == t.ASK, "Изменена прежняя редакция")
    require(m.read(t.U3, t.RULE, t.NAME) == t.WARN, "Изменили условие корешка")
    if current_rule == T2:
        require(m.read(T2, EDITOR) == t.PERSON and m.read(T2, MODE) == t.WARN, "Ошибка Т2")
    require(t.render(m, t.U2) == ("Обеденный стол 7" if applied else "Номер стола 7"),
            "Неверная подпись")
    print(*pair, "действует", current_rule, "в записи об установке", applied or "—")


def run():
    with example() as m:
        blocked(m, lambda: a.approve(m, a.DEPUTY, a.HOUSE, a.CHANGE, a.NOW), "Нет полномочия")
        print(blocked(m, lambda: install(m, a.ADMIN, editor=a.ADMIN), "Нет права менять"))
        check(m, T1)

    with example() as m:
        print(blocked(m, lambda: install(m, a.ADMIN, editor=t.PERSON), "Нет решения для И2 по Т1"))
        check(m, T1)

    with example() as m:
        a.approve(m, t.PERSON, a.HOUSE, a.CHANGE, a.NOW)
        # Даже при наличии С1 администратор не может менять требования бланка.
        blocked(m, lambda: install(m, a.ADMIN, editor=a.ADMIN), "Нет права менять")
        blocked(m, lambda: install(m, a.ADMIN, editor=t.PERSON, fail=True), "Сбой до фиксации")
        print("Сбой общей транзакции.")
        check(m, T1)
        require(m.read(a.DECISION, t.USED) is None, "При сбое решение уже использовано")
        warnings = install(m, a.ADMIN, editor=t.PERSON)
        require(warnings == [t.U1, t.U3], "И2 требовало согласования")
        require(m.read(a.DECISION, t.USED) == u.current(m), "Не применили С1")
        print("Одна транзакция с С1. Предупреждения", *warnings)
        check(m, T2, T1)

    with example() as m:
        with m.change():
            m.db.execute("BEGIN IMMEDIATE")
            amend(m, t.PERSON)
        print("Т2 введена отдельно.")
        check(m, T2)
        blocked(m, lambda: install(m, a.ADMIN, fail=True), "Сбой до фиксации")
        print("Сбой второй транзакции.")
        check(m, T2)
        warnings = install(m, a.ADMIN)
        require(warnings == [t.U1, t.U2, t.U3] and not members(m, t.DOCS),
                "Ожидались три предупреждения без С1")
        print("Установка после введения Т2. Предупреждения", *warnings)
        check(m, T2, T2)


if __name__ == "__main__":
    run()
