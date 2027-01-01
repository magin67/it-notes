"""Приложение к № 68. Опыт 2. Три использования одного свойства.

Запуск — python -X utf8 ticket_requirements.py. SQLite в памяти, один писатель.
П2 — переход из № 65. Каждый из остальных переходов начинаем с П1.
Проверяем только объявленные использования полей.
"""

from contextlib import contextmanager
from dataclasses import dataclass
from itertools import combinations

import _module_paths
import module_update as u
import module_delivery as d
from kitchen_orders import properties
from storage import attribute, members
from projections import projection, project, record
from self_description import require
from shared_people import TABLE_NO, FOOD, EDITIONS
from ticket_labels import blocked, checked_update
from lunch import BORIS, TODAY, PEOPLE, DAYS, KITCHEN

A, B = u.FORM, "Утверждённый талон"
U1, U2, U3 = "И1", "И2", "И3"
USES, FEATURES, MODES = "Использования свойств", "Характеристики обращения", "Реакции поля"
FORM, SLOT, PROP, OWNER = "И.Бланк", "И.Место", "И.Свойство", "И.Владельцы"
OUT, SHAPES, TEXT, SECTOR = "И.Вывод", "Способы печати", "Вывести текст", "Вычислить сектор"
CHARACTERISTICS = ("С.Имя", "С.Тип", "Контекст назначения")
NAME, KIND, CTX = CHARACTERISTICS
RULE, ACCEPT, WARN, ASK, STOP = ("Реакция на изменение", "Принять", "Предупредить",
                                  "Согласовать", "Запретить")
START, LOCAL = "Утверждено при вводе поля", "Подпись поля на бланке"
BIND, ARGS = "Откуда взять контекст", "Способы передачи контекста"
DAY, LUNCH = "День талона", "Обед этого дня"
MEALS, M1, M2 = "Приёмы пищи по дням", "Д1.Обед", "Д1.Ужин"
REVIS, SIGN = "Редакция макета", "Согласующий макета"
PERSON = "Руководитель пансионата"
DOCS, USED, WHO, TIME = "Согласования изменений", "Применено", "Кто согласовал", "Когда согласовали"
LINK, FEATURE, EDITION, TARGET = "Какое использование", "Что меняется", "Состав до", "Предложенные версии"
VER, OLD, SHOWN, NEW = "Редакция при согласовании", "Было принято", "Сейчас на форме", "Станет"

# И2 и И3 принадлежат одному бланку и используют одну ссылку TABLE_NO.
# Условие не зависит от позиции строки в этом списке.
SETUP = {
    U1: (A, "Рабочая часть", TEXT, False, (WARN, ACCEPT, STOP)),
    U2: (B, "Лицевая сторона", TEXT, True, (ASK, ASK, ASK)),
    U3: (B, "Корешок", SECTOR, True, (WARN, STOP, WARN)),
}


def add_schema(m):
    # Проекция № 21 над уже существующей таблицей назначений из № 19.
    # Владелец проекции — свойство, контекст — категория его владельцев.
    src = "Назначения свойств"
    record(m, src, "НС.", {"c": "Категории", "p": "Свойства", "ctx_type": "Категории"},
           keys=("c", "p"))
    m.put(src, "Таблица", "assignment", "У1")
    projection(m, CTX, src, "НС.p", "НС.ctx_type", "НС.c")
    m.include(CTX, "Однозначные проекции")
    m.category(FEATURES)
    for x in CHARACTERISTICS:
        m.include(x, FEATURES)    # два атрибута и проекция участвуют на равных
    for cat, values in [(MODES, (ACCEPT, WARN, ASK, STOP)), (SHAPES, (TEXT, SECTOR)),
                        (ARGS, (DAY, LUNCH)), (USES, ()), (DOCS, ())]:
        m.category(cat)
        for x in values:
            m.register(x, cat)
    for code, t in [(FORM, u.FORMS), (SLOT, "Строки"), (PROP, "Свойства"),
                    (OWNER, "Категории"), (OUT, SHAPES)]:
        attribute(m, USES, code, code[2:], t)
    properties(m, USES, [(RULE, MODES, FEATURES), (BIND, ARGS, "Категории"),
                         (START, "Строки", FEATURES), (LOCAL, "Строки")])
    properties(m, u.FORMS, [(REVIS, "Целые"), (SIGN, "Строки")])
    # Значения сравнения — текст подписи либо снимок внешнего кода категории.
    properties(m, DOCS, [(LINK, USES), (FEATURE, FEATURES), (EDITION, EDITIONS),
                         (TARGET, "Строки"), (VER, "Целые"), (WHO, "Строки"),
                         (TIME, "Строки"), (OLD, "Строки"), (SHOWN, "Строки"),
                         (NEW, "Строки"), (USED, EDITIONS)])


