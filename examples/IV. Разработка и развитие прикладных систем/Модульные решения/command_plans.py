"""Опыт 61. Запуск — python command_plans.py.

Клиент описывает команды в Р3. Состав перехода и способы для Р4 заданы отдельно.
У каждого узла один результат. Записывать в базу вправе лишь последний узел.
"""

from collections import defaultdict, deque
from contextlib import contextmanager
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter

import _module_paths
from lunch import BORIS, DAYS, PEOPLE, TODAY, TOMORROW
from projections import EMPTY
from property_calls import fixed_context
from self_description import require
from shared_people import EDITIONS, FULL_NAME, TABLE_NO, V3
from split_name import (FORMS, ISSUED, PRINT_FIELD, STATUS, TICKET, V4, VERIFIED, client,
                        revision, set_parts, upgrade)
from storage import members


COMMANDS, NODES, VARS = "Команды пансионата", "Действия пансионата", "Переменные пансионата"
GOAL, OUT, ARG = "Результат команды", "Выход узла", "Номер входа узла"
DOMAIN, KIND, PROP, FORM = "Тип переменной", "Операция узла", "Свойство узла", "Бланк узла"
READ, WRITE, FORMAT = "Чтение", "Запись", "Составить строку"
ENVELOPE, PRINT, ISSUE = "Подписать конверт", "Напечатать талон", "Выдать талон"
LOAD, COPY, TABLE = "Загрузить анкету", "Показать выданный талон", "Узнать номер стола"
PERSON, DAY, LINE = "Гость", "День обеда", "Строка анкеты"
INPUTS = {PERSON: PEOPLE, DAY: DAYS, LINE: "Строки"}
CODE = "Пансионат.Код"


@dataclass(frozen=True)
class Node:
    name: str
    kind: str
    inputs: tuple
    output: str | tuple
    prop: str = ""
    form: str = ""


def describe_node(m, node, domain="Строки"):
    m.register(node.output, VARS)
    m.put(node.output, DOMAIN, domain)
    m.register(node.name, NODES)
    m.put(node.name, KIND, node.kind)
    m.put(node.name, OUT, node.output)
    for i, arg in enumerate(node.inputs, 1):
        m.put(arg, ARG, i, node.name)
    if node.prop:
        m.put(node.name, PROP, node.prop)
    if node.form:
        m.put(node.name, FORM, node.form)


def describe_command(m, name, goal):
    m.register(name, COMMANDS)
    m.put(name, GOAL, goal)


@contextmanager
def boarding_house():
    with client() as m:
        with m.change():
            for c in (COMMANDS, NODES, VARS):
                m.category(c)
            for c, p, domain in [(COMMANDS, GOAL, VARS), (VARS, DOMAIN, "Категории"),
                                 (NODES, OUT, VARS), (NODES, KIND, "Строки"),
                                 (NODES, PROP, "Свойства"), (NODES, FORM, FORMS)]:
                m.prop(p, p, domain)
                m.assign(c, p)
            m.prop(ARG, ARG, "Целые")
            m.assign(VARS, ARG, NODES)
            for x, domain in INPUTS.items():
                m.register(x, VARS)
                m.put(x, DOMAIN, domain)
            m.prop(CODE, "Код гостя", "Строки")
            m.assign(PEOPLE, CODE)
            m.put(BORIS, CODE, "Б-17")

            describe_node(m, Node("Прочесть ФИО", READ, (PERSON,), "Адресат", FULL_NAME))
            describe_node(m, Node("Взять поле бланка", READ, (PERSON,), "Надпись", form=TICKET))
            describe_node(m, Node("Найти стол", READ, (PERSON, DAY), "Стол", TABLE_NO), "Целые")
            describe_node(m, Node("Составить талон", FORMAT, ("Надпись", "Стол"), "Текст талона"))
            describe_node(m, Node("Сохранить талон", WRITE, (PERSON, DAY, "Текст талона"),
                                  "Выдано", ISSUED))
            describe_node(m, Node("Взять копию", READ, (PERSON, DAY), "Копия", ISSUED))
            describe_node(m, Node("Принять анкету", WRITE, (PERSON, LINE), "Принято", FULL_NAME))

            for name, goal in [(ENVELOPE, "Адресат"), (PRINT, "Текст талона"), (ISSUE, "Выдано"),
                               (LOAD, "Принято"), (COPY, "Копия"), (TABLE, "Стол")]:
                describe_command(m, name, goal)
        yield m


def select_field(m, prop):
    """Прежняя настройка пансионата. Состав команд при этом не меняется."""
    with m.change():
        m.db.execute("UPDATE fact SET v=? WHERE x=? AND p=? AND ctx='()'", (prop, TICKET, PRINT_FIELD))


@dataclass(frozen=True)
class Graph:
    nodes: tuple
    goals: dict


