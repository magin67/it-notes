"""Договорные цены и полнота копии."""


def check_version():
    """Цена изменилась при прежней версии накладной."""
    import sqlite3
    from contextlib import closing

    def connection():
        return closing(sqlite3.connect(
            "file:invoice45?mode=memory&cache=shared",
            uri=True, isolation_level=None))

    def trial(new_price, check_price):
        with connection() as s1, connection() as s2:
            s1.executescript('''
                CREATE TABLE invoice(version, qty, price);
                INSERT INTO invoice VALUES (7, 2, 100);
                CREATE TABLE contract(price);
                INSERT INTO contract VALUES (100);
            ''')
            version, price = s1.execute(
                "SELECT version, price FROM invoice").fetchone()
            qty, remainder = divmod(300, price)
            assert remainder == 0
            s1.execute("UPDATE contract SET price = ?", (new_price,))

            sql = "UPDATE invoice SET qty = ?, version = version + 1 WHERE version = ?"
            if check_price:
                sql += " AND price = (SELECT price FROM contract)"
            changed = s2.execute(sql, (qty, version)).rowcount
            row = s2.execute("SELECT version, qty FROM invoice").fetchone()
            return changed, row

    assert trial(100, True) == (1, (8, 3))
    assert trial(120, False) == (1, (8, 3))
    assert trial(120, True) == (0, (7, 2))


def editions():
    """Два дня отгрузки и пять редакций цен."""
    editions = [
        (20,  9, "Р1", 100, 40),
        (28, 10, "Р2", 150, 40),
        (20, 11, "Р3", 100, 45),
        (20, 12, "Р4", 120, 45),
        (20, 13, "Р5", 100, 45),
    ]

    def choose(day, hour):
        candidates = [r for r in editions if r[0] <= day and r[1] <= hour]
        if not candidates:
            return None
        return max(candidates, key=lambda r: (r[0], r[1]))[2:]

    assert choose(26, 8) is None
    assert choose(26, 12) == ("Р4", 120, 45)
    assert choose(28, 12) == ("Р2", 150, 40)
    for day in (26, 28):
        print(day, [choose(day, h)[0] for h in range(9, 14)])


def coverage():
    """Как отличить отсутствие цены от пробела в копии."""
    from itertools import combinations, product

    def subsets(xs):
        xs = tuple(xs)
        for size in range(len(xs) + 1):
            yield from combinations(xs, size)

    keys = set(product(("Д1", "Д2"), ("Стол", "Стул", "Шкаф")))
    cases = [frozenset(s) for s in subsets(keys)]
    fragments = [
        (12, {("Д2", "Стол"), ("Д1", "Стул")}),
        (11, {("Д2", "Стул")}),
        (12, {("Д2", "Стол"), ("Д2", "Шкаф")}),
    ]

    def enough(known, query):
        answers = {}
        for database in cases:
            visible = database & known
            answer = database & query
            if answers.setdefault(visible, answer) != answer:
                return False
        return True

    total = unique = 0
    for hour in (11, 12, 13):
        per_hour = 0
        for copy in subsets(fragments):
            known = set().union(*(area for until, area in copy if until >= hour))
            for query in cases:
                ok = enough(known, query)
                assert ok == (not (query - known))
                total += 1
                per_hour += ok
        unique += per_hour
        print(hour, per_hour)
    assert (unique, total) == (93, 1536)


def batch_prices():
    """Две цены для трёх позиций."""
    rows = [("Н2.1", "Стол", 100), ("Н2.2", "Стол", 100), ("Н2.3", "Стул", 30)]
    prices = {("Р4", "Стол"): 120, ("Р4", "Стул"): 45}
    waiting = {}
    for line, item, price in rows:
        waiting.setdefault(("Р4", item), []).append((line, price))

    wrong = set()
    for key, users in waiting.items():
        answer = prices[key]
        print(key, [line for line, price in users])
        wrong.update(line for line, price in users if price != answer)
    assert len(waiting) == 2
    print(sorted(wrong))


if __name__ == "__main__":
    check_version()
    editions()
    coverage()
    batch_prices()
