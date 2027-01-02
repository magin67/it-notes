"""От описания регистра до SQL. Два обращения к Р0 и выбор способа расчёта."""

import _calculation_paths


def main():
    graph = """
    Испытания   Соединить  Ситуации    Условия
    Ошибки      Вычесть    Испытания   Успехи
    Отклонены   Оставить   Ошибки      axrg
    Группы      Оставить   Испытания   axrg
    Приняты     Вычесть    Группы      Отклонены
    ПоГруппам   Оставить   Приняты     axr
    Номера      Оставить   Правила     ar
    СУсловиями  Оставить   Условия     ar
    БезУсловий  Вычесть    Номера      СУсловиями
    ДляВсех     Соединить  Ситуации    БезУсловий
    Подходят    Объединить ПоГруппам   ДляВсех

    Другие      Заменить   Номера      rs
    Пары        Соединить  Номера      Другие
    ПодходятS   Заменить   Подходят    rs
    ОбластьR    Соединить  Пары        Подходят
    ОбластьS    Соединить  Пары        ПодходятS
    ТолькоR     Вычесть    ОбластьR    ОбластьS
    ЕстьR       Оставить   ТолькоR     ars
    ТолькоS     Вычесть    ОбластьS    ОбластьR
    ЕстьS       Оставить   ТолькоS     ars
    Строже      Вычесть    ЕстьR       ЕстьS

    Вытеснение  Соединить  Строже      ПодходятS
    Исключить   Оставить   Вытеснение  axr
    Остались    Вычесть    Подходят    Исключить
    СРесурсом   Соединить  Остались    Правила
    Ответы      Оставить   СРесурсом   axm
    Покрыты     Оставить   Ответы      ax
    Пропуски    Вычесть    Ситуации    Покрыты
    Копия       Заменить   Ответы      mn
    Сравнения   Соединить  Ответы      Копия
    Коллизии    Различны   Сравнения   mn
    """

    from self_description import Model, require
    from storage import add_storage
    from projections import add_projections, record
    from property_calls import add_calls, bind, plan, fixed_context

    m = Model()
    add_storage(m)
    add_projections(m)
    add_calls(m)
    G = "Выбор по регистру правил"
    M = "Способ вычисления"
    rel = "Отношения"
    sources = {"Ситуации": "ax", "Правила": "arm",
               "Условия": "argc", "Успехи": "axrgc"}
    binary = {"Соединить", "Объединить", "Вычесть"}
    steps = [line.split() for line in graph.splitlines() if line.strip()]
    fields = {name: rel for name in sources}
    for dest, op, left, right in steps:
        if op not in binary:
            fields[right] = "Строки"

    with m.change():
        m.category(rel)
        m.category("Способы")
        m.category("Обращения")
        m.prop(M, M, "Способы")
        m.assign("Обращения", M)
        for op in binary | {"Оставить", "Заменить", "Различны"}:
            m.prop(op, op, rel)
            m.assign(rel, op, rel if op in binary else "Строки")
        record(m, G, "В.", {**fields, **{d: rel for d, *_ in steps}}, fields)
        m.include(G, "Способы")
        for dest, op, left, right in reversed(steps):
            bind(m, "В." + dest, op, "В." + left, {None: "В." + right})

    # От описания к запросу

    def translate(program):
        tables = {"В." + name: (name, cols) for name, cols in sources.items()}
        clauses = []
        for i, (dest, call) in enumerate(program.calls.items()):
            left, a = tables[call.owner]
            op, key = call.prop, call.context[None]
            cols = a
            sql = f"SELECT * FROM {left}"
            if op in binary:
                right, b = tables[key]
                if op == "Соединить":
                    cols += "".join(c for c in b if c not in a)
                    sql += f" NATURAL JOIN {right}"
                else:
                    require(a == b, "Разные составы колонок")
                    sign = "EXCEPT" if op == "Вычесть" else "UNION"
                    sql += f" {sign} SELECT * FROM {right}"
            else:
                arg = key[2:]
                if op == "Оставить":
                    require(set(arg) <= set(a), "Нет колонки")
                    cols = arg
                    sql = f"SELECT DISTINCT {','.join(cols)} FROM {left}"
                elif op == "Заменить":
                    old, new = arg
                    require(old in a and new not in a, "Неверная замена")
                    cols = a.replace(old, new)
                else:
                    u, v = arg
                    require(op == "Различны" and {u, v} <= set(a), "Неверное сравнение")
                    sql += f" WHERE {u} <> {v}"
            name = f"t{i}"
            clauses.append(f"{name}({','.join(cols)}) AS ({sql})")
            tables[dest] = name, cols

        def output(dest, columns):
            table, cols = tables["В." + dest]
            require(cols == columns, "Неверный состав результата")
            return table

        ans, gaps = output("Ответы", "axm"), output("Пропуски", "ax")
        bad = output("Коллизии", "axmn")
        return "WITH " + ",\n".join(clauses) + f"""
            SELECT a, x, m, CASE WHEN flag IS NULL THEN 'Выбран' ELSE 'Коллизия' END
            FROM {ans} LEFT JOIN (SELECT DISTINCT a, x, 1 AS flag FROM {bad}) USING (a, x)
            UNION ALL SELECT a, x, NULL, 'Пропуск' FROM {gaps}
            ORDER BY 1, 2, 3"""

    # Первое чтение Р0

    db = m.db
    db.executescript("""
    CREATE TABLE Ситуации (a, x, PRIMARY KEY (a,x)) WITHOUT ROWID;
    CREATE TABLE Правила (a, r, m NOT NULL, PRIMARY KEY (a,r)) WITHOUT ROWID;
    CREATE TABLE Условия (a, r, g, c, PRIMARY KEY (a,r,g,c),
        FOREIGN KEY (a,r) REFERENCES Правила) WITHOUT ROWID;
    CREATE TABLE Успехи (a, x, r, g, c, PRIMARY KEY (a,x,r,g,c),
        FOREIGN KEY (a,x) REFERENCES Ситуации,
        FOREIGN KEY (a,r,g,c) REFERENCES Условия) WITHOUT ROWID;
    """)
    db.execute("INSERT INTO Правила VALUES (?, 'Р0', ?)", (M, G))

    def start():
        require(fixed_context(m, "Обращения", M) == "Пустой контекст", "Нужен ()")
        require(m.attr(M, "С.Тип") == "Способы", "Неверный тип ответа")
        rows = m.rows("SELECT r, m FROM Правила WHERE a=?", M)
        require(len(rows) == 1, "Нужна одна начальная привязка")
        require(not m.rows("SELECT 1 FROM Условия WHERE a=?", M), "Есть условие")
        _, name = rows[0]
        require(m.fits(name, "Способы"), "Нет описания способа")
        return name, translate(plan(m, name))

    initial, query = start()

    # Второе чтение Р0 по общим правилам

    import order_filters as f

    def supply(a, cases, rules):
        for x in cases:
            db.execute("INSERT INTO Ситуации VALUES (?,?)", (a, x))
        for r, value, tests in rules:
            db.execute("INSERT INTO Правила VALUES (?,?,?)", (a, r, value))
            for g, c, kind, arg in tests:
                db.execute("INSERT INTO Условия VALUES (?,?,?,?)", (a, r, g, c))
                for x, values in cases.items():
                    if f.matches(values[c], kind, arg):
                        db.execute("INSERT INTO Успехи VALUES (?,?,?,?,?)",
                                   (a, x, r, g, c))

    def result(a, statement=query):
        return [(x, value, state) for key, x, value, state in m.rows(statement) if key == a]

    supply(M, {"Все": {}}, [])
    assert result(M) == [("Все", initial, "Выбран")]

    T = "Итог по строку"
    supply(T, {i: {"Номер": i} for i in (0, 1, 2, 7)}, [
        ("Р2", "Пустой итог", [(1, "Номер", f.LIST, [0])]),
        ("Р3", "Дополнить предыдущий итог", [(1, "Номер", f.GREATER, 0)])])
    print(result(T))

    P = "Потребность на единицу"
    buy, make = "Сравнить с деталью", "Развернуть состав"
    cases = {x + str(v): {"Изделие": x, "Вариант": v}
             for x in ("У", "А", "Б", "К", "Винт", "Шайба") for v in (1, 2)}
    only_b = (1, "Изделие", f.LIST, ["Б"])
    supply(P, cases, [
        ("Р5", buy, [(1, "Изделие", f.LIST, ["Винт", "Шайба", "Б"])]),
        ("Р6", make, [(1, "Изделие", f.LIST, ["У", "А", "Б", "К"])]),
        ("Р9", buy, [only_b, (1, "Вариант", f.LIST, [1])]),
        ("Р10", make, [only_b, (1, "Вариант", f.LIST, [2])])])
    print([row for row in result(P) if row[0] in ("Б1", "Б2")])

    # Два признака кабеля

    from itertools import product

    pairs = {str(x) + str(y): {"М": x, "Ф": y} for x, y in product((0, 1), repeat=2)}
    measure = (1, "М", f.LIST, [1])
    packed = (1, "Ф", f.LIST, [1])
    rules = [("Р1", "По длине", [measure]),
             ("Р2", "По фасовке", [packed]),
             ("Р3", "По виду запаса", [measure, packed])]
    limit = {1: [("М", f.LIST, [0])], 2: [("Ф", f.LIST, [1])]}
    for label, groups in [("Независимы", {}), ("Включение", limit)]:
        allowed = {k: v for k, v in pairs.items()
                   if not groups or f.matching_groups(groups, v)}
        for n in (2, 3):
            name = f"{label}, правил {n}"
            supply(name, allowed, rules[:n])
            print(name, [row for row in result(name) if row[0] == "11"])

    # Норма запаса и минимальная партия заказа

    N, L = "Минимальный остаток", "Минимальная партия заказа"
    supply(N, {"Все": {}}, [("Р11", G, [])])
    supply(L, {"Все": {}}, [("Р12", G, [])])
    prepared = {initial: query}

    def norms(prop):
        rows = result(prop)
        require(len(rows) == 1 and rows[0][2] == "Выбран", "Проверьте способ")
        _, how, _ = rows[0]
        return result("Значения." + prop, prepared[how])

    cases = {t + " " + w: {"Товар": t, "Склад": w}
             for t in ("Т1", "Т2") for w in ("Новый", "Северный", "Выставочный")}
    t1 = (1, "Товар", f.LIST, ["Т1"])
    supply("Значения." + N, cases, [
        ("Р1", 10, [t1]),
        ("Р2", 50, [t1, (1, "Склад", f.LIST, ["Северный"])]),
        ("Р3", 0, [t1, (1, "Склад", f.LIST, ["Выставочный"])])])
    supply("Значения." + L, cases, [("Р1", 30, [t1])])
    print(norms(N))
    print(norms(L))
    db.execute("UPDATE Правила SET m=12 WHERE a=? AND r='Р1'", ("Значения." + N,))
    print(norms(N))
    db.close()


if __name__ == "__main__":
    main()
