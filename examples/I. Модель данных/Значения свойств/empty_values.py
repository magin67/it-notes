"""Пять отборов по одной ведомости. Что меняется при отсутствии правила или значения?"""


def main():
    from contextlib import closing
    from dataclasses import replace
    import property_queries as q

    day = "2026-07-01"
    query = q.Query(q.PRODUCTS, q.ANY, day, (q.STOCK, q.NORM), common_only=False)
    with closing(q.QueryBook()) as book:
        book.rules.set_rule(day, "Т1", q.NORM, "Южный", None, None)
        rows = book.query(query).rows
        for r in rows:
            print(r[q.OWNER], r[q.STORE], q.render(r, q.STOCK), q.render(r, q.NORM))
        book.db.execute("CREATE TEMP TABLE Ведомость (Норма INTEGER, Состояние TEXT)")
        book.db.executemany("INSERT INTO Ведомость VALUES (?, ?)",
                            [(r[q.NORM], r[q.state(q.NORM)]) for r in rows])
        for condition in ("Норма > 0", "NOT (Норма > 0)", "(Норма > 0) IS NOT TRUE",
                          "Норма IS NULL", "Состояние = 'Нет правила'"):
            sql = "SELECT count(*) FROM Ведомость WHERE " + condition
            print(condition, book.db.execute(sql).fetchone()[0])
        for op, value in ((q.EMPTY, None), (q.STATUS, "Нет правила")):
            filtered = replace(query, where=((q.NORM, op, value),))
            print(op, value or "", len(book.query(filtered).rows))


if __name__ == "__main__":
    main()
