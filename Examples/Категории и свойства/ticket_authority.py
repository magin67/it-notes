"""№ 73. Решение о замене подписи на талоне. Один пансионат, один писатель.

Два прогона на новых копиях базы из опыта 2 к № 68. Участники и время
заданы условиями опыта. Распоряжения и решения после записи не меняются.
"""

import module_update as u
import ticket_requirements as t
from kitchen_orders import properties
from self_description import require
from storage import members
from ticket_labels import blocked, checked_update

HOUSE, DEPUTY, ADMIN = "Пансионат", "Заместитель", "Администратор"
ACTORS, TASKS = "Участники", "Поручения"
CHANGES, GRANTS = "Замены подписи", "Передачи права согласовать замену подписи"
CHECK, INSTALL = "Проверить талон", "Установить обновление"
CHANGE, GRANT, DECISION = "З1", "Р1", "С1"
SCOPE, PRINCIPAL, BASIS = "Какая замена", "От чьего имени", "Основание согласования"
BY, TO, START, END = "Кто передал", "Кому передал", "Действует с", "Действует до"
NOW = "2026-08-10 11:30"


def save_change(m, code, event):
    """Фиксируем именно то изменение, которое показала пробная установка."""
    require(event.action == t.ASK and event.feature == t.NAME, "Нужна замена подписи")
    m.register(code, CHANGES)
    for prop, value in event.details:
        m.put(code, prop, value)


def prepare(m, event):
    with m.change():
        for category in (ACTORS, TASKS, CHANGES, GRANTS):
            m.category(category)
        for actor in (HOUSE, t.PERSON, DEPUTY, ADMIN):
            m.register(actor, ACTORS)
        properties(m, TASKS, [("Кто поручил", ACTORS), ("Исполнитель", ACTORS),
                              (SCOPE, CHANGES)])
        properties(m, GRANTS, [(BY, ACTORS), (TO, ACTORS), (PRINCIPAL, ACTORS),
                               (START, "Строки"), (END, "Строки")])
        properties(m, t.DOCS, [(BASIS, GRANTS)])
        m.assign(GRANTS, SCOPE)
        m.assign(t.DOCS, SCOPE)
        m.assign(t.DOCS, PRINCIPAL)
        for prop, _ in event.details:
            m.assign(CHANGES, prop)
        save_change(m, CHANGE, event)
        for task, actor in ((CHECK, DEPUTY), (INSTALL, ADMIN)):
            m.register(task, TASKS)
            m.put(task, "Кто поручил", t.PERSON)
            m.put(task, "Исполнитель", actor)
            m.put(task, SCOPE, CHANGE)


def signer(m, change):
    return m.read(m.attr(m.read(change, t.LINK), t.FORM), t.SIGN)


def delegate(m, issuer, recipient, change):
    with m.change():
        require(issuer == signer(m, change) == t.PERSON, "Нет права передавать полномочие")
        m.register(GRANT, GRANTS)
        for prop, value in ((BY, issuer), (TO, recipient), (PRINCIPAL, HOUSE), (SCOPE, change),
                            (START, "2026-08-10 00:00"), (END, "2026-08-17 00:00")):
            m.put(GRANT, prop, value)


def basis(m, actor, principal, change, at):
    """В опыте только руководитель может действовать без передачи права."""
    require(principal == HOUSE, "Другая организация")
    require(change in members(m, CHANGES), "Неизвестная замена")
    manager = signer(m, change)
    if actor == manager:
        return None
    grants = [r for r in members(m, GRANTS)
              if m.read(r, BY) == manager and m.read(r, TO) == actor
              and m.read(r, PRINCIPAL) == principal and m.read(r, SCOPE) == change
              and m.read(r, START) <= at < m.read(r, END)]
    require(grants, "Нет полномочия согласовать замену")
    grant, = grants  # в опыте одно распоряжение
    return grant


def approve(m, actor, principal, change, at):
    # Имя действующего лица и время передаёт среда, текст замены берём из базы.
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        grant = basis(m, actor, principal, change, at)
        m.register(DECISION, t.DOCS)
        for prop, value in ((t.WHO, actor), (t.TIME, at), (PRINCIPAL, principal), (SCOPE, change)):
            m.put(DECISION, prop, value)
        if grant:
            m.put(DECISION, BASIS, grant)
        # Эти свойства нужны для истории применённых решений из № 68.
        for prop in (t.LINK, t.FEATURE, t.EDITION, t.TARGET, t.VER, t.OLD, t.SHOWN, t.NEW):
            m.put(DECISION, prop, m.read(change, prop))


def covers(m, decision, event):
    """Основание относится ко времени решения. Предмет сверяем с новой пробой."""
    if m.read(decision, t.USED) or m.read(decision, PRINCIPAL) != HOUSE:
        return False
    change = m.read(decision, SCOPE)
    if not all(m.read(decision, p) == m.read(change, p) == v for p, v in event.details):
        return False
    actor, at = m.read(decision, t.WHO), m.read(decision, t.TIME)
    return at and m.read(decision, BASIS) == basis(m, actor, HOUSE, change, at)


