"""Приложение к № 68. Опыт 3. Команда, расчёт и инвариант.

Запуск — python -X utf8 consumer_dependencies.py. SQLite в памяти, один писатель.
К бланку из второго опыта добавляем другие способы использования свойств.
"""

from collections import defaultdict, deque
from contextlib import contextmanager
from dataclasses import dataclass
from graphlib import TopologicalSorter
import sqlite3

import _module_paths
import ticket_requirements as t
import module_update as u
import kitchen_orders as k
import command_plans as cp
from storage import members
from self_description import require
from lunch import PEOPLE, DAYS, BORIS, ANNA, VERA, TODAY
from shared_people import TABLE_NO, FOOD
from ticket_labels import blocked, checked_update

# Ссылка И.Бланк из предыдущего опыта сохраняется. Расширим область её значений.
CONSUMER, USES = t.FORM, t.USES
CONSUMERS, COMMANDS, CALCS, INVS = "Потребители", "Команды", "Расчёты", "Инварианты"
MOVE, ARCHIVE = "Пересадить на обед", cp.COPY
CALC, LIMIT = "Подсчитать занятые места", "Проверить вместимость"
TABLES, SEATS, COUNT = "Столы зала", "Вместимость", "Занято мест"
T7, T8, T12 = "Стол 7", "Стол 8", "Стол 12"
TABLES_BY_NUMBER = {7: T7, 8: T8, 12: T12}
PRODUCER, GUARD = "Рассчитывает свойство", "Условие выполнения команды"
READ, WRITE = cp.READ, cp.WRITE
OPS, METHODS, ACCESS = "Операции доступа", "Способы доступа", "Способ обращения"
GET, PUT, DERIVE, CLOSED = "Прочитать значение", "Записать значение", "Рассчитать", "Запись закрыта"
TYPES, WAYS, DECODE, ENCODE = "Преобразование для типа", "Преобразования", "Из текста", "В текст"
OLD, NEW, INPUT, OCC, CAP, COPY = "И4", "И5", "И6", "И7", "И8", "И9"
RO, LESS = "ПЧ", "ПМ"
SAME = "Тот же контекст, что у использования"
EMPTY, DINNER = "Без аргумента", "Ужин вместо обеда"
# И4 и И5 — разные использования одного свойства в одной команде.
# Таблица ниже нужна при описании. Сборщик и исполнитель получают сведения из МКС.
SPECS = (
    (OLD, MOVE, "Откуда", READ, TABLE_NO, PEOPLE),
    (NEW, MOVE, "Куда", WRITE, TABLE_NO, PEOPLE),
    (INPUT, CALC, "Рассадка", READ, TABLE_NO, PEOPLE),
    (OCC, LIMIT, "Сколько занято", READ, COUNT, TABLES),
    (CAP, LIMIT, "Сколько можно", READ, SEATS, TABLES),
    (COPY, ARCHIVE, "Сохранённый текст", READ, u.COPY, PEOPLE),
)


def op(m, x):
    method = m.attr(x, t.OUT)
    return READ if method == t.TEXT else method


