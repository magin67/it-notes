"""№ 79. Учебная база УД. Два способа описать права и обязанности.

Данные о делах и поручениях берём из опыта № 78. Для каждой настройки
открываем отдельную базу SQLite в памяти. Проверяем сдачу и первое решение.
Все сроки включают указанный день. Новое поручение после возврата не создаём.
"""

from contextlib import closing
from datetime import date, timedelta

import _authority_paths
import case_assignments as c
from self_description import Model, require
from storage import members


PROPS, ROLES = "Свойства", "Роли"
SUBJECTS, JOBS, CASES = "Субъекты", "Поручения", "Дела"
DOCS, EVENTS, DAYS = "Документы", "События создания", "Даты"
STATES, ACTIONS, SETS, DUTIES = "Состояния", "Действия", "Наборы прав", "Обязанности"
AUTHOR, CURATOR, EXECUTOR = "Автор документа", "Куратор дела", "Исполнитель поручения"
VIA, RIGHTS, DUTY = "Через свойство", "Набор прав", "Обязанность"
OPEN, SENT, DECIDED = "Выдано", "Сдано", "Решение записано"
SUBMIT, ACCEPT, RETURN = "Сдать результат", "Принять", "Вернуть на доработку"
REVIEW = "Рассмотреть результат"
TODAY = c.DAY
DEADLINE = (date.fromisoformat(TODAY) + timedelta(days=2)).isoformat()
ROUTE = {AUTHOR: "Роль автора", CURATOR: "Роль куратора", EXECUTOR: "Роль исполнителя"}


class WorkModel(Model):
    def read(self, x, p, context="()"):
        if p == AUTHOR:
            self.check_context(x, p, context)
            event = super().read(x, "Создание")
            return super().read(event, "Кто создал") if event else None
        return super().read(x, p, context)


def assignments():
    """К поручению П5 по выставке добавляем такую же правку по каталогу."""
    m = Model()
    with closing(m.db):
        c.prepare(m)
        result = []
        for task, case in (("П5", c.FAIR), ("П7", c.CATALOG)):
            require(c.issue(m, task, c.ORLOVA, c.SMIRNOVA, case, c.EDIT), "Поручение отклонено")
            # Значение «Кто принимает» из № 78 не копируем. Получим его заново.
            result.append((task, m.read(task, "Дело"), m.read(case, c.CURATOR),
                           m.read(task, "Исполнитель"), m.read(task, "От чьего имени")))
        return result


def prepare(m, rows, with_roles, allow_author, same_author=False):
    """В первом варианте владельцы настроек — сами свойства. Во втором — роли."""
    with m.change():
        for category in (SUBJECTS, JOBS, CASES, DOCS, EVENTS, DAYS, STATES, ACTIONS, SETS, DUTIES):
            m.category(category)
        for category, values in (
            (SUBJECTS, (c.IVANOV, c.PETROV, c.SMIRNOVA, c.ORLOVA, c.AGENT)),
            (DAYS, (TODAY, DEADLINE)), (STATES, (OPEN, SENT, DECIDED)),
            (ACTIONS, (SUBMIT, ACCEPT, RETURN)), (SETS, ("Сдача", "Рассмотрение")),
            (DUTIES, ("Сдать работу", REVIEW)),
        ):
            for value in values:
                m.register(value, category)

        if with_roles:
            m.category(ROLES)
            m.prop(VIA, VIA, PROPS)
            m.assign(ROLES, VIA)
        owner = ROLES if with_roles else PROPS
        for domain, prop, value_type, *context in (
            (JOBS, "Дело", CASES), (JOBS, "Документ", DOCS), (JOBS, EXECUTOR, SUBJECTS),
            (JOBS, "От чьего имени", "Строки"), (JOBS, "Сдать до", DAYS),
            (JOBS, "Сдал", SUBJECTS), (JOBS, "Дата сдачи", DAYS),
            (JOBS, "Решение", ACTIONS), (JOBS, "Кто решил", SUBJECTS),
            (DOCS, "Создание", EVENTS), (EVENTS, "Кто создал", SUBJECTS),
            (DOCS, AUTHOR, SUBJECTS), (CASES, CURATOR, SUBJECTS, DAYS),
            (owner, RIGHTS, SETS, STATES), (owner, DUTY, DUTIES, STATES),
            (SETS, "Входит действие", "Строки", ACTIONS),
        ):
            m.prop(prop, prop, value_type)
            m.assign(domain, prop, *context)
        if with_roles:
            for prop, role in ROUTE.items():
                m.register(role, ROLES)
                m.put(role, VIA, prop)

        for bundle, actions in (("Сдача", (SUBMIT,)), ("Рассмотрение", (ACCEPT, RETURN))):
            for action in actions:
                m.put(bundle, "Входит действие", "Да", action)
        rules = [(EXECUTOR, OPEN, RIGHTS, "Сдача"), (EXECUTOR, OPEN, DUTY, "Сдать работу"),
                 (CURATOR, SENT, RIGHTS, "Рассмотрение"), (CURATOR, SENT, DUTY, REVIEW)]
        if allow_author:
            rules.append((AUTHOR, SENT, RIGHTS, "Рассмотрение"))
        for prop, state, field, value in rules:
            m.put(ROUTE[prop] if with_roles else prop, field, value, state)

        authors = {c.FAIR: ("Л1", c.PETROV), c.CATALOG: ("Л2", c.IVANOV)}
        for task, case, curator, executor, principal in rows:
            doc, author = authors[case]
            event = "Создание " + doc
            m.register(case, CASES)
            m.put(case, CURATOR, curator, TODAY)
            m.register(event, EVENTS)
            m.put(event, "Кто создал", curator if same_author else author)
            m.register(doc, DOCS)
            m.put(doc, "Создание", event)
            m.register(task, JOBS)
            m.put(task, "Дело", case)
            m.put(task, "Документ", doc)
            m.put(task, EXECUTOR, executor)
            m.put(task, "От чьего имени", principal)
            m.put(task, "Сдать до", TODAY)


