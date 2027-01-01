"""№ 76. Один субъект, два способа входа и повторный приём на работу.

Учебная база УД в памяти. Состояние входов меняем по шагам. Служба входа
уже проверила имя, паролей и вызовов ИИ здесь нет. Даты в формате ГГГГ-ММ-ДД.
"""

from contextlib import closing

import _authority_paths
from self_description import Model, require
from storage import members


PEOPLE, AGENTS, SUBJECTS = "Физические лица", "ИИ-агенты", "Субъекты"
JOBS, TASKS, METHODS = "Назначения", "Поручения", "Способы входа в УД"
LOCAL, CORP, SERVICE = "Местный", "Через организацию", "Служебный"
IVANOV, AGENT, DELIVERY = "Ф17", "А1", "Служба доставки"
LOCAL_NAME, CORP_NAME, BOT_NAME = (LOCAL, "ivanov"), (CORP, "i.ivanov"), (SERVICE, "agent1")
MAY12, MAY13, MAY14, MAY15, JUNE1 = ("2026-05-12", "2026-05-13", "2026-05-14",
                                    "2026-05-15", "2026-06-01")


def prepare(m):
    with m.change():
        for category in (PEOPLE, AGENTS, SUBJECTS, JOBS, TASKS, METHODS, "Службы", "Ответы"):
            m.category(category)
        for method in (LOCAL, CORP, SERVICE):
            m.register(method, METHODS)
        for answer in ("Да", "Нет"):
            m.register(answer, "Ответы")
        m.register(DELIVERY, "Службы")
        for owner, prop, domain, *context in (
            (SUBJECTS, "Логин", "Строки", METHODS),
            (SUBJECTS, "Вход открыт", "Ответы", METHODS),
            (JOBS, "Физлицо", PEOPLE),
            (JOBS, "Начало", "Строки"),
            (JOBS, "Конец", "Строки"),
            (TASKS, "Исполнитель", SUBJECTS),
            (TASKS, "От чьего имени", "Службы"),
            (SUBJECTS, "Кто разрешил сдачу", "Службы", TASKS),
            (PEOPLE, "На срок назначения", JOBS, TASKS),
            (TASKS, "Сдал", SUBJECTS),
            (TASKS, "Дата сдачи", "Строки"),
            (TASKS, "Назначение при сдаче", JOBS),
        ):
            m.prop(prop, prop, domain)
            m.assign(owner, prop, *context)
        m.db.execute("CREATE UNIQUE INDEX login ON fact(ctx, v) WHERE p='Логин'")
        m.register(IVANOV, PEOPLE)
        m.include(IVANOV, SUBJECTS)
        m.register("Н1", JOBS)
        m.put("Н1", "Физлицо", IVANOV)
        m.put("Н1", "Начало", "2026-05-01")
        m.put("Н1", "Конец", MAY15)
        for task in ("П1", "П2"):
            m.register(task, TASKS)
            m.put(task, "Исполнитель", IVANOV)
            m.put(task, "От чьего имени", DELIVERY)
            m.put(IVANOV, "Кто разрешил сдачу", DELIVERY, task)
            m.put(IVANOV, "На срок назначения", "Н1", task)


def access(m, actor, identity, opened):
    """В одной базе у субъекта не более одного логина для каждого способа."""
    method, login = identity
    with m.change():
        if m.read(actor, "Логин", method) is None:
            m.put(actor, "Логин", login, method)
        require(m.read(actor, "Логин", method) == login, "Другой логин")
        m.db.execute("""INSERT INTO fact VALUES (?, 'Вход открыт', ?, ?)
                        ON CONFLICT(x,p,ctx) DO UPDATE SET v=excluded.v""",
                     (actor, method, "Да" if opened else "Нет"))


def entrances(m):
    """На входе уже подтверждённое имя. Ключ в этой базе — способ и логин."""
    result = {}
    for x in members(m, SUBJECTS):
        for method in members(m, METHODS):
            if m.read(x, "Вход открыт", method) == "Да":
                login = m.read(x, "Логин", method)
                require(login, "Для открытого входа требуется логин")
                result[method, login] = x
    return result


def users(m):
    return set(entrances(m).values())


def appointments(m, day):
    """Первый день входит в срок, день прекращения уже не входит."""
    return {n: m.read(n, "Физлицо") for n in members(m, JOBS)
            if m.read(n, "Начало") <= day
            and (m.read(n, "Конец") is None or day < m.read(n, "Конец"))}


def employees(m, day):
    return set(appointments(m, day).values())


def submit(m, task, identity, day):
    with m.change():
        actor = entrances(m).get(identity)
        if actor is None:
            return "Вход закрыт"
        if actor != m.read(task, "Исполнитель"):
            return "Другой исполнитель"
        if m.read(task, "Сдал") is not None:
            return "Результат уже сдан"
        grant = m.read(actor, "Кто разрешил сдачу", task)
        if not grant or grant != m.read(task, "От чьего имени"):
            return "Нет разрешения на сдачу"
        if m.fits(actor, PEOPLE):
            job = m.read(actor, "На срок назначения", task)
            if appointments(m, day).get(job) != actor:
                return "Нет действующего назначения по этому разрешению"
            m.put(task, "Назначение при сдаче", job)
        else:
            require(m.fits(actor, AGENTS), "Неизвестный вид исполнителя")
        m.put(task, "Сдал", actor)
        m.put(task, "Дата сдачи", day)
        return "Сдано"


def check(m, task, identity, day, expected):
    result = submit(m, task, identity, day)
    print(day, task, identity[0], "—", result)
    require(result == expected, f"{task}. Ожидалось «{expected}»")
    if result == "Сдано":
        require(m.read(task, "Сдал") == m.read(task, "Исполнитель"), "Другой автор")
        require(m.read(task, "Дата сдачи") == day, "Другая дата")
    else:
        require(m.read(task, "Сдал") is None, "Записана отклонённая сдача")


