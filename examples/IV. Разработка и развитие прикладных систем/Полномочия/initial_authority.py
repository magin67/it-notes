"""№ 83. Первое полномочие, смена руководителя и две одинаковые копии.

Учебная организация О1, редакция УД-1. День означает число мая.
Один писатель. Источник решения, время, субъект и сведения для сверки
задаются извне. Подтверждение этих сведений здесь не реализовано.
"""

from contextlib import ExitStack, closing
from typing import NamedTuple

import _authority_paths
from self_description import Model, require
from storage import members


ORG, CASE, EDITION = "О1", "Д1", "УД-1"
FOUNDERS, BOARD = "Учредители", "Совет"
IVANOV, PETROV, ORLOVA, SMIRNOVA = "Иванов", "Петров", "Орлова", "Смирнова"
ACTORS, OBJECTS, DECISIONS = "Субъекты", "Объекты", "Решения"
ELECTOR, HEAD, CURATOR = "Кто назначает руководителя", "Руководитель", "Куратор дела"
RULE = "У кого право назначения"
BASIS = "Решение-основание"
OK, REFUSED, CHECK = "Записано", "Отказ", "Нужна сверка"


class Proposal(NamedTuple):
    key: str
    owner: str
    prop: str
    value: str
    since: int
    org: str = ORG
    edition: str = EDITION


class Evidence(NamedTuple):
    day: int
    actor: str
    known: tuple[str, ...] | None  # Ссылки по независимому источнику для О1.
    initial: tuple[str, Proposal] | None = None  # Проверенные источник и содержание.


def describe(m):
    """Прикладные правила одной редакции. В начале ещё никто не назначен."""
    with m.change():
        for category in (ACTORS, OBJECTS, DECISIONS, "Организации", "Дела"):
            m.category(category)
        for x in (FOUNDERS, BOARD, IVANOV, PETROV, ORLOVA, SMIRNOVA):
            m.register(x, ACTORS)
        for x, category in ((ORG, "Организации"), (CASE, "Дела")):
            m.register(x, category)
            m.include(x, OBJECTS)
        for field, owner in ((ELECTOR, "Организации"), (HEAD, "Организации"), (CURATOR, "Дела")):
            m.prop(field, field, ACTORS)
            m.assign(owner, field, "Целые")
        m.prop(RULE, RULE, "Свойства")
        m.assign("Свойства", RULE)
        m.put(HEAD, RULE, ELECTOR)
        m.put(CURATOR, RULE, HEAD)
        for field, kind in (
            ("Организация", "Организации"), ("Редакция", "Строки"),
            ("Автор", ACTORS), ("Объект", OBJECTS), ("Что изменили", "Свойства"),
            ("Кого назначили", ACTORS), ("Принято", "Целые"), ("Действует с", "Целые"),
            (BASIS, DECISIONS),
        ):
            m.prop(field, field, kind)
            m.assign(DECISIONS, field)


def active(m, owner, prop, day):
    """Все назначения сохраняются. Начало действия относится уже к новому назначению."""
    m.check_context(owner, prop, day)
    changes = [k for k in members(m, DECISIONS)
               if m.read(k, "Объект") == owner and m.read(k, "Что изменили") == prop
               and m.read(k, "Принято") <= day and m.read(k, "Действует с") <= day]
    return max(changes, key=lambda k: m.read(k, "Действует с"), default=None)


def record(m, change, evidence):
    """Одна и та же проверка для назначения руководителя и куратора."""
    day, actor, known, first = evidence
    with m.change():
        keys = members(m, DECISIONS)
        if known is None or sorted(known) != keys:
            return CHECK
        if (change.org != ORG or change.edition != EDITION or change.key in keys
                or change.since < day or not m.fits(actor, ACTORS)):
            return REFUSED
        m.check_context(change.owner, change.prop, change.since)
        basis = None
        if not keys:
            if first != (actor, change):
                return REFUSED
        else:
            source = m.read(change.prop, RULE)
            if not source:
                return REFUSED
            basis = active(m, ORG, source, day)
            if not basis or m.read(basis, "Кого назначили") != actor:
                return REFUSED

        # На одно начало действия допускаем только одно назначение.
        old = active(m, change.owner, change.prop, change.since)
        if old and m.read(old, "Действует с") == change.since:
            return REFUSED
        m.register(change.key, DECISIONS)
        for field, value in (
            ("Организация", change.org), ("Редакция", change.edition),
            ("Автор", actor), ("Объект", change.owner), ("Что изменили", change.prop),
            ("Кого назначили", change.value), ("Принято", day), ("Действует с", change.since),
        ):
            m.put(change.key, field, value)
        if basis:
            m.put(change.key, BASIS, basis)
    return OK