def extend(m):
    with m.change():
        for cat, items in [(COMMANDS, (MOVE, ARCHIVE)), (CALCS, (CALC,)), (INVS, (LIMIT,)),
                           (OPS, (READ, WRITE)), (METHODS, (GET, PUT, DERIVE, CLOSED)),
                           (TABLES, (T7, T8, T12)), (WAYS, (DECODE, ENCODE))]:
            m.category(cat)
            for value in items:
                m.register(value, cat)
        m.register(EMPTY, t.ARGS)
        m.register(DINNER, t.ARGS)
        m.category(CONSUMERS)
        for group in (u.FORMS, COMMANDS, CALCS, INVS):
            for obj in members(m, group):
                m.include(obj, CONSUMERS)
        # Прежний бланк остаётся бланком. У остальных своя категория выдачи ссылок.
        for x, a, v in [(CONSUMER, "А.Тип", CONSUMERS), (CONSUMER, "А.Имя", "Потребитель"),
                        (t.OUT, "А.Имя", "Способ использования"),
                        (t.SHAPES, "К.Имя", "Способы использования"),
                        (t.REVIS, t.NAME, "Редакция потребителя")]:
            m.db.execute("UPDATE field SET v=? WHERE x=? AND a=?", (v, x, a))
        for role in (READ, WRITE):
            m.include(role, t.SHAPES)
        for p in (t.REVIS, t.SIGN):
            m.assign(CONSUMERS, p)
        for c in (MOVE, ARCHIVE, CALC, LIMIT):
            m.put(c, t.REVIS, 1)
            m.put(c, t.SIGN, t.PERSON)
        k.properties(m, TABLES, [(SEATS, "Целые"), (COUNT, "Целые", DAYS)])
        k.properties(m, "Свойства", [(PRODUCER, CALCS, "Категории"), (ACCESS, METHODS, OPS)])
        k.properties(m, COMMANDS, [(GUARD, INVS)])
        k.properties(m, USES, [(TYPES, WAYS, "Категории"), (SAME, USES)])
        m.include(ACCESS, t.FEATURES)
        m.put(COUNT, PRODUCER, CALC, TABLES)
        m.put(MOVE, GUARD, LIMIT)
        for p in (TABLE_NO, COUNT, SEATS, u.COPY):
            m.put(p, ACCESS, DERIVE if p == COUNT else GET, READ)
        m.put(TABLE_NO, ACCESS, PUT, WRITE)
        for desk in TABLES_BY_NUMBER.values():
            m.put(desk, SEATS, 2)
        m.put(ANNA, TABLE_NO, 7, TODAY)
        m.put(VERA, TABLE_NO, 8, TODAY)
        for x, consumer, slot, role, p, c in SPECS:
            m.register(x, USES)
            for key, value in [(CONSUMER, consumer), (t.PROP, p), (t.OWNER, c),
                               (t.OUT, role), (t.SLOT, slot)]:
                m.field(x, key, value)
            spec = t.description(m, x)
            m.put(x, t.BIND, EMPTY if spec[t.CTX] == "Пустой контекст" else t.DAY, spec[t.CTX])
            # Подпись не используется ни при пересадке, ни при подсчёте.
            for feature in (t.KIND, t.CTX):
                mode = t.WARN if p == TABLE_NO else t.STOP
                m.put(x, t.RULE, mode, feature)
                m.put(x, t.START, spec[feature], feature)
        for x in members(m, USES):
            m.put(x, t.RULE, t.WARN, ACCESS)
            m.put(x, t.START, m.read(m.attr(x, t.PROP), ACCESS, op(m, x)), ACCESS)


@contextmanager
def example():
    with t.example((t.U2,)) as m:
        extend(m)
        yield m


def inputs(m, consumer):
    return {m.attr(x, t.SLOT): x for x in members(m, USES) if m.attr(x, CONSUMER) == consumer}


def links(m):
    """Рёбра от производителя к потребителю. Запись не равна чтению."""
    result = defaultdict(set)
    for x in members(m, USES):
        consumer = m.attr(x, CONSUMER)
        result[x].add(consumer)
        if op(m, x) == READ:
            calc = m.read(m.attr(x, t.PROP), PRODUCER, m.attr(x, t.OWNER))
            if calc:
                result[calc].add(consumer)
    for command in members(m, COMMANDS):
        check = m.read(command, GUARD)
        if check:
            result[check].add(command)
    TopologicalSorter(result).prepare()  # циклов в этом опыте быть не должно
    return result


def paths(m, seeds):
    """От затронутых использований до всех зависимых результатов."""
    edges, found = links(m), {}
    for x in seeds:
        q = deque([(x,)])
        while q:
            path = q.popleft()
            for c in sorted(edges[path[-1]]):
                if (x, c) not in found:
                    found[x, c] = path + (c,)
                    q.append(path + (c,))
    return found


def adapt(m, *, read=False, write=False, meals=False, wrong=False):
    """Явные способы, которые установщик может включить в план обращения."""
    with m.change():
        for x in members(m, USES):
            if m.attr(x, t.PROP) != TABLE_NO or m.attr(x, t.OUT) == t.TEXT:
                continue
            if op(m, x) == READ and read:
                m.put(x, TYPES, DECODE, "Строки")
            if op(m, x) == WRITE and write:
                m.put(x, TYPES, ENCODE, "Строки")
            if meals:
                method = DINNER if wrong and op(m, x) == WRITE else t.LUNCH
                m.put(x, t.BIND, method, t.MEALS)


