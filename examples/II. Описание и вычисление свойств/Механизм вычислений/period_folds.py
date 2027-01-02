"""Итоги соседних периодов. Сверка с расчётом по исходным движениям."""

import _calculation_paths


def main():
    from operator import add
    from self_description import Model
    from storage import add_storage
    from projections import add_projections, record
    from property_calls import add_calls, bind, plan

    m = Model()
    add_storage(m)
    add_projections(m)
    add_calls(m)
    methods = {"Сумма": add, "Большее": max}
    calc = "Объединение периодов"
    inputs = ("D1", "M1", "D2", "M2")
    fields = (*inputs, "D", "Кандидат", "M")

    with m.change():
        for p in methods:
            m.prop(p, p, "Целые")
            m.assign("Целые", p, "Целые")
        record(m, calc, "Р.", {a: "Целые" for a in fields}, keys=inputs)
        bind(m, "Р.M", "Большее", "Р.M1", {None: "Р.Кандидат"})
        bind(m, "Р.D", "Сумма", "Р.D1", {None: "Р.D2"})
        bind(m, "Р.Кандидат", "Сумма", "Р.D1", {None: "Р.M2"})

    order = plan(m, calc)

    def join(left, right):
        d1, m1 = left
        d2, m2 = right
        args = {"Р.D1": d1, "Р.M1": m1, "Р.D2": d2, "Р.M2": m2}
        row = order.run(m, args, methods)
        return row["Р.D"], row["Р.M"]

    print(join((25, 25), (-25, 0)))
    print(join((-25, 0), (25, 25)))
    print(join((10, 10), (0, 25)))

    from itertools import accumulate, product

    def totals(xs):
        rows = (0, 0)
        days = (0, 0)
        for x in xs:
            s, n = rows
            rows = (s + x, n + 1)
            days = join(days, (x, max(0, x)))
        return rows, days

    sequences = splits = 0
    daily_errors = split_errors = 0
    for n in range(6):
        for xs in product(range(-2, 3), repeat=n):
            sequences += 1
            amounts = (sum(xs), n)
            changes = (sum(xs), max(accumulate(xs, initial=0)))
            rows, days = totals(xs)
            assert rows == amounts
            daily_errors += days != changes
            for k in range(n + 1):
                splits += 1
                (s1, n1), left = totals(xs[:k])
                (s2, n2), right = totals(xs[k:])
                assert (s1 + s2, n1 + n2) == amounts
                split_errors += join(left, right) != changes

    print(sequences, splits, daily_errors, split_errors)
    m.db.close()


if __name__ == "__main__":
    main()