def graph(m):
    """Читаем исходные описания. Ссылку из бланка подставляем только в рабочую копию."""
    types = {x: m.read(x, DOMAIN) for x in members(m, VARS)}
    require(INPUTS.items() <= types.items(), "Изменены входы команд")
    goals = {c: m.read(c, GOAL) for c in members(m, COMMANDS)}
    nodes = []
    for name in members(m, NODES):
        kind, out, prop, form = (m.read(name, p) for p in (KIND, OUT, PROP, FORM))
        args = m.rows("SELECT v, x FROM fact WHERE p=? AND ctx=? ORDER BY v", ARG, name)
        require([i for i, _ in args] == list(range(1, len(args) + 1)), f"Проверьте входы «{name}»")
        inputs = tuple(x for _, x in args)
        if kind == FORMAT:
            require(not prop and not form, "У составления строки нет своего свойства")
            expected, result = ("Строки", "Целые"), "Строки"
        else:
            require(kind in (READ, WRITE), f"Неизвестная операция «{kind}»")
            require(bool(prop) != bool(form), f"Нужен один источник ссылки у «{name}»")
            if form:
                prop = m.read(form, PRINT_FIELD)
                require(prop, f"У бланка «{form}» не выбрано свойство")
            ctx = fixed_context(m, PEOPLE, prop)
            expected = (PEOPLE,) if ctx == EMPTY else (PEOPLE, ctx)
            result = m.attr(prop, "С.Тип")
            if kind == WRITE:
                expected += (result,)
        require(tuple(types[x] for x in inputs) == expected and types.get(out) == result,
                f"Не подходят типы или контекст у «{name}»")
        nodes.append(Node(name, kind, inputs, out, prop or "", form or ""))
    return Graph(tuple(nodes), goals)


# Поставщик указывает изменения для пары (операция, ссылка). Команд заказчика здесь нет.
CHANGES = frozenset({(READ, FULL_NAME), (WRITE, FULL_NAME)})


def affected(g, changes=CHANGES):
    """Один кратчайший путь к каждой паре (команда, изменённое обращение)."""
    users, commands = defaultdict(list), defaultdict(list)
    for node in g.nodes:
        for x in node.inputs:
            users[x].append(node)
    for command, goal in g.goals.items():
        commands[goal].append(command)
    paths = {}
    for access in sorted(changes):
        queue = deque((n, ()) for n in g.nodes if (n.kind, n.prop) == access)
        seen = set()
        while queue:
            node, prefix = queue.popleft()
            if node in seen:
                continue
            seen.add(node)
            path = prefix + (node.name, node.output)
            for command in commands[node.output]:
                paths.setdefault((command, access), path)
            queue.extend((user, path) for user in users[node.output])
    return paths


def ordered(nodes, goal):
    """Оставляем только предков результата команды. Порядок исходных строк несущественен."""
    producers = {}
    for node in nodes:
        require(node.output not in producers and node.output not in INPUTS,
                f"Повторный выход «{node.output}»")
        producers[node.output] = node
    pending, deps = [goal], {}
    while pending:
        x = pending.pop()
        if x in deps or x in INPUTS:
            continue
        require(x in producers, f"Нет способа получить «{x}»")
        deps[x] = tuple(a for a in producers[x].inputs if a not in INPUTS)
        pending.extend(deps[x])
    try:
        steps = tuple(producers[x] for x in TopologicalSorter(deps).static_order())
    except CycleError as exc:
        raise ValueError(f"Цикл в плане для «{goal}»") from exc
    require(steps and all(n.kind not in (WRITE, ACCEPT) for n in steps[:-1]),
            "Запись допустима только в конце команды")
    return steps


LAST, PRESENT, ACCEPT = "Последняя запись", "Собрать ФИО", "Принять новую строку"


def read_name(node):
    # Временные переменные плана отличаем от строковых ссылок в описаниях.
    record = (node.output, "запись")
    return (Node("Получить запись об имени", LAST, node.inputs, record),
            Node("Вернуть строку или собрать из частей", PRESENT, (record,), node.output))


def write_name(node):
    person, line = node.inputs
    old = (node.output, "прежнее ФИО")
    source = Node("Получить прежнее ФИО", READ, (person,), old, FULL_NAME)
    return (*read_name(source),
            Node("При отличии записать строку для уточнения", ACCEPT,
                 (person, line, old), node.output))


# Выбранные способы. Из того, что строку можно собрать, правило записи не следует.
METHODS = {(READ, FULL_NAME): read_name, (WRITE, FULL_NAME): write_name}


@dataclass(frozen=True)
class Plan:
    command: str
    edition: str
    source: tuple
    steps: tuple