def interface(m, x):
    desc = t.description(m, x)
    desc[ACCESS] = m.read(m.attr(x, t.PROP), ACCESS, op(m, x))
    return desc


def connect_contexts(m):
    """Требование именно этого заказчика. При переносе с обеда на ужин
    условия были бы иными. В опыте один день и два приёма пищи."""
    with m.change():
        m.put(NEW, SAME, OLD)
        m.put(OLD, SAME, INPUT)


def argument(m, x, ctx, day):
    binding = m.read(x, t.BIND, ctx)
    if binding == EMPTY:
        return "()"
    if binding == t.DAY:
        return day
    if binding == t.LUNCH:
        return m.read(day, "Обед по календарю")
    if binding == DINNER:
        return t.M2  # намеренная ошибка при настройке нового плана
    return None


def problem(m, x, feature, value):
    if feature == ACCESS:
        valid = (PUT,) if op(m, x) == WRITE else (GET, DERIVE)
        if value not in valid:
            return f"нет способа для операции «{op(m, x)}»"
    elif m.attr(x, t.OUT) == t.TEXT:
        return t.incompatible(m, x, feature, value)
    elif feature == t.KIND and value != m.read(x, t.START, t.KIND):
        method = m.read(x, TYPES, value)
        if (m.read(x, t.START, t.KIND) != "Целые" or value != "Строки" or
                method != (DECODE if op(m, x) == READ else ENCODE)):
            return f"нет преобразования для операции «{op(m, x)}»"
    elif feature == t.CTX:
        if (value, m.read(x, t.BIND, value)) not in (
                ("Пустой контекст", EMPTY), (DAYS, t.DAY),
                (t.MEALS, t.LUNCH), (t.MEALS, DINNER)):
            return "не задан способ получить контекст"
        ref = m.read(x, SAME)
        if ref:
            # Сравниваем значения аргументов, а не названия способов.
            other = interface(m, ref)[t.CTX]
            a, b = argument(m, x, value, TODAY), argument(m, ref, other, TODAY)
            if value != other or a is None or a != b:
                return f"разные контексты: {x} — {a}, {ref} — {b}"
    return ""


class Execution:
    """Действия используют те же ссылки и привязки, которые проверяли при сборке."""
    def __init__(self, m):
        self.m = m
        self.desc = {x: interface(m, x) for x in members(m, USES)}
        self.slots = {c: inputs(m, c) for c in members(m, CONSUMERS)}
        self.trace = set()

    def access(self, consumer, slot, owner, day, value=None):
        m = self.m
        x = self.slots[consumer][slot]
        self.trace.add(x)
        p, domain = m.attr(x, t.PROP), m.attr(x, t.OWNER)
        require(m.fits(owner, domain), "Чужой владелец")
        kind, ctx = self.desc[x][t.KIND], self.desc[x][t.CTX]
        arg = argument(m, x, ctx, day)
        require(arg is not None, "Нет привязки аргумента")
        conv = m.read(x, TYPES, kind)
        if op(m, x) == WRITE:
            require(value is not None, "Не указано значение")
            cp.perform(m, cp.Node(x, WRITE, (), "Записано", p),
                       [owner, arg, str(value) if conv == ENCODE else value])
            return
        src = m.read(p, PRODUCER, domain)
        if src:
            require(src == CALC and m.fits(arg, DAYS), "Неизвестный расчёт")
            return self.count(owner, arg)
        out = m.read(owner, p, arg)
        if out is not None and conv == DECODE:
            require(out.isdecimal() and str(int(out)) == out, "Неоднозначный код стола")
            out = int(out)
        return out

    def count(self, desk, day=TODAY):
        total = 0
        for guest in members(self.m, PEOPLE):
            number = self.access(CALC, "Рассадка", guest, day)
            if number is not None:
                require(number in TABLES_BY_NUMBER, "Неизвестный стол")
                total += TABLES_BY_NUMBER[number] == desk
        return total

    def invariant(self, day=TODAY):
        for desk in members(self.m, TABLES):
            used = self.access(LIMIT, "Сколько занято", desk, day)
            maximum = self.access(LIMIT, "Сколько можно", desk, day)
            require(used <= maximum, f"{desk}: занято {used}, мест {maximum}")

    def move(self, guest, number, day=TODAY):
        require(number in TABLES_BY_NUMBER, "Нет такого стола")
        m = self.m
        m.db.execute("SAVEPOINT transfer")
        try:
            old = self.access(MOVE, "Откуда", guest, day)
            require(old is not None, "Гость ещё не рассажен")
            self.access(MOVE, "Куда", guest, day, number)
            require(m.read(MOVE, GUARD) == LIMIT, "Не указана проверка команды")
            self.invariant(day)
        except Exception:
            m.db.execute("ROLLBACK TO transfer")
            raise
        finally:
            m.db.execute("RELEASE transfer")

    def archive(self):
        return self.access(ARCHIVE, "Сохранённый текст", BORIS, TODAY)

    def counts(self):
        return self.count(T7), self.count(T8)