def description(m, x):
    p, c = m.attr(x, PROP), m.attr(x, OWNER)
    contexts = project(m, CTX, p, c)
    require(len(contexts) == 1, f"{x}: не найдено назначение {p} для {c}")
    local = m.read(x, LOCAL)
    return {NAME: m.attr(p, NAME) if local is None else local,
            KIND: m.attr(p, KIND), CTX: contexts[0]}


def define(m, uses):
    with m.change():
        add_schema(m)
        m.register(B, u.FORMS)
        for form in (A, B):
            m.put(form, REVIS, 1)
            m.put(form, SIGN, PERSON)
        # Второму назначению того же свойства не требуется день.
        m.assign(KITCHEN.table, TABLE_NO)
        # Календарь дан заранее. На один день два разных приёма пищи.
        m.category(MEALS)
        for meal in (M1, M2):
            m.register(meal, MEALS)
        properties(m, DAYS, [("Обед по календарю", MEALS)])
        m.put(TODAY, "Обед по календарю", M1)
        for x in uses:
            form, place, output, knows_lunch, modes = SETUP[x]
            m.register(x, USES)
            for key, value in [(FORM, form), (SLOT, place), (PROP, TABLE_NO),
                               (OWNER, PEOPLE), (OUT, output)]:
                m.field(x, key, value)
            m.put(x, BIND, DAY, DAYS)
            if knows_lunch:
                m.put(x, BIND, LUNCH, MEALS)
            existing = description(m, x)
            for feature, mode in zip(CHARACTERISTICS, modes):
                m.put(x, RULE, mode, feature)
                m.put(x, START, existing[feature], feature)


@contextmanager
def example(uses=(U1, U2, U3)):
    with d.catalog() as source, u.client(source, d.HOUSE) as m:
        define(m, uses)
        yield m


def incompatible(m, x, feature, value):
    """Условия выполнимости независимы от согласования с пользователем."""
    if feature == KIND:
        if m.attr(x, OUT) == SECTOR and value != "Целые":
            return "формула сектора требует целого номера"
        if value not in ("Целые", "Строки"):
            return "неизвестный способ вывода"
    if feature == CTX:
        if (value, m.read(x, BIND, value)) not in ((DAYS, DAY), (MEALS, LUNCH)):
            return "бланк не передаёт нужный контекст"
    return ""


def render(m, x, person=BORIS, day=TODAY):
    info = description(m, x)
    for feature in (KIND, CTX):
        reason = incompatible(m, x, feature, info[feature])
        require(not reason, reason)
    method = m.read(x, BIND, info[CTX])
    arg = day if method == DAY else m.read(day, "Обед по календарю")
    require(arg is not None, "Календарь не определяет обед")
    number = m.read(person, m.attr(x, PROP), arg)
    require(number is not None, "Не задан стол для этого приёма пищи")
    part = f"{info[NAME]} {number}"
    if m.attr(x, OUT) == SECTOR:
        part += f" · Сектор {(number - 1) // 4 + 1}"
    return part


# В П2 берём программу обновления № 65 без изменений. Остальные предложения
# проверяют тот же вопрос для других изменений, каждое на исходной П1.
P2, PT, PC, ALL, OTHER = "П2", "ПТ", "ПК", "ПВ", "ПЗ"


