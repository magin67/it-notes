"""№ 77. Права по позициям в двух подразделениях. Учебная база УД из № 76.

В каждой проверке одна организация. Даты в формате ГГГГ-ММ-ДД.
Первый день срока входит в него, день прекращения уже не входит.
"""

from contextlib import closing

import _authority_paths
import subject_links as s
from self_description import Model, require
from storage import members


DIVISIONS, TITLES, DATES = "Подразделения", "Должности", "Даты изменений"
POSITIONS, ORDERS = "Позиции", "Персональные назначения на позиции"
BUNDLES, ACTIONS, PLANS = "Наборы прав", "Действия", "Планы"
UNIT, TITLE = "Подразделение", "Должность"
DELIVERY, SALES = "Доставка", "Продажи"
HEAD, SPECIALIST = "Начальник отдела", "Специалист"
DELIVERY_HEAD = "Руководитель доставки"
SALES_HEAD, SALES_STAFF = "Руководитель продаж", "Специалист по продажам"
PREPARE, REVIEW = "Подготовка", "Рассмотрение"
DRAFT, PRESENT = "Составить проект", "Представить на утверждение"
APPROVE, RETURN = "Утвердить", "Вернуть на доработку"
DELIVERY_PLAN, SALES_PLAN = "План доставки", "План продаж"
IVANOV, PETROV = s.IVANOV, "Ф18"
MAY1, MAY19, MAY20 = "2026-05-01", "2026-05-19", "2026-05-20"


def prepare(m):
    s.prepare(m)
    s.access(m, IVANOV, s.CORP_NAME, True)
    with m.change():
        for category in (DIVISIONS, TITLES, DATES, POSITIONS, ORDERS, BUNDLES, ACTIONS, PLANS):
            m.category(category)
        for category, values in ((DIVISIONS, (DELIVERY, SALES)), (TITLES, (HEAD, SPECIALIST)),
                                 (DATES, (MAY1, s.MAY12)), (BUNDLES, (PREPARE, REVIEW)),
                                 (ACTIONS, (DRAFT, PRESENT, APPROVE, RETURN))):
            for value in values:
                m.register(value, category)

        for owner, prop, domain, *context in (
            (s.JOBS, UNIT, DIVISIONS, DATES),
            (s.JOBS, TITLE, TITLES, DATES),
            (POSITIONS, "По должности", TITLES),
            (POSITIONS, "Назначен набор", "Ответы", BUNDLES),
            (BUNDLES, "Входит действие", "Ответы", ACTIONS),
            (ORDERS, "Кому", s.SUBJECTS),
            (ORDERS, "Позиция", POSITIONS),
        ):
            m.prop(prop, prop, domain)
            m.assign(owner, prop, *context)
        m.assign(POSITIONS, UNIT)
        m.assign(PLANS, UNIT)
        m.assign(ORDERS, "Начало")
        m.assign(ORDERS, "Конец")

        # Н1 у Иванова уже есть. Добавим одновременное Н3 из последнего опыта № 76.
        m.register(PETROV, s.PEOPLE)
        m.include(PETROV, s.SUBJECTS)
        for job, person, start in (("Н3", IVANOV, s.MAY12), ("Н4", PETROV, MAY1)):
            m.register(job, s.JOBS)
            m.put(job, "Физлицо", person)
            m.put(job, "Начало", start)
        for job, unit, title in (("Н1", DELIVERY, HEAD), ("Н3", SALES, SPECIALIST),
                                 ("Н4", SALES, HEAD)):
            start = m.read(job, "Начало")
            m.put(job, UNIT, unit, start)
            m.put(job, TITLE, title, start)

        for position, unit, title, bundles in (
            (DELIVERY_HEAD, DELIVERY, HEAD, (PREPARE, REVIEW)),
            (SALES_STAFF, SALES, SPECIALIST, (PREPARE,)),
            (SALES_HEAD, SALES, HEAD, (PREPARE, REVIEW)),
        ):
            m.register(position, POSITIONS)
            m.put(position, UNIT, unit)
            m.put(position, "По должности", title)
            for bundle in bundles:
                m.put(position, "Назначен набор", "Да", bundle)
        for bundle, actions in ((PREPARE, (DRAFT, PRESENT)), (REVIEW, (APPROVE, RETURN))):
            for action in actions:
                m.put(bundle, "Входит действие", "Да", action)
        for plan, unit in ((DELIVERY_PLAN, DELIVERY), (SALES_PLAN, SALES)):
            m.register(plan, PLANS)
            m.put(plan, UNIT, unit)