def run():
    u1 = Proposal("У1", ORG, ELECTOR, BOARD, 10)
    n1 = Proposal("Н1", ORG, HEAD, IVANOV, 11)
    k1 = Proposal("К1", CASE, CURATOR, ORLOVA, 12)
    n2 = Proposal("Н2", ORG, HEAD, PETROV, 15)
    draft = Proposal("К2", CASE, CURATOR, SMIRNOVA, 15)
    start = Evidence(10, FOUNDERS, (), (FOUNDERS, u1))
    # Внешние сведения заданы по условиям опыта. Из проверяемой базы их не читаем.
    before = ("У1", "Н1", "К1")
    after = before + ("Н2",)

    with ExitStack() as stack:
        def database(source=None):
            m = Model()
            stack.enter_context(closing(m.db))
            if source:
                source.db.backup(m.db)
            else:
                describe(m)
            return m

        current = database()
        blank = database(current)
        require(record(current, u1, start._replace(initial=None)) == REFUSED, "Нет подтверждения")
        require(record(current, u1, start._replace(actor=IVANOV)) == REFUSED, "Подмена автора")
        require(record(current, u1._replace(value=IVANOV), start) == REFUSED, "Подмена получателя")
        other = u1._replace(org="О2")
        require(record(current, other, start._replace(initial=(FOUNDERS, other))) == REFUSED,
                "Решение проверено для другой организации")
        require(record(current, u1, start) == OK, "Не принято У1")
        require(record(current, u1, start._replace(known=("У1",))) == REFUSED, "Повтор У1")
        again = u1._replace(key="У2", since=11)
        retry = Evidence(11, FOUNDERS, ("У1",), (FOUNDERS, again))
        require(record(current, again, retry) == REFUSED, "Повторный ввод начальных полномочий")
        require(record(current, n1, Evidence(11, BOARD, ("У1",))) == OK, "Не принято Н1")
        require(record(current, k1, Evidence(12, IVANOV, ("У1", "Н1"))) == OK, "Не принято К1")
        unchanged = database(current)
        require(record(current, n2, Evidence(14, IVANOV, before)) == REFUSED,
                "Руководитель сам выбрал следующего руководителя")
        require(record(current, n2, Evidence(14, BOARD, before)) == OK, "Не принято Н2")
        for key, cause in (("Н1", "У1"), ("К1", "Н1"), ("Н2", "У1")):
            require(current.read(key, BASIS) == cause, "Потеряно основание")
            print(key, "на основании", cause)

        for day, expected in ((14, IVANOV), (15, PETROV)):
            head = active(current, ORG, HEAD, day)
            require(current.read(head, "Кого назначили") == expected, "Ошибка на границе")
            print(day, "мая руководитель", expected)
        today = Evidence(15, IVANOV, after)
        require(record(current, draft, today) == REFUSED, "Проект не даёт права на запись")
        require(active(current, CASE, CURATOR, 15) == "К1", "Назначение Орловой потеряно")
        print("Проект Иванова отклонён. Куратор по К1 —", current.read("К1", "Кого назначили"))

        restored = database(unchanged)  # Восстановили состояние на вечер 12 мая.
        require(list(unchanged.db.iterdump()) == list(restored.db.iterdump()), "Копии различны")
        for m in (unchanged, restored):
            require(active(m, ORG, HEAD, 15) == "Н1", "Локальные ответы различны")
        require(record(restored, draft, today._replace(known=None)) == CHECK,
                "При недоступной сверке записали решение")
        a = record(unchanged, draft, today._replace(known=before))
        b = record(restored, draft, today)
        require((a, b) == (OK, CHECK), "Не обнаружена потеря Н2")
        require(set(members(restored, DECISIONS)) == set(before), "В старую базу внесли правку")
        print("Без смены руководителя —", a, "после восстановления —", b)
        current.db.backup(restored.db)  # Вернули полную копию, включая Н2.
        require(record(restored, draft, today) == REFUSED, "После сверки не учтено Н2")
        new_start = u1._replace(key="У2", since=15)
        repeated = Evidence(15, FOUNDERS, after, (FOUNDERS, new_start))
        require(record(blank, new_start, repeated) == CHECK, "Открыт повторный ввод")
        own = draft._replace(key="К3")
        require(record(current, own, today._replace(actor=PETROV)) == OK, "Петрову отказано")
        require(current.read("К3", BASIS) == "Н2", "Не сохранили полномочие Петрова")
        require(active(current, CASE, CURATOR, 15) == "К3"
                and active(current, CASE, CURATOR, 12) == "К1"
                and current.read("К1", BASIS) == "Н1" and current.read("Н1", BASIS) == "У1",
                "Изменились данные о прежнем назначении")
        print("После сверки Иванову отказано. Решение Петрова К3 принято по Н2.")


if __name__ == "__main__":
    run()