def candidate(m, release):
    if release == P2:
        return u.update(m, [u.PEOPLE2, u.FOOD2], moment="2026-08-10 12:00")
    require(release in (PT, PC, ALL, OTHER), "Неизвестный опыт")
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        versions = u.versions(m)
        require(versions[FOOD] == "П1", "Нужна исходная версия П1")
        previous = u.current(m)
        added = {}
        if release == ALL:
            u.set_caption(m, u.NEW_LABEL)
        if release in (PT, ALL):
            m.db.execute("UPDATE field SET v='Строки' WHERE x=? AND a=?", (TABLE_NO, KIND))
            m.db.execute("UPDATE other_facts SET v=CAST(v AS TEXT) WHERE p=?", (TABLE_NO,))
        if release in (PC, ALL):
            m.db.execute("UPDATE assignment SET ctx_type=? WHERE p=? AND c=?",
                         (MEALS, TABLE_NO, PEOPLE))
            added[MEALS] = FOOD
            # В этом пансионате раньше рассаживали только на обед.
            # Каждую исходную запись переносим ровно на один приём пищи.
            for person, day in m.rows("SELECT x,ctx FROM fact WHERE p=?", TABLE_NO):
                lunch = m.read(day, "Обед по календарю")
                require(lunch is not None, "Неизвестно, на какой обед перенести назначение")
                m.db.execute("UPDATE other_facts SET ctx=? WHERE x=? AND p=? AND ctx=?",
                             (lunch, person, TABLE_NO, day))
            m.put(BORIS, TABLE_NO, "12" if release == ALL else 12, M2)
        if release == OTHER:
            m.db.execute("UPDATE assignment SET ctx_type=? WHERE p=? AND c=?",
                         (DAYS, TABLE_NO, KITCHEN.table))
        u.add_version(m, FOOD, release, "П1")
        versions[FOOD] = release
        m.put(TABLE_NO, u.CAPTION, m.attr(TABLE_NO, NAME), release)
        edition = "Проба " + release
        u.record(m, edition, previous, added, versions, u.methods(m, previous),
                 "Установщик", "2026-08-10 12:00")
        u.check_target(m, edition)
        return edition


def reference(m, x, feature):
    """Последнее действующее согласование по этому полю и этой характеристике."""
    rev = m.read(m.attr(x, FORM), REVIS)
    accepted = {}
    for code in members(m, DOCS):
        edition = m.read(code, USED)
        if (edition and m.read(code, LINK) == x and m.read(code, FEATURE) == feature
                and m.read(code, VER) == rev):
            require(edition not in accepted, "Два решения для одного изменения")
            accepted[edition] = m.read(code, NEW)
    edition = u.current(m)
    while edition:
        if edition in accepted:
            return accepted[edition]
        edition = m.read(edition, u.PREVIOUS)
    value = m.read(x, START, feature)
    require(value is not None, "Нет исходного утверждения")
    return value


@dataclass(frozen=True)
class Finding:
    use: str
    feature: str
    mode: str
    reason: str
    details: tuple

    @property
    def action(self):
        return STOP if self.reason else self.mode


def read_conditions(m, describe=description):
    """Одна строка на использование и значимую для него характеристику."""
    rows = {}
    slots = set()
    for x in members(m, USES):
        consumer, place = m.attr(x, FORM), m.attr(x, SLOT)
        require((consumer, place) not in slots, f"Повтор места «{place}» у «{consumer}»")
        slots.add((consumer, place))
        for feature, value in describe(m, x).items():
            mode = m.read(x, RULE, feature)
            require(mode in (ACCEPT, WARN, ASK, STOP), f"{x}: не задана реакция для {feature}")
            base = reference(m, x, feature) if mode == ASK else value
            rows[x, feature] = (mode, base, value, m.read(consumer, REVIS))
    return rows


def inspect(m, before, initial, describe=description, check=incompatible):
    """Потребители в опыте остаются прежними. Поставщик меняет свои описания."""
    after = read_conditions(m, describe)
    require(before.keys() == after.keys(), "Изменился состав проверяемых условий")
    target = repr(sorted(u.versions(m).items()))
    events = []
    for (x, feature), (mode, base, shown, revision) in before.items():
        mode2, _, new, rev2 = after[x, feature]
        require((mode, revision) == (mode2, rev2), "Изменены условия самого потребителя")
        reason = check(m, x, feature, new)
        if base != new or reason:
            details = ((LINK, x), (FEATURE, feature), (EDITION, initial), (TARGET, target),
                       (VER, revision), (OLD, base), (SHOWN, shown), (NEW, new))
            events.append(Finding(x, feature, mode, reason, details))
    return events


def approve(m, code, event, author=PERSON):
    require(event.action == ASK, "Это изменение нельзя согласовать")
    require(author == m.read(m.attr(event.use, FORM), SIGN), "Не тот согласующий")
    with m.change():
        m.register(code, DOCS)
        for p, value in event.details:
            m.put(code, p, value)
        m.put(code, WHO, author)
        m.put(code, TIME, "2026-08-10 11:30")


def covers(m, code, event):
    return (not m.read(code, USED) and m.read(code, TIME)
            and m.read(code, WHO) == m.read(m.attr(event.use, FORM), SIGN)
            and all(m.read(code, p) == value for p, value in event.details))


