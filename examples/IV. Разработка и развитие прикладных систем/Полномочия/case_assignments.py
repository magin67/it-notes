"""№ 78. Кто кому вправе дать поручение. Учебная база УД на 20 мая.

Сравниваем отбор исполнителей и проверку при записи. Одна организация,
субъекты команд уже установлены. Вызова модели ИИ нет.
"""

from contextlib import closing

import _authority_paths
import department_rights as d
import subject_links as s
from self_description import Model, require
from storage import members


DAY = d.MAY20
IVANOV, PETROV, SMIRNOVA, ORLOVA, AGENT = d.IVANOV, d.PETROV, "Ф19", "Ф20", s.AGENT
CASES, KINDS = "Дела", "Виды работ"
FAIR, CATALOG = "Д1", "Д2"
CHECK, EDIT = "Сверить реквизиты", "Исправить оригинал"
CURATOR, EXECUTOR = "Куратор", "Входит в исполнители"
ORIGINAL, MANAGER = "Ответственный за оригинал", "Непосредственный руководитель"
ADS, COMPANY = "Реклама", "Организация"
SMIRNOVA_LOGIN = (s.CORP, "smirnova")


def prepare(m):
    d.prepare(m)
    d.substitute(m)
    with m.change():
        m.category(CASES)
        m.category(KINDS)
        m.register(CHECK, KINDS)
        m.register(EDIT, KINDS)
        m.register(COMPANY, "Службы")
        m.register(ADS, d.DIVISIONS)
        for actor, category in ((SMIRNOVA, s.PEOPLE), (ORLOVA, s.PEOPLE), (AGENT, s.AGENTS)):
            m.register(actor, category)
            m.include(actor, s.SUBJECTS)
        for job, person, title in (("Н5", SMIRNOVA, d.SPECIALIST), ("Н6", ORLOVA, d.HEAD)):
            m.register(job, s.JOBS)
            m.put(job, "Физлицо", person)
            m.put(job, "Начало", d.MAY1)
            m.put(job, d.UNIT, ADS, d.MAY1)
            m.put(job, d.TITLE, title, d.MAY1)
        for owner, prop, domain, *context in (
            (s.JOBS, MANAGER, s.PEOPLE),
            (CASES, CURATOR, s.SUBJECTS),
            (CASES, EXECUTOR, "Ответы", s.SUBJECTS),
            (CASES, ORIGINAL, s.JOBS),
            (s.TASKS, "Дело", CASES),
            (s.TASKS, "Вид работы", KINDS),
            (s.TASKS, "Кто поручил", s.SUBJECTS),
            (s.TASKS, "Кто принимает", s.SUBJECTS),
            (s.TASKS, "Кто принял", s.SUBJECTS),
        ):
            m.prop(prop, prop, domain)
            m.assign(owner, prop, *context)
        m.assign(CASES, d.UNIT)
        m.put("Н3", MANAGER, PETROV)
        m.put("Н5", MANAGER, ORLOVA)
        for case, curator, colleague in ((FAIR, IVANOV, PETROV), (CATALOG, PETROV, IVANOV)):
            m.register(case, CASES)
            m.put(case, d.UNIT, d.SALES)
            m.put(case, CURATOR, curator)
            m.put(case, ORIGINAL, "Н5")
            for actor in (colleague, SMIRNOVA, AGENT):
                m.put(case, EXECUTOR, "Да", actor)
    s.access(m, PETROV, (s.CORP, "petrov"), True)
    s.access(m, ORLOVA, (s.CORP, "orlova"), True)
    s.access(m, SMIRNOVA, SMIRNOVA_LOGIN, True)
    s.access(m, AGENT, s.BOT_NAME, True)


def executors(m, case):
    return {x for x in members(m, s.SUBJECTS) if m.read(case, EXECUTOR, x) == "Да"}


def allowed(m, case, kind):
    """Допустимые пары (кто поручает, кому) для одного дела и вида работы."""
    curator = m.read(case, CURATOR)
    if not curator:
        return set()
    if kind == CHECK:
        return {(curator, x) for x in executors(m, case)}
    if kind == EDIT:
        job = m.read(case, ORIGINAL)
        actor = s.appointments(m, DAY).get(job)
        if actor in executors(m, case):
            manager = m.read(job, MANAGER)
            if manager:
                return {(manager, actor)}
    return set()


def recipients(m, issuer, case, kind):
    return {x for who, x in allowed(m, case, kind) if who == issuer}


def issue(m, task, issuer, actor, case, kind):
    """Даже при копировании готового поручения проверяем всю пару заново."""
    with m.change():
        if (issuer, actor) not in allowed(m, case, kind):
            return False
        reviewer = m.read(case, CURATOR)
        require(reviewer, "Некому принимать результат")
        m.register(task, s.TASKS)
        m.put(task, "Дело", case)
        m.put(task, "Вид работы", kind)
        m.put(task, "От чьего имени", COMPANY)
        m.put(task, "Кто поручил", issuer)
        m.put(task, "Исполнитель", actor)
        m.put(task, "Кто принимает", reviewer)
    return True