def install(m, actor):
    require(actor == ADMIN, "Нет права установки")
    before, initial = t.read_conditions(m), u.current(m)
    copy = m.read(t.BORIS, u.COPY, t.TODAY)

    def update(model):
        u.update(model, [u.PEOPLE2, u.FOOD2], author=actor, moment="2026-08-10 12:00")

    def examine():
        require(m.read(t.BORIS, u.COPY, t.TODAY) == copy, "Изменилась копия")
        for event in t.inspect(m, before, initial):
            require(event.action != t.STOP, "Несовместимое использование")
            if event.action != t.ASK:
                continue
            # Принимаем только ранее записанное решение на это же изменение.
            matches = [s for s in members(m, t.DOCS) if covers(m, s, event)]
            require(len(matches) == 1, f"Нет решения для {event.use}")
            m.put(matches[0], t.USED, u.current(m))

    def print_tickets():
        for use in members(m, t.USES):
            t.render(m, use)

    checked_update(m, update, examine, print_tickets)


def run(delegated):
    with t.example() as m:
        events = t.preview(m, t.P2)
        require([(e.use, e.action) for e in events] ==
                [(t.U1, t.WARN), (t.U2, t.ASK), (t.U3, t.WARN)], "Другие требования")
        face, = [e for e in events if e.action == t.ASK]
        prepare(m, face)
        if delegated:
            delegate(m, t.PERSON, DEPUTY, CHANGE)
        # Проверка из № 68 даст один и тот же отказ в обеих базах.
        blocked(m, lambda: t.approve(m, DECISION, face, DEPUTY), "Не тот согласующий")

        def submit():
            approve(m, DEPUTY, HOUSE, CHANGE, NOW)

        print("Б. Есть распоряжение" if delegated else "А. Только поручение")
        if delegated:
            submit()
            r = m.read(DECISION, BASIS)
            print(DECISION, m.read(DECISION, t.WHO), r, m.read(r, BY))
            require(r == GRANT and m.read(DECISION, t.WHO) == DEPUTY, "Утрачен автор или основание")
            install(m, ADMIN)
            require(m.read(DECISION, t.USED) == u.current(m), "Нет отметки о применении")
            require(m.attr(u.current(m), u.AUTHOR) == ADMIN, "Другой установщик")
        else:
            print(blocked(m, submit, "Нет полномочия"))
            print(blocked(m, lambda: install(m, ADMIN), "Нет решения для И2"))
            require(not members(m, t.DOCS), "Записано недопустимое решение")

        versions = u.versions(m)
        pair = versions["Лица"], versions[t.FOOD]
        require(pair == (("Л2", "П2") if delegated else ("Л1", "П1")), "Неверные версии")
        require(m.read(t.B, t.SIGN) == t.PERSON, "Заменили согласующего в макете")
        text, copy = t.render(m, t.U2), m.read(t.BORIS, u.COPY, t.TODAY)
        require(text == ("Обеденный стол 7" if delegated else "Номер стола 7"), "Ошибка печати")
        require("Номер стола 7" in copy, "Ошибка в копии")
        print(u.current(m), *pair, text)
        print("Выдано раньше", copy)


def test_limits():
    with t.example() as m:
        # На отдельной копии и лицевая сторона, и корешок требуют согласования.
        t.set_rule(m, t.U3, t.NAME, t.ASK)
        face, stub = [e for e in t.preview(m, t.P2) if e.action == t.ASK]
        prepare(m, face)
        with m.change():
            save_change(m, "З2", stub)
        delegate(m, t.PERSON, DEPUTY, CHANGE)
        blocked(m, lambda: delegate(m, DEPUTY, ADMIN, CHANGE), "Нет права передавать")
        blocked(m, lambda: approve(m, ADMIN, HOUSE, CHANGE, NOW), "Нет полномочия")
        blocked(m, lambda: approve(m, DEPUTY, "Лагерь", CHANGE, NOW), "Другая организация")
        blocked(m, lambda: approve(m, DEPUTY, HOUSE, "З2", NOW), "Нет полномочия")
        blocked(m, lambda: approve(m, DEPUTY, HOUSE, CHANGE, "2026-08-17 00:00"),
                "Нет полномочия")
        approve(m, DEPUTY, HOUSE, CHANGE, "2026-08-10 00:00")
        blocked(m, lambda: install(m, ADMIN), "Нет решения для И3")
        require(m.read(DECISION, t.USED) is None, "Ошибка при откате установки")
    with t.example() as m:
        face, = [e for e in t.preview(m, t.P2) if e.action == t.ASK]
        prepare(m, face)
        delegate(m, t.PERSON, DEPUTY, CHANGE)
        approve(m, DEPUTY, HOUSE, CHANGE, NOW)
        with m.change():
            m.db.execute("UPDATE other_facts SET v=2 WHERE x=? AND p=?", (t.B, t.REVIS))
        blocked(m, lambda: install(m, ADMIN), "Нет решения для И2")
    print("Проверены исполнитель, организация, срок, передача права, место и редакция бланка.")


if __name__ == "__main__":
    run(False)
    run(True)
    test_limits()
