"""Как использовать расчёт для общей сборки дважды и восстановить оба вклада."""

import _calculation_paths


def main():
    from graphlib import TopologicalSorter, CycleError

    def compute(roots, requests, calculate):
        uses = {}
        pending = list(roots)
        while pending:
            key = pending.pop()
            if key in uses:
                continue
            uses[key] = requests(key)
            pending.extend(uses[key].values())

        deps = {key: set(places.values()) for key, places in uses.items()}
        order = list(TopologicalSorter(deps).static_order())
        answers = {}
        for key in order:
            inputs = {place: answers[other] for place, other in uses[key].items()}
            answers[key] = calculate(key, inputs)
        return answers, uses

    P = "Потребность на единицу"
    slot = "Р.На единицу"
    purchased = {"Винт", "Шайба"}
    parts = {
        "У": {1: ("А", 2), 2: ("Б", 1)},
        "А": {1: ("К", 1), 2: ("Шайба", 1)},
        "Б": {1: ("К", 2)},
        "К": {1: ("Винт", 2)},
    }

    def requests(key):
        _, x, d = key
        if x in purchased:
            return {}
        if not parts.get(x):
            raise ValueError("Нет состава у " + x)
        return {(slot, i): (P, child, d) for i, (child, q) in parts[x].items()}

    def calculate(key, inputs):
        _, x, d = key
        if x in purchased:
            return int(x == d)
        return sum(q * inputs[slot, i] for i, (child, q) in parts[x].items())

    root = (P, "У", "Винт")
    common = (P, "К", "Винт")
    answers, uses = compute([root], requests, calculate)
    print(answers[root], answers[common])
    print(sorted((key[1], i) for key in uses
                 for (field, i), other in uses[key].items() if other == common))

    def breakdown(root, answers, uses):
        todo = [(root, (), 1)]
        while todo:
            key, path, qty = todo.pop()
            if not uses[key] and answers[key]:
                yield path, qty * answers[key]
            for (field, i), child in uses[key].items():
                norm = parts[key[1]][i][1]
                todo.append((child, path + (i,), qty * norm))

    print(sorted(breakdown(root, answers, uses)))
    roots = [(P, "У", d) for d in sorted(purchased)]
    values, links = compute(roots, requests, calculate)
    print({key[2]: values[key] for key in roots})

    from contextlib import closing
    from document_lines import DocumentLines

    T = "Итог по строку"
    before = ("Д.Предыдущий итог", None)

    def invoice(db, doc):
        rows, last = {}, 0
        for i, amount in db.execute("""
            SELECT НомерСтроки, Количество * Цена FROM Товары
            WHERE Владелец = ? ORDER BY НомерСтроки
        """, (doc,)):
            rows[i] = last, amount
            last = i

        def requests(key):
            _, owner, i = key
            return {before: (T, owner, rows[i][0])} if i else {}

        def calculate(key, inputs):
            i = key[2]
            if not i:
                return (0, 0)
            s, n = inputs[before]
            return (s + rows[i][1], n + 1)

        return compute([(T, doc, last)], requests, calculate)

    with closing(DocumentLines()) as docs:
        docs.db.execute("""UPDATE Товары SET НомерСтроки = 7
                           WHERE Владелец = 'Н1' AND НомерСтроки = 3""")
        totals, previous = invoice(docs.db, "Н1")
        print([(key[2], value) for key, value in totals.items()])

    # Изменение спецификации Б

    from self_description import Model
    from storage import add_storage
    from projections import add_projections, record
    from property_calls import add_calls, generate, bind, plan
    from operator import mul

    m = Model()
    add_storage(m)
    add_projections(m)
    add_calls(m)
    I, X, D = "Целые", "Изделия", "Покупные"
    with m.change():
        for c in (X, D, "Сборочные единицы"):
            m.category(c)
        for x in set(parts) | purchased:
            m.register(x, X)
            m.include(x, D if x in purchased else "Сборочные единицы")
        record(m, "Деталь и номер", "С.", {"Деталь": D, "Номер": I})
        for p, owner, ctx, result in [
            (P, X, D, I),
            ("Компонент", X, I, X),
            ("Норма", X, I, I),
            ("Произведение", I, I, I),
            ("Вклад строки", X, "Деталь и номер", I),
        ]:
            m.prop(p, p, result)
            m.assign(owner, p, ctx)
    generate(m, X, P, "Изделие", "Расчёт потребности", "П")
    generate(m, X, "Вклад строки", "Изделие", "Расчёт вклада", "Р",
             {"Компонент": "Компонент", "Норма": "Норма", "На единицу": P})
    with m.change():
        bind(m, "Р.Вклад строки", "Произведение", "Р.Норма", {None: slot})
        bind(m, slot, P, "Р.Компонент", {None: "Р.Деталь"})
        bind(m, "Р.Норма", "Норма", "Р.Изделие", {None: "Р.Номер"})
        bind(m, "Р.Компонент", "Компонент", "Р.Изделие", {None: "Р.Номер"})
    program = plan(m, "Расчёт вклада")

    methods = {
        "Компонент": lambda x, i: parts[x][i][0],
        "Норма": lambda x, i: parts[x][i][1],
        "Произведение": mul,
    }

    def arguments(x, d, i):
        return {"Р.Изделие": x, "Р.Деталь": d, "Р.Номер": i}

    def bound(key):
        _, x, d = key
        if x in purchased:
            return {}
        if not parts.get(x):
            raise ValueError("Нет состава у " + x)
        links = {}
        for i in parts[x]:
            row = arguments(x, d, i)
            for dest, call in program.calls.items():
                owner = row[call.owner]
                arg = row[call.context[None]]
                if call.prop == P:
                    links[dest, i] = (call.prop, owner, arg)
                    break
                row[dest] = methods[call.prop](owner, arg)
        return links

    ready, attached = compute([root], bound, calculate)
    assert (ready, attached) == (answers, uses)
    methods[P] = lambda x, d: ready[P, x, d]
    for x in ("А", "Б"):
        row = program.run(m, arguments(x, "Винт", 1), methods)
        print(x, row["Р.Компонент"], row[slot], row["Р.Вклад строки"])
    m.db.close()

    parts["Б"][1] = ("К", 3)
    revised, places = compute([root], requests, calculate)
    print(revised[root], sorted(breakdown(root, revised, places)))


if __name__ == "__main__":
    main()