def plan(g, command, edition, methods=METHODS):
    """Построить план на целевую редакцию можно ещё до обновления базы."""
    require(edition in (V3, V4), "Неизвестная редакция")
    goal = g.goals[command]
    source = ordered(g.nodes, goal)
    expanded = []
    for node in source:
        key = node.kind, node.prop
        if edition == V4 and key in CHANGES:
            require(key in methods, f"«{command}» — нет способа для «{node.kind}», «{node.prop}»")
            fragment = methods[key](node)
            require({x for n in fragment for x in n.inputs if x in INPUTS}
                    <= set(node.inputs), "Способ требует новых входов команды")
            expanded.extend(fragment)
        else:
            expanded.append(node)
    return Plan(command, edition, source, ordered(expanded, goal))


def perform(m, node, args):
    if node.kind == READ:
        return m.read(args[0], node.prop, *args[1:])
    if node.kind == WRITE:
        x, *context, value = args
        if node.prop == ISSUED or m.read(x, node.prop, *context) is None:
            m.put(x, node.prop, value, *context)  # Второй талон на тот же день не выдаём.
        else:
            m.db.execute("UPDATE fact SET v=? WHERE x=? AND p=? AND ctx=?",
                         (value, x, node.prop, context[0] if context else "()"))
        return value
    if node.kind == FORMAT:
        require(None not in args, "Для талона нужны надпись и номер стола")
        return f"{args[0]} — стол {args[1]}"
    if node.kind == LAST:
        rows = m.rows("SELECT raw, family, given_name, patronymic FROM current_name WHERE x=?", args[0])
        return rows[0] if rows else None
    if node.kind == PRESENT:
        if args[0] is None:
            return None
        raw, *parts = args[0]
        return raw if raw is not None else " ".join(v for v in parts if v is not None)
    if node.kind == ACCEPT:
        person, line, old = args
        if line != old:
            m.db.execute("INSERT INTO name_log(x, raw) VALUES (?, ?)", (person, line))
        return line
    raise ValueError(f"Нет исполнителя «{node.kind}»")


def run(m, prepared, arguments):
    """Проверяем основание плана и исполняем его в одной транзакции."""
    require(not m.db.in_transaction, "Закончите предыдущую команду")
    with m.change():
        write = prepared.steps[-1].kind in (WRITE, ACCEPT)
        m.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        current = V4 if m.fits(V4, EDITIONS) else V3
        require(prepared.edition == current, "План для другой редакции")
        g = graph(m)
        require(prepared.command in g.goals and
                ordered(g.nodes, g.goals[prepared.command]) == prepared.source,
                "Изменились команда или настройка бланка. Перестройте план")
        needed = {x for n in prepared.steps for x in n.inputs if x in INPUTS}
        require(needed == arguments.keys(), "Неверный состав аргументов")
        values = dict(arguments)
        for x in needed:
            require(m.fits(values[x], INPUTS[x]), f"Неверный аргумент «{x}»")
        for node in prepared.steps:
            args = tuple(values[x] for x in node.inputs)
            result = perform(m, node, args)
            if isinstance(node.output, str) and result is not None:
                require(m.fits(result, m.read(node.output, DOMAIN)), f"Неверный результат «{node.name}»")
            values[node.output] = result
        return values[g.goals[prepared.command]]


def main():
    with boarding_house() as m:
        g = graph(m)
        args = {PERSON: BORIS, DAY: TODAY}
        print(V3, run(m, plan(g, PRINT, V3), args))
        print("До установки Р4. Затронутые команды и пути к их результатам")
        for (command, (kind, prop)), path in affected(g).items():
            print(" ", command, "·", kind, prop, "·", " → ".join(path))
        try:
            plan(g, LOAD, V4, {(READ, FULL_NAME): read_name})
        except ValueError as error:
            print("Только чтение.", error)

        plans = {cmd: plan(g, cmd, V4) for cmd in g.goals}
        for cmd, p in plans.items():
            print(cmd, "·", " → ".join(n.name for n in p.steps))
        upgrade(m, VERIFIED)
        print(V4, run(m, plans[PRINT], args))
        set_parts(m, BORIS, revision(m, BORIS), "Беляев", "Борис", "Иванович")
        print("На завтра выдаём —", run(m, plans[ISSUE], {PERSON: BORIS, DAY: TOMORROW}))
        print("Сегодня выдали —", run(m, plans[COPY], args))
        run(m, plans[LOAD], {PERSON: BORIS, LINE: "Беляев Б. И."})
        print("После анкеты —", run(m, plans[PRINT], args), "·", m.read(BORIS, STATUS))
        require(graph(m) == g, "Изменились исходные описания")

        select_field(m, CODE)
        other = graph(m)
        print("Бланк с кодом гостя. Затронуты —", ", ".join(cmd for cmd, _ in affected(other)))
        print(run(m, plan(other, PRINT, V4), args))


if __name__ == "__main__":
    main()
