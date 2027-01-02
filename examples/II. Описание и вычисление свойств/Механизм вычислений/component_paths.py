"""Пути от изделия к деталям и проверка типа следующего состояния."""

import _calculation_paths


def main():
    from collections import Counter
    from contextlib import closing
    from document_lines import DocumentLines

    def finish(start, steps, mark):
        pending = [((), (), start)]
        result = []
        while pending:
            path, ancestors, state = pending.pop()
            label = mark(state)
            chain = ancestors + (label,)
            if label in ancestors:
                raise ValueError("Цикл " + " → ".join(map(str, chain)))
            branches = steps(state)
            if not branches:
                result.append((path, state))
            for number, child in reversed(sorted(branches.items())):
                pending.append((path + (number,), chain, child))
        return result

    def invoice(state):
        doc, last, amount, count = state
        row = docs.db.execute("""
            SELECT НомерСтроки, Количество * Цена FROM Товары
            WHERE Владелец = ? AND НомерСтроки > ?
            ORDER BY НомерСтроки LIMIT 1
        """, (doc, last)).fetchone()
        if row is None:
            return {}
        number, value = row
        return {number: (doc, number, amount + value, count + 1)}

    with closing(DocumentLines()) as docs:
        docs.db.execute("""UPDATE Товары SET НомерСтроки = 7
                           WHERE Владелец = 'Н1' AND НомерСтроки = 3""")
        print(finish(("Н1", 0, 0, 0), invoice, lambda x: x[:2]))

    purchased = {"Винт", "Шайба"}
    parts = {
        "У": {1: ("А", 2), 2: ("Б", 1)},
        "А": {1: ("Винт", 2), 2: ("Шайба", 1)},
        "Б": {1: ("Винт", 4)},
    }

    def components(state):
        item, qty = state
        if item in purchased:
            return {}
        if not parts.get(item):
            raise ValueError("Нет состава у " + item)
        return {i: (part, qty * norm)
                for i, (part, norm) in parts[item].items()}

    def demand(item, qty):
        leaves = finish((item, qty), components, lambda x: x[0])
        total = Counter()
        for path, (part, number) in leaves:
            print(path, part, number)
            total[part] += number
        return dict(total)

    print(demand("У", 1))

    # Проверка типа следующего состояния

    from self_description import Model, require
    from storage import add_storage
    from projections import record
    from property_calls import fixed_context

    m = Model()
    add_storage(m)
    doc_type, need_type = "Состояние подсчёта", "Потребность"
    count_rows, expand = "Подсчёт накладной", "Развёртывание спецификации"
    by_row, by_part = "Шаг по накладной", "Шаг по составу"
    with m.change():
        for name in ("Документы", "Изделия", "Расчёты"):
            m.category(name)
        record(m, doc_type, "Д.", {"Документ": "Документы", "Последняя": "Целые",
                                   "Сумма": "Целые", "Строк": "Целые"})
        record(m, need_type, "П.", {"Изделие": "Изделия", "Количество": "Целые"})
        m.prop("Продолжения", "Продолжения", "Свойства")
        m.assign("Расчёты", "Продолжения", "Пустой контекст")
        for task, step, category in ((count_rows, by_row, doc_type),
                                     (expand, by_part, need_type)):
            m.register(task, "Расчёты")
            m.prop(step, step, category)
            m.assign(category, step, "Целые")
            m.put(task, "Продолжения", step)

    def prepare(task, category):
        step = m.read(task, "Продолжения")
        require(m.attr(step, "С.Тип") == category, "Неверный тип ответа")
        require(fixed_context(m, category, step) == "Целые", "Неверный контекст")
        return {by_row: invoice, by_part: components}[step]

    row_step = prepare(count_rows, doc_type)
    assert row_step is invoice
    step = prepare(expand, need_type)
    print(finish(("У", 1), step, lambda x: x[0]))
    m.db.close()


if __name__ == "__main__":
    main()