def compare_logins():
    """Два независимых опыта с П1 в день, когда открыты оба входа."""
    records = []
    for identity in (LOCAL_NAME, CORP_NAME):
        m = Model()
        with closing(m.db):
            prepare(m)
            access(m, IVANOV, LOCAL_NAME, True)
            access(m, IVANOV, CORP_NAME, True)
            require(submit(m, "П1", identity, MAY12) == "Сдано", "Способ входа изменил право")
            records.append(m.rows("SELECT p, ctx, v FROM fact WHERE x='П1' ORDER BY p, ctx"))
    require(records[0] == records[1], "Поручение зависит от способа входа")
    print("По записям П1 способы входа неразличимы.")


def two_appointments():
    """Вместо повторного приёма дадим Иванову второе назначение ещё при Н1."""
    m = Model()
    with closing(m.db):
        prepare(m)
        access(m, IVANOV, CORP_NAME, True)
        with m.change():
            m.register("Н3", JOBS)
            m.put("Н3", "Физлицо", IVANOV)
            m.put("Н3", "Начало", MAY12)
        print("Два назначения на 14 мая.", appointments(m, MAY14))
        require(appointments(m, MAY14) == {"Н1": IVANOV, "Н3": IVANOV}, "Нет двух назначений")
        require(employees(m, MAY14) == {IVANOV}, "Два назначения дали двух сотрудников")
        check(m, "П1", CORP_NAME, MAY14, "Сдано")
        require(m.read("П1", "Назначение при сдаче") == "Н1", "Потеряно основание сдачи")
        require(appointments(m, MAY15) == {"Н3": IVANOV}, "Должно остаться Н3")
        require(users(m) == employees(m, MAY15) == {IVANOV}, "Иванов должен быть в обоих списках")
        check(m, "П2", CORP_NAME, MAY15, "Нет действующего назначения по этому разрешению")


def run(m):
    prepare(m)
    access(m, IVANOV, LOCAL_NAME, True)
    require(users(m) == employees(m, MAY12) == {IVANOV}, "Списки должны совпасть")
    access(m, IVANOV, CORP_NAME, True)
    require(entrances(m) == {LOCAL_NAME: IVANOV, CORP_NAME: IVANOV}, "Разные субъекты")
    require(users(m) == {IVANOV}, "Два входа дали двух пользователей")
    print(MAY12, "Два способа входа.", entrances(m), "Пользователи", users(m))
    access(m, IVANOV, LOCAL_NAME, False)
    require(entrances(m) == {CORP_NAME: IVANOV}, "Должен остаться вход через организацию")
    check(m, "П1", LOCAL_NAME, MAY13, "Вход закрыт")
    access(m, IVANOV, CORP_NAME, False)
    require(not users(m) and employees(m, MAY13) == {IVANOV}, "Закрытие входа изменило штат")
    require(m.read("П1", "Исполнитель") == IVANOV, "Потерян исполнитель")
    check(m, "П1", CORP_NAME, MAY13, "Вход закрыт")
    access(m, IVANOV, CORP_NAME, True)
    check(m, "П1", CORP_NAME, MAY14, "Сдано")
    access(m, IVANOV, CORP_NAME, False)
    require(not employees(m, MAY15) and not users(m), "Проверьте границу Н1 и вход")

    with m.change():
        m.register("Н2", JOBS)
        m.put("Н2", "Физлицо", IVANOV)
        m.put("Н2", "Начало", JUNE1)
    require(employees(m, JUNE1) == {IVANOV} and not users(m), "Приём сам открыл вход")
    access(m, IVANOV, CORP_NAME, True)
    require(users(m) == employees(m, JUNE1) == {IVANOV}, "Списки вновь совпадают")
    check(m, "П2", CORP_NAME, JUNE1, "Нет действующего назначения по этому разрешению")
    with m.change():
        # Служба подтвердила сдачу П2 на срок Н2. Разрешение на П1 не трогаем.
        m.db.execute("UPDATE fact SET v='Н2' WHERE x=? AND p='На срок назначения' AND ctx='П2'",
                     (IVANOV,))
    check(m, "П2", CORP_NAME, JUNE1, "Сдано")
    for task, job, day in (("П1", "Н1", MAY14), ("П2", "Н2", JUNE1)):
        require(m.read(task, "Сдал") == IVANOV and m.read(task, "Дата сдачи") == day
                and m.read(task, "Назначение при сдаче") == job, "Неверная история")
        print(task, "сдал", m.read(task, "Сдал"), "по назначению", job)

    with m.change():
        m.register(AGENT, AGENTS)
        m.include(AGENT, SUBJECTS)
        m.register("П3", TASKS)
        m.put("П3", "Исполнитель", AGENT)
        m.put("П3", "От чьего имени", DELIVERY)
    access(m, AGENT, BOT_NAME, True)
    require(users(m) == {IVANOV, AGENT} and employees(m, JUNE1) == {IVANOV},
            "Агент должен быть только в списке пользователей")
    check(m, "П3", CORP_NAME, JUNE1, "Другой исполнитель")
    check(m, "П3", BOT_NAME, JUNE1, "Нет разрешения на сдачу")
    with m.change():
        m.put(AGENT, "Кто разрешил сдачу", DELIVERY, "П3")
    check(m, "П3", BOT_NAME, JUNE1, "Сдано")
    require(m.read("П3", "Назначение при сдаче") is None, "Появилось кадровое назначение")


if __name__ == "__main__":
    compare_logins()
    model = Model()
    with closing(model.db):
        run(model)
    two_appointments()