def substitute(m):
    """Распоряжение известно 12 мая. Оно действует с 13 по 19 мая включительно."""
    with m.change():
        m.register("Р1", ORDERS)
        m.put("Р1", "Кому", IVANOV)
        m.put("Р1", "Позиция", SALES_HEAD)
        m.put("Р1", "Начало", s.MAY13)
        m.put("Р1", "Конец", MAY20)


def as_of(m, job, prop, day):
    """Последнее значение свойства, вступившее в силу не позднее day."""
    for start in reversed(members(m, DATES)):
        if start <= day:
            value = m.read(job, prop, start)
            if value is not None:
                return value
    raise ValueError(f"У {job} нет значения «{prop}» на {day}")


def staff(m, unit, day):
    """Сохраняем назначение, чтобы прочитать должность у той же строки."""
    return {job: actor for job, actor in s.appointments(m, day).items()
            if as_of(m, job, UNIT, day) == unit}


def employees(m, unit, day):
    return set(staff(m, unit, day).values())


def positions(m, actor, unit, day):
    """Пары (позиция, основание). Два способа занять одну позицию."""
    selected = {p for p in members(m, POSITIONS) if m.read(p, UNIT) == unit}
    result = set()
    for job, person in staff(m, unit, day).items():
        if person == actor:
            title = as_of(m, job, TITLE, day)
            result.update((p, job) for p in selected if m.read(p, "По должности") == title)
    for order in members(m, ORDERS):
        p = m.read(order, "Позиция")
        if (p in selected and m.read(order, "Кому") == actor
                and m.read(order, "Начало") <= day < m.read(order, "Конец")):
            result.add((p, order))
    return result


def rights(m, actor, unit, day):
    """Для каждого разрешённого действия возвращаем все пути к нему."""
    result = {}
    for position, basis in positions(m, actor, unit, day):
        for bundle in members(m, BUNDLES):
            if m.read(position, "Назначен набор", bundle) != "Да":
                continue
            for action in members(m, ACTIONS):
                if m.read(bundle, "Входит действие", action) == "Да":
                    result.setdefault(action, set()).add((basis, position, bundle))
    return result


def grounds(m, actor, action, plan, day):
    """Подразделение читаем у плана, с которым собирается работать Иванов."""
    return rights(m, actor, m.read(plan, UNIT), day).get(action, set())