def checks(m, saved):
    """Измеряем результат на данных опыта. Все контрольные правки отменяем."""
    e = Execution(m)
    e.invariant()
    require(e.counts() == (2, 1), "Исходная рассадка изменилась")
    require(e.archive() == saved, "Нарушена история")
    m.db.execute("SAVEPOINT probes")
    try:
        # Одно свободное место за восьмым столом, за седьмым нет.
        try:
            e.move(VERA, 7)
        except ValueError as exc:
            require(str(exc) == f"{T7}: занято 3, мест 2", str(exc))
        else:
            raise ValueError("Команда приняла запрещённую пересадку")
        require(e.counts() == (2, 1), "После отказа осталась запись")
        e.move(BORIS, 8)
        require(e.counts() == (1, 2), "Команда не изменила рассадку на обед")
        require(t.render(m, t.U2).endswith(" 8") and e.archive() == saved, "Талон или его копия испорчены")
        if e.desc[NEW][t.CTX] == t.MEALS:
            require(m.read(BORIS, TABLE_NO, t.M2) in (12, "12"), "Команда затронула ужин")
        m.validate()
    finally:
        m.db.execute("ROLLBACK TO probes")
        m.db.execute("RELEASE probes")


def candidate(m, version):
    if version not in (RO, LESS):
        return t.candidate(m, version)
    # Два независимых учебных перехода от П1. Сигнатуры свойств прежние.
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        previous, versions = u.current(m), u.versions(m)
        require(versions[FOOD] == "П1", "Ожидалась П1")
        if version == RO:
            m.db.execute("UPDATE fact SET v=? WHERE x=? AND p=? AND ctx=?",
                         (CLOSED, TABLE_NO, ACCESS, WRITE))
            # При попытке записать номер в обход проверки сработает триггер.
            m.db.execute("""CREATE TRIGGER forbid_number BEFORE UPDATE OF v ON other_facts
                         WHEN OLD.p='Номер стола'
                         BEGIN SELECT RAISE(ABORT, 'Номер доступен только для чтения'); END""")
            m.db.execute("""CREATE TRIGGER forbid_new_number BEFORE INSERT ON other_facts
                         WHEN NEW.p='Номер стола'
                         BEGIN SELECT RAISE(ABORT, 'Номер доступен только для чтения'); END""")
        else:
            m.db.execute("UPDATE fact SET v=1 WHERE x=? AND p=?", (T7, SEATS))
        u.add_version(m, FOOD, version, "П1")
        versions[FOOD] = version
        m.put(TABLE_NO, u.CAPTION, m.attr(TABLE_NO, t.NAME), version)
        edition = "Проверка " + version
        u.record(m, edition, previous, {}, versions, u.methods(m, previous),
                 "Установщик", "2026-08-11 10:00")
        u.check_target(m, edition)
        return edition