def accept_changes(m, events, decisions):
    require(not any(e.action == STOP for e in events), "Несовместимое использование")
    for event in events:
        if event.action == ASK:
            choices = [code for code in decisions if covers(m, code, event)]
            require(len(choices) == 1, f"Нет решения для {event.use}, {event.feature}")
            m.put(choices[0], USED, u.current(m))


def run(m, release, decisions=(), *, trial=False):
    events = []
    initial = u.current(m)
    before = read_conditions(m)
    copy = m.read(BORIS, u.COPY, TODAY)

    def examine():
        require(m.read(BORIS, u.COPY, TODAY) == copy, "Испорчена выданная копия")
        events.extend(inspect(m, before, initial))

    def accept():
        accept_changes(m, events, decisions)
        for x in members(m, USES):
            render(m, x)

    checked_update(m, lambda model: candidate(model, release), examine,
                   None if trial else accept)
    return events


def preview(m, release):
    return run(m, release, trial=True)


def set_rule(m, x, feature, mode):
    with m.change():
        m.db.execute("UPDATE other_facts SET v=? WHERE x=? AND p=? AND ctx=?",
                     (mode, x, RULE, feature))


def test_full_set():
    with example() as m:
        require(project(m, CTX, TABLE_NO, PEOPLE) == [DAYS], "Нужны дни")
        require(project(m, CTX, TABLE_NO, KITCHEN.table) == ["Пустой контекст"], "У заявки свой контекст")
        print("И1, И2, И3 до обновления:", [render(m, x) for x in members(m, USES)])
        expected = {P2: [WARN, ASK, WARN], PT: [ACCEPT, ASK, STOP], PC: [STOP, ASK, WARN]}
        for version, feature in zip((P2, PT, PC), CHARACTERISTICS):
            rows = preview(m, version)
            require([e.action for e in rows] == expected[version], "Неверная реакция")
            require([e.use for e in rows] == [U1, U2, U3] and all(e.feature == feature for e in rows),
                    "Неверные использования или характеристики")
            print(feature, "·", " / ".join(e.action for e in rows))
        rows = preview(m, ALL)
        require(len(rows) == 9 and sum(e.action == STOP for e in rows) == 2, "Ожидалось 9 проверок")
        for e in rows:
            if e.reason:
                print("  ", e.use, e.feature, e.reason)
        blocked(m, lambda: run(m, ALL), "Несовместимое")
        blocked(m, lambda: run(m, P2), "Нет решения")
        for v in (P2, PT, PC):
            event, = [e for e in preview(m, v) if e.action == ASK]
            approve(m, "С-" + v, event)
        for v in (PT, PC):
            blocked(m, lambda: run(m, v, ["С-" + v]), "Несовместимое")
        blocked(m, lambda: run(m, P2, ["С-" + PC]), "Нет решения")
        run(m, P2, ["С-" + P2])
        require(m.read("С-П2", USED) == u.current(m), "Решение не применилось")
        require(reference(m, U2, NAME) == u.NEW_LABEL, "База сравнения не обновилась")
        require(all(render(m, x).startswith("Обеденный стол 7") for x in members(m, USES)),
                "Неверная печать")
        require("Номер стола 7" in m.read(BORIS, u.COPY, TODAY), "Изменилась копия")
        print("После согласования подписи:", render(m, U2), "/", render(m, U3))
        print("Выдано раньше:", m.read(BORIS, u.COPY, TODAY))
        require(not run(m, P2), "Повтор обновления")


def test_scope():
    with example() as m:
        # У заявки то же свойство. У физического лица назначение не менялось.
        require(not preview(m, OTHER) and not run(m, OTHER), "Ложное требование согласования")
        require(project(m, CTX, TABLE_NO, KITCHEN.table) == [DAYS], "Назначение не изменилось")
        print("Контекст поменяли лишь у заявки — совпадений у бланков нет.")
    with example() as m:
        set_rule(m, U3, NAME, ASK)
        face, stub = [e for e in preview(m, P2) if e.action == ASK]
        approve(m, "Л", face)
        blocked(m, lambda: run(m, P2, ["Л"]), "Нет решения для И3")
        require(m.read("Л", USED) is None, "Отказ израсходовал согласование")
        approve(m, "К", stub)
        run(m, P2, ["Л", "К"])
        print("Два обязательных согласования: решение для И2 не подошло И3.")
    with example() as m:
        with m.change():
            u.set_caption(m, u.NEW_LABEL)
        row, = preview(m, P2)
        require(row.use == U2 and row.action == ASK, "Подменили согласованную подпись текущей")
        approve(m, "Р", row)
        with m.change():
            m.db.execute("UPDATE other_facts SET v=2 WHERE x=? AND p=?", (B, REVIS))
        blocked(m, lambda: run(m, P2, ["Р"]), "Нет решения")
    with example() as m:
        with m.change():
            m.put(U2, LOCAL, "Стол")
        # Проверяем собственную подпись поля. Поставщик меняет С.Имя,
        # но согласующему нужно показать именно тот текст, который попадёт в талон.
        requests = [e for e in preview(m, P2) if e.action == ASK]
        require(len(requests) == 1 and dict(requests[0].details)[NEW] == "Стол", "Неверный текст")
        approve(m, "Собственная", requests[0])
        run(m, P2, ["Собственная"])
        require(render(m, U2) == "Стол 7", "Утрачена подпись поля")