def run(m):
    prepare(m)
    actor = s.entrances(m)[s.CORP_NAME]
    require(employees(m, DELIVERY, s.MAY12) == {IVANOV}, "Состав доставки")
    require(employees(m, SALES, s.MAY12) == {IVANOV, PETROV}, "Состав продаж")
    require(grounds(m, PETROV, APPROVE, SALES_PLAN, s.MAY12) == {("Н4", SALES_HEAD, REVIEW)},
            "Начальник продаж не может утвердить план")
    # Две независимые проверки дали бы ошибочное «Да».
    is_head = any(person == actor and as_of(m, job, TITLE, s.MAY12) == HEAD
                  for job, person in s.appointments(m, s.MAY12).items())
    require(is_head and actor in employees(m, SALES, s.MAY12), "Нужны два назначения")
    require(not grounds(m, actor, APPROVE, SALES_PLAN, s.MAY12), "Смешались Н1 и Н3")
    require(not grounds(m, actor, APPROVE, SALES_PLAN, s.MAY13), "Замены без Р1 быть не должно")
    substitute(m)

    basic = {DRAFT, PRESENT}
    both = basic | {APPROVE, RETURN}
    print("Дата         Доставка                  Продажи")
    for day, delivery, sales in (
        (s.MAY12, both, basic), (s.MAY13, both, both), (s.MAY14, both, both),
        (s.MAY15, set(), both), (MAY19, set(), both), (MAY20, set(), basic),
    ):
        row = []
        for unit, expected in ((DELIVERY, delivery), (SALES, sales)):
            actual = rights(m, actor, unit, day)
            require(set(actual) == expected, f"{unit}, {day}. Получено {actual}")
            bundles = {b for paths in actual.values() for _, _, b in paths}
            row.append(" + ".join(sorted(bundles)) or "—")
        print(day, f"{row[0]:<25}", row[1])
        require(as_of(m, "Н3", TITLE, day) == SPECIALIST, "Изменена должность Иванова")

    for day in (s.MAY12, s.MAY13, MAY19, MAY20):
        paths = grounds(m, actor, DRAFT, SALES_PLAN, day)
        expected = {("Н3", SALES_STAFF, PREPARE)}
        if day in (s.MAY13, MAY19):
            expected.add(("Р1", SALES_HEAD, PREPARE))
        require(paths == expected, "Неверные основания подготовки")
        print(day, SALES_PLAN, DRAFT, sorted(paths))
    require(grounds(m, actor, APPROVE, DELIVERY_PLAN, s.MAY12) == {("Н1", DELIVERY_HEAD, REVIEW)},
            "Ожидалось основание Н1")
    require(grounds(m, actor, APPROVE, SALES_PLAN, s.MAY13) == {("Р1", SALES_HEAD, REVIEW)},
            "Ожидалось основание Р1")
    require(not grounds(m, actor, APPROVE, SALES_PLAN, MAY20), "Р1 закончилось")
    require(s.users(m) == {IVANOV}, "Изменился состав пользователей")
    require(set(rights(m, PETROV, SALES, s.MAY13)) == set(rights(m, actor, SALES, s.MAY13)),
            "13 мая у Петрова и Иванова должны совпасть действия в продажах")
    require(not grounds(m, actor, APPROVE, DELIVERY_PLAN, s.MAY15), "Н1 закончилось")
    require(grounds(m, PETROV, APPROVE, SALES_PLAN, s.MAY13) == {("Н4", SALES_HEAD, REVIEW)},
            "Р1 само по себе не прекращает Н4")


def personnel_changes():
    """В отдельной базе введём две границы по разным свойствам Н3."""
    m = Model()
    with closing(m.db):
        prepare(m)
        substitute(m)
        may21 = "2026-05-21"
        with m.change():
            m.register(MAY20, DATES)
            m.put("Н3", UNIT, DELIVERY, MAY20)
            m.register(may21, DATES)
            m.put("Н3", TITLE, HEAD, may21)
        require(grounds(m, IVANOV, APPROVE, SALES_PLAN, MAY19) == {("Р1", SALES_HEAD, REVIEW)},
                "Будущий перевод изменил права за 19 мая")
        require(IVANOV not in employees(m, SALES, MAY20), "После перевода остался в продажах")
        require(employees(m, DELIVERY, MAY20) == {IVANOV}, "Не попал в доставку")
        require(as_of(m, "Н3", TITLE, MAY20) == SPECIALIST, "Перевод изменил должность")
        require(not rights(m, IVANOV, DELIVERY, MAY20), "У специалиста доставки нет позиции")
        require(grounds(m, IVANOV, APPROVE, DELIVERY_PLAN, may21) == {("Н3", DELIVERY_HEAD, REVIEW)},
                "Не учли смену должности 21 мая")
        print("Перевод по Н3. 20 мая в доставке нет позиции, 21 мая —", DELIVERY_HEAD)


def change_bundle():
    """В отдельной базе снимем с одной позиции один из наборов прав."""
    m = Model()
    with closing(m.db):
        prepare(m)
        substitute(m)
        with m.change():
            m.db.execute("UPDATE fact SET v='Нет' WHERE x=? AND p='Назначен набор' AND ctx=?",
                         (SALES_HEAD, REVIEW))
        require((SALES_HEAD, "Р1") in positions(m, IVANOV, SALES, s.MAY13), "Потеряно Р1")
        for actor in (IVANOV, PETROV):
            require(set(rights(m, actor, SALES, s.MAY13)) == {DRAFT, PRESENT},
                    "Состав прав в продажах не изменился")
        require(grounds(m, IVANOV, APPROVE, DELIVERY_PLAN, s.MAY13) == {("Н1", DELIVERY_HEAD, REVIEW)},
                "Изменились права в доставке")
        print("Сняли «Рассмотрение» в продажах. Иванов и Петров могут только готовить план.")


if __name__ == "__main__":
    model = Model()
    with closing(model.db):
        run(model)
    personnel_changes()
    change_bundle()