def accept(m, task, reviewer):
    """Проверяем, кто может зарегистрировать приёмку уже сданной работы."""
    with m.change():
        if (m.read(task, "Кто принимает") != reviewer or not m.read(task, "Сдал")
                or m.read(task, "Кто принял") is not None):
            return False
        m.put(task, "Кто принял", reviewer)
    return True


def check_pairs():
    """Сверяем отбор и запись с заранее выписанными парами на отдельной базе."""
    m = Model()
    with closing(m.db):
        prepare(m)
        expected = {
            (FAIR, CHECK): {(IVANOV, SMIRNOVA), (IVANOV, AGENT), (IVANOV, PETROV)},
            (CATALOG, CHECK): {(PETROV, SMIRNOVA), (PETROV, AGENT), (PETROV, IVANOV)},
            (FAIR, EDIT): {(ORLOVA, SMIRNOVA)},
            (CATALOG, EDIT): {(ORLOVA, SMIRNOVA)},
        }
        actors = members(m, s.SUBJECTS)
        require(set(actors) == s.users(m) == {IVANOV, PETROV, SMIRNOVA, ORLOVA, AGENT},
                "Нужны пять субъектов")
        require(AGENT not in s.employees(m, DAY), "Агента приняли в штат")
        require(d.employees(m, ADS, DAY) == {SMIRNOVA, ORLOVA}, "Отдел рекламы")
        require(d.employees(m, d.SALES, DAY) == {IVANOV, PETROV}, "Отдел продаж")
        checked = written = 0
        for (case, kind), pairs in expected.items():
            print(case, kind, sorted(allowed(m, case, kind)))
            require((executors(m, case) | {m.read(case, CURATOR)}) == set(actors) - {ORLOVA},
                    "Состав участников изменился")
            for issuer in actors:
                options = recipients(m, issuer, case, kind)
                require(options == {x for who, x in pairs if who == issuer}, "Ошибка отбора")
                for actor in actors:
                    checked += 1
                    task = f"Проверка {checked}"
                    ok = issue(m, task, issuer, actor, case, kind)
                    require(ok == ((issuer, actor) in pairs), f"Ошибка записи {case}, {kind}")
                    require(ok == m.fits(task, s.TASKS), "Осталось отклонённое поручение")
                    if ok:
                        written += 1
                        reviewer = IVANOV if case == FAIR else PETROV
                        require(m.read(task, "Кто принимает") == reviewer, "Ошибка приёмки")
        require((checked, written) == (100, 8), "Неполный перебор")
        print("Проверено", checked, "разрешено", written, "отказов", checked - written)


def run(m):
    prepare(m)
    require(m.read("Н3", MANAGER) == PETROV, "Кто руководит Ивановым")
    require(PETROV in recipients(m, IVANOV, FAIR, CHECK), "Сверка для своего начальника")
    require(issue(m, "П4", IVANOV, SMIRNOVA, FAIR, CHECK), "Сверка для выставки")
    # Копируем П4. В первой попытке меняем только дело, во второй — только вид работы.
    original = tuple(m.db.iterdump())
    for case, kind in ((CATALOG, CHECK), (FAIR, EDIT)):
        ok = issue(m, "Копия", IVANOV, m.read("П4", "Исполнитель"), case, kind)
        require(not ok and tuple(m.db.iterdump()) == original, "Ошибка при копировании П4")
    print("Обе копии П4 отклонены. Записи не изменились.")

    require(issue(m, "П5", ORLOVA, SMIRNOVA, FAIR, EDIT), "Правка для выставки")
    require(issue(m, "П6", IVANOV, AGENT, FAIR, CHECK), "Сверка агентом")
    require(not accept(m, "П5", IVANOV), "Работа ещё не сдана")
    require(s.submit(m, "П6", s.BOT_NAME, DAY) == "Нет разрешения на сдачу",
            "Выдача поручения сама разрешила сдачу")

    # Организация отдельно разрешает исполнителям сдать работу по этим поручениям.
    with m.change():
        for task in ("П4", "П5", "П6"):
            actor = m.read(task, "Исполнитель")
            m.put(actor, "Кто разрешил сдачу", COMPANY, task)
            if actor == SMIRNOVA:
                m.put(actor, "На срок назначения", "Н5", task)
    print("Поручение | Кто поручил | Кто сдал | Кто принял")
    for task, login in (("П4", SMIRNOVA_LOGIN), ("П5", SMIRNOVA_LOGIN), ("П6", s.BOT_NAME)):
        require(s.submit(m, task, login, DAY) == "Сдано", "Результат не сдан")
        require(not accept(m, task, ORLOVA), "Орлова не куратор выставки")
        require(not accept(m, task, AGENT), "Агент не куратор выставки")
        require(accept(m, task, IVANOV), "Результат должен принять Иванов")
        print(task, m.read(task, "Кто поручил"), m.read(task, "Сдал"),
              m.read(task, "Кто принял"), sep=" | ")


if __name__ == "__main__":
    check_pairs()
    model = Model()
    with closing(model.db):
        run(model)