def configured_properties(m):
    """Список для формы настройки без отдельного справочника ролей."""
    return {prop for prop in members(m, PROPS)
            if any(m.read(prop, field, state) is not None
                   for state in members(m, STATES) for field in (RIGHTS, DUTY))}


def participant(m, task, prop):
    """Кому адресовано правило. Сохраняем владельца, свойство и контекст."""
    if prop == AUTHOR:
        basis = (m.read(task, "Документ"), prop, "()")
    elif prop == CURATOR:
        basis = (m.read(task, "Дело"), prop, m.read(task, "Дата сдачи"))
    else:
        require(prop == EXECUTOR, "Нет способа определить участника")
        basis = (task, prop, "()")
    return m.read(*basis), basis


def evaluate(m, task):
    """Вычисляем разрешённые действия с основаниями и обязанности со сроками."""
    rights, duties = {}, set()
    require(m.read(task, "От чьего имени") == c.COMPANY, "Другая организация")
    day = m.read(task, "Дата сдачи")
    state = SENT if day else OPEN
    if m.read(task, "Решение"):
        state = DECIDED
    due = m.read(task, "Сдать до")
    if day:
        due = (date.fromisoformat(day) + timedelta(days=2)).isoformat()
    domain = ROLES if m.fits(ROLES, "Категории") else PROPS
    for owner in members(m, domain):
        bundle = m.read(owner, RIGHTS, state)
        duty = m.read(owner, DUTY, state)
        if not (bundle or duty):
            continue
        prop = m.read(owner, VIA) if domain == ROLES else owner
        actor, basis = participant(m, task, prop)
        require(actor, "Не определён участник")
        if bundle:
            for action in members(m, ACTIONS):
                if m.read(bundle, "Входит действие", action) == "Да":
                    rights.setdefault((actor, action), set()).add(basis)
        if duty:
            duties.add((actor, duty, due, basis))
    return rights, duties


def perform(m, task, actor, action):
    """До первого решения. Новый цикл после возврата здесь не рассматриваем."""
    with m.change():
        rights, _ = evaluate(m, task)
        if (actor, action) not in rights:
            return False
        if action == SUBMIT:
            m.put(task, "Сдал", actor)
            m.put(task, "Дата сдачи", TODAY)
        else:
            m.put(task, "Решение", action)
            m.put(task, "Кто решил", actor)
    return True


def trial(rows, with_roles, allow_author, same_author):
    m = WorkModel()
    answers = []
    with closing(m.db):
        prepare(m, rows, with_roles, allow_author, same_author)
        require(m.fits(ROLES, "Категории") == with_roles, "Неверный состав категорий")
        if not with_roles:
            configured = {CURATOR, EXECUTOR}
            if allow_author:
                configured.add(AUTHOR)
            require(configured_properties(m) == configured, "Неверный список свойств с правилами")
        for task, case, doc, curator, author in (
            ("П5", "Д1", "Л1", c.IVANOV, c.PETROV),
            ("П7", "Д2", "Л2", c.PETROV, c.IVANOV),
        ):
            if same_author:
                author = curator
            require(m.read(doc, AUTHOR) == author, "Неверно определён автор")
            first = evaluate(m, task)
            by_task = (task, EXECUTOR, "()")
            require(first == ({(c.SMIRNOVA, SUBMIT): {by_task}},
                              {(c.SMIRNOVA, "Сдать работу", TODAY, by_task)}),
                    "До сдачи работа поручена Смирновой")
            require(not perform(m, task, curator, ACCEPT), "Приняли несданную работу")
            require(perform(m, task, c.SMIRNOVA, SUBMIT), "Смирнова не смогла сдать работу")
            after = evaluate(m, task)
            by_case = (case, CURATOR, TODAY)
            expected = {(curator, action): {by_case} for action in (ACCEPT, RETURN)}
            if allow_author:
                for action in (ACCEPT, RETURN):
                    expected.setdefault((author, action), set()).add((doc, AUTHOR, "()"))
            require(after == (expected, {(curator, REVIEW, "2026-05-22", by_case)}),
                    "Не совпали права, основания или обязанность")
            if not with_roles:
                print(task, "могут принять или вернуть", sorted({x for x, a in after[0]}),
                      "обязан рассмотреть", curator, "до", DEADLINE,
                      "оснований у куратора", len(after[0][curator, ACCEPT]))
            require(not perform(m, task, c.SMIRNOVA, ACCEPT), "Исполнитель принял свою работу")
            if not allow_author:
                require(not perform(m, task, author, ACCEPT), "Автору это право ещё не дали")
            actor = author if allow_author else curator
            decision = ACCEPT if task == "П5" else RETURN
            require(perform(m, task, actor, decision), "Решение отклонено")
            last = evaluate(m, task)
            require(last == ({}, set()), "Рассмотренное поручение осталось в списке")
            require(not perform(m, task, curator, RETURN), "Уже принято решение")
            answers.append((first, after, last, m.read(task, "Кто решил"), m.read(task, "Решение")))
    return answers


if __name__ == "__main__":
    source = assignments()
    for label, allow, same in (("Принимает куратор", False, False),
                               ("Право есть и у автора", True, False),
                               ("Куратор сам создал документ", True, True)):
        print(label)
        direct = trial(source, False, allow, same)
        separate = trial(source, True, allow, same)
        require(direct == separate, "Варианты дали разные ответы")
    print("По свойствам и через категорию «Роли» получены одинаковые ответы.")