def data(m):
    """Вместо журнала изменений для малой базы сверяем хранимые входы целиком."""
    return {x: set(m.rows("""SELECT f.x, f.ctx, f.v FROM fact f JOIN member b ON b.x=f.x
                             WHERE f.p=? AND b.c=?""", m.attr(x, t.PROP), m.attr(x, t.OWNER)))
            for x in members(m, USES) if op(m, x) == READ}


@dataclass
class Review:
    findings: list
    changed: set
    routes: dict
    failure: str = ""

    def waiting(self):
        return [e for e in self.findings if e.action == t.ASK]

    def blocked(self):
        return [e for e in self.findings if e.action == t.STOP]


def run(m, version, *, trial=True, decisions=(), include_access=True):
    """Сначала собираем все причины. Реальное применение повторяет проверку."""
    require(trial or include_access, "Упрощённый режим только для контрпримера")
    initial = u.current(m)
    facts = data(m)
    saved = m.read(BORIS, u.COPY, TODAY)
    report = Review([], set(), {})

    def describe(model, x):
        desc = interface(model, x)
        if model.attr(x, t.OUT) != t.TEXT:
            del desc[t.NAME]    # Вычислению не нужна печатная подпись.
        if not include_access:
            del desc[ACCESS]    # Намеренный пропуск проверки в контрольном опыте.
        return desc

    before = t.read_conditions(m, describe)

    def examine():
        report.findings = t.inspect(m, before, initial, describe, problem)
        report.changed = {x for x, records in data(m).items() if facts[x] != records}
        report.routes = paths(m, {e.use for e in report.findings} | report.changed)
        if not report.blocked():
            try:
                checks(m, saved)
            except (ValueError, sqlite3.IntegrityError) as exc:
                report.failure = str(exc)

    def accept():
        require(not report.blocked(), "Не удалось построить план")
        require(not report.failure, report.failure)
        t.accept_changes(m, report.findings, decisions)

    checked_update(m, lambda model: candidate(model, version), examine,
                   None if trial else accept)
    return report


def compare_traces(m):
    """Прогноз обхода от каждого использования сверяем с исполнением в обратную сторону."""
    plan = paths(m, members(m, USES))
    m.db.execute("SAVEPOINT trace")
    try:
        for obj in (CALC, LIMIT, ARCHIVE, MOVE):
            e = Execution(m)
            if obj == CALC:
                e.counts()
            elif obj == LIMIT:
                e.invariant()
            elif obj == ARCHIVE:
                e.archive()
            else:
                e.move(BORIS, 8)
            expected = {x for x, c in plan if c == obj}
            require(e.trace == expected, f"{obj}: ожидали {expected}, получили {e.trace}")
    finally:
        m.db.execute("ROLLBACK TO trace")
        m.db.execute("RELEASE trace")


def reject(m, version, message, decisions=()):
    blocked(m, lambda: run(m, version, trial=False, decisions=decisions), message)


def apply(m, version):
    report = run(m, version)
    require(not report.blocked() and not report.failure, f"Нельзя установить {version}")
    ids = []
    for i, row in enumerate(report.waiting(), 1):
        ids.append("Решение " + str(i))
        t.approve(m, ids[-1], row)
    if ids:
        reject(m, version, "Нет решения", ids[:-1])
    applied = run(m, version, trial=False, decisions=ids)
    require(report == applied, "Изменился результат пробы")
    require(all(m.read(code, t.USED) == u.current(m) for code in ids), "Не учтено решение")
    require(u.versions(m)[FOOD] == version, "Другая версия")
    require(not m.rows("PRAGMA foreign_key_check"), "Ошибки ссылок")
    compare_traces(m)
    require(Execution(m).counts() == (2, 1), "Пробы оставили в базе пересадку")
    archive = Execution(m).archive()
    require("Номер стола 7" in archive, "Потеряна ранее выданная копия")
    with m.change():
        Execution(m).move(BORIS, 8)
    e = Execution(m)
    require(e.counts() == (1, 2) and e.archive() == archive, "Ошибка реальной пересадки")
    if version in (t.PC, t.ALL):
        require(m.read(BORIS, TABLE_NO, t.M2) in (12, "12"), "Изменился ужин")
    print(version, "установлена. После пересадки", e.counts(), t.render(m, t.U2))