def test_structure():
    with example() as m:
        # Даже заведомо слишком мягкие настройки не восстанавливают вычисление.
        set_rule(m, U3, KIND, ACCEPT)
        set_rule(m, U1, CTX, ACCEPT)
        for v in (PT, PC):
            failure, = [e for e in preview(m, v) if e.action == STOP]
            require(failure.mode == ACCEPT and failure.reason, "Политика скрыла ошибку")
            blocked(m, lambda: run(m, v), "Несовместимое")
        print("Ни расчёт сектора, ни недостающий контекст разрешением не исправить.")
    with example() as m:
        # Заказчик уточнил назначение рабочего талона. Теперь он только на обед.
        with m.change():
            m.put(U1, BIND, LUNCH, MEALS)
        first = preview(m, PC)[0]
        require(first.action == STOP and not first.reason, "Остался запрет автора бланка")
        set_rule(m, U1, CTX, WARN)
        row, = [e for e in preview(m, PC) if e.action == ASK]
        approve(m, "Обед", row)
        run(m, PC, ["Обед"])
        require(m.read(BORIS, TABLE_NO, M1) == 7 and m.read(BORIS, TABLE_NO, M2) == 12,
                "Перепутали обед с ужином")
        require(all(render(m, x).startswith("Номер стола 7") for x in members(m, USES)),
                "Подставили другой приём пищи")
        print("Задали способ получения обеда и пересмотрели запрет. Обед — 7, ужин — 12.")
    with example((U1, U2)) as m:
        # В другой поставке нет корешка с арифметикой.
        row, = [e for e in preview(m, PT) if e.action == ASK]
        approve(m, "Тип", row)
        run(m, PT, ["Тип"])
        require(m.read(BORIS, TABLE_NO, TODAY) == "7" and render(m, U2) == "Номер стола 7",
                "Не сохранён текст при смене типа")
        print("В поставке без корешка согласовали тип. Строка «7» печатается как прежде.")
    with example((U2,)) as m:
        # Даже в одном выпуске решение по имени не покрывает тип или контекст.
        rows = preview(m, ALL)
        require(len(rows) == 3 and all(e.action == ASK for e in rows), "Нужны три решения")
        for e in rows:
            approve(m, "Разрешить " + e.feature, e)
        blocked(m, lambda: run(m, ALL, ["Разрешить " + NAME]), "Нет решения для И2, С.Тип")
        run(m, ALL, ["Разрешить " + e.feature for e in rows])
        require(render(m, U2) == "Обеденный стол 7", "Не пройдена совместная проверка")
        print("Одно поле, три изменения: согласия на одну подпись недостаточно.")


def test_subsets():
    # Независимая проверка всех непустых наборов использований. Порядок
    # ввода полей обратный. Один отказ не должен заслонять остальные.
    expected = {
        NAME: {U1: WARN, U2: ASK, U3: WARN},
        KIND: {U1: ACCEPT, U2: ASK, U3: STOP},
        CTX: {U1: STOP, U2: ASK, U3: WARN},
    }
    changes = {P2: [NAME], PT: [KIND], PC: [CTX], ALL: [NAME, KIND, CTX], OTHER: []}
    count = 0
    for n in (1, 2, 3):
        for group in combinations((U3, U2, U1), n):
            with example(group) as m:
                for release, features in changes.items():
                    rows = preview(m, release)
                    desired = {(x, f): expected[f][x] for x in group for f in features}
                    actual = {(r.use, r.feature): r.action for r in rows}
                    require(len(rows) == len(desired) and actual == desired, f"{release}: {group}")
                    count += 1
    print("Наборы полей × варианты выпуска:", count, "проверок.")


if __name__ == "__main__":
    test_full_set()
    test_scope()
    test_structure()
    test_subsets()
    print("Все проверки пройдены.")
