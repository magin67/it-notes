"""Построение отбора движений по описанию проекции."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "II. Описание и вычисление свойств" / "Механизм вычислений"))


def main():
    from itertools import product
    from movement_folds import journal, by_pos, days
    from projections import plan, project, OWNER, VALUE

    def describe(m, prop, owner, cutoff):
        p = plan(m, prop)
        fixed = {**p.fixed, p.groups[OWNER][None].name: owner}
        date = p.groups[VALUE]["П.Дата"].name
        amount = p.groups[VALUE]["П.Штук"].name

        def contribution(row):
            if row is None or row[date] > cutoff:
                return 0
            if any(row[k] != v for k, v in fixed.items()):
                return 0
            return row[amount]

        return p.base, fixed, date, amount, contribution

    with journal(sold=False) as m:
        table, eq, day, qty, part = describe(m, by_pos, "П2", days[2])
        print(table, eq, day, days[2], qty)

        def balance():
            return sum(row["П.Штук"] for _, row in project(m, by_pos, "П2")
                       if row["П.Дата"] <= days[2])

        def install(row):
            m.db.execute("DELETE FROM Движения WHERE Регистратор='Д3'")
            if row is not None:
                m.db.execute("""INSERT INTO Движения
                    (Регистратор, Номер, Позиция, Дата, Штук)
                    VALUES ('Д3',1,:Позиция,:Дата,:Штук)""", row)

        variants = [None] + [dict(Позиция=p, Дата=d, Штук=q)
            for p,d,q in product(("П1","П2"), days, (-4,-2,3))]
        assert balance() == 25
        totals = []
        for row in variants:
            install(row)
            totals.append(balance())
        for i,j in product(range(len(variants)), repeat=2):
            delta = part(variants[j]) - part(variants[i])
            assert totals[j] - totals[i] == delta
        print(len(variants)**2, "переходов")


if __name__ == "__main__":
    main()