def test_signatures():
    with example() as m:
        checks(m, Execution(m).archive())
        compare_traces(m)
        print("Занято за столами 7 и 8 до пересадки:", Execution(m).counts())
        require(not run(m, t.OTHER).routes, "Сработало чужое назначение")
        r = run(m, t.P2)
        require(set(r.routes) == {(t.U2, t.B)} and len(r.waiting()) == 1, "Подпись")
        print("Подпись: согласование потребовалось только бланку.")
        apply(m, t.P2)
    for read in (False, True):
        for write in (False, True):
            with example() as m:
                adapt(m, read=read, write=write)
                r = run(m, t.PT)
                require(r.routes[INPUT, MOVE] == (INPUT, CALC, LIMIT, MOVE), "Утерян путь")
                require(ARCHIVE not in {c for x, c in r.routes}, "Лишний потребитель")
                blocked = {e.use for e in r.blocked()}
                expected = (set() if read else {OLD, INPUT}) | (set() if write else {NEW})
                require(blocked == expected, "Не совпали требуемые способы чтения и записи")
                print("Переход на строки. Чтение", "есть" if read else "отсутствует",
                      "· запись", "есть" if write else "отсутствует",
                      "· препятствия", ", ".join(sorted(blocked)) or "отсутствуют")
                if blocked:
                    reject(m, t.PT, "Не удалось построить план")
                else:
                    print(" → ".join(r.routes[INPUT, MOVE]))
                    apply(m, t.PT)


def test_counterexamples():
    with example() as m:
        short = run(m, RO, include_access=False)
        require(not short.findings and short.failure == "Номер доступен только для чтения",
                "Не воспроизвели пропуск изменения записи")
        r = run(m, RO)
        require(set(r.routes) == {(NEW, MOVE)} and r.blocked()[0].feature == ACCESS,
                "Различите чтение и запись")
        reject(m, RO, "Не удалось построить план")
        print("ПЧ. Три характеристики не увидели сбой:", short.failure)
        print("Проверка способа обращения остановила запись:", " → ".join(r.routes[NEW, MOVE]))
    with example() as m:
        r = run(m, LESS)
        require(not r.findings and r.changed == {CAP} and r.routes[CAP, MOVE] == (CAP, LIMIT, MOVE),
                "Изменение значения должно привести к проверке")
        require(r.failure == "Стол 7: занято 2, мест 1", "Не обнаружено переполнение")
        reject(m, LESS, r.failure)
        print(" → ".join(r.routes[CAP, MOVE]))
        print("ПМ. Описания прежние:", r.failure, "— откат.")
    with example() as m:
        r = run(m, t.PC)
        require({e.use for e in r.blocked()} == {OLD, NEW, INPUT}, "Нужны способы получения приёма")
        reject(m, t.PC, "Не удалось построить план")
        adapt(m, meals=True, wrong=True)
        r = run(m, t.PC)
        require(not r.blocked() and r.failure == "Команда приняла запрещённую пересадку",
                "Неверная привязка ужина не обнаружена")
        t.approve(m, "Одобрение", r.waiting()[0])
        reject(m, t.PC, r.failure, ["Одобрение"])
        print("Чтение обеда и запись ужина. Оба типа верны, но", r.failure.lower())
        connect_contexts(m)
        stricter = run(m, t.PC)
        mismatch, = stricter.blocked()
        require(mismatch.use == NEW and "разные контексты" in mismatch.reason, "Пропущено расхождение")
        reject(m, t.PC, "Не удалось построить план", ["Одобрение"])
        print("После задания равенства ещё до выполнения обнаружены", mismatch.reason)
    with example() as m:
        adapt(m, meals=True)
        connect_contexts(m)
        apply(m, t.PC)
    with example() as m:
        adapt(m, read=True, write=True, meals=True)
        connect_contexts(m)
        require(len(run(m, t.ALL).waiting()) == 3, "Нужны три решения бланка")
        apply(m, t.ALL)


if __name__ == "__main__":
    test_signatures()
    test_counterexamples()
    print("Исполнение совпало с обходом графа. Все проверки пройдены.")
