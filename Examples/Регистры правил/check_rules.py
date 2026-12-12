"""Проверки примеров серии «Регистры правил». Python 3.10+, стандартная библиотека."""

import logging
import sqlite3
import unittest
from bisect import bisect_left, bisect_right
from contextlib import closing
from itertools import product
from operator import ge, le


def boundary(marks, x, mode):
    """Отметки отсортированы. None означает отсутствие границы, 0 допустим."""
    if mode == "floor":
        i = bisect_right(marks, x) - 1
        return marks[i] if i >= 0 else None
    if mode == "ceiling":
        i = bisect_left(marks, x)
        return marks[i] if i < len(marks) else None
    raise ValueError(mode)


def maximal(areas, point):
    """Возвращает индексы всех наиболее узких областей, сохраняя дубликаты."""
    candidates = [i for i, area in enumerate(areas) if point in area]
    return {i for i in candidates if not any(areas[j] < areas[i] for j in candidates)}


def subsets(domain):
    for bits in product((False, True), repeat=len(domain)):
        yield {x for x, bit in zip(domain, bits) if bit}


class Rules(unittest.TestCase):
    def test_activity(self):
        domain = {0, 1, 2}
        # Все упорядоченные тройки областей, включая повторы и пустые области.
        for areas in product(subsets(domain), repeat=3):
            active = [a.difference(*(b for b in areas if b < a)) for a in areas]
            for x in domain:
                self.assertEqual(maximal(areas, x), {i for i, w in enumerate(active) if x in w})

    def test_same_areas(self):
        week = set(range(7))
        weekend = {5, 6}
        areas = [week, week, weekend]
        self.assertEqual(maximal(areas, 1), {0, 1})
        self.assertEqual(maximal(areas, 5), {2})
        for x in week:
            self.assertEqual(maximal(areas + [week - weekend], x), {2 if x in weekend else 3})
        ages = set(range(100))
        self.assertEqual(maximal([ages, {x for x in ages if x >= 0}], 70), {0, 1})

    def test_prices_and_masks(self):
        domain = set(product((1, 2), repeat=2))
        masks = [set(), {0}, {1}, {0, 1}]
        areas = [{p for p in domain if all(p[i] == (2, 1)[i] for i in m)} for m in masks]
        expected = {(1, 2): {0}, (2, 2): {1}, (1, 1): {2}, (2, 1): {1, 2}}
        for p, winners in expected.items():
            self.assertEqual(maximal(areas[:3], p), winners)
            self.assertEqual(maximal(areas, p), {3} if p == (2, 1) else winners)
        for i, j in product(range(4), repeat=2):
            self.assertEqual(areas[i] < areas[j], masks[i] > masks[j])
        allowed = {(1, 2), (2, 1)}
        self.assertEqual(areas[1] & allowed, areas[2] & allowed)

    def test_tree(self):
        parent = {"Все": None, "Север": "Все", "Юг": "Все",
                  "П1": "Север", "П2": "Север", "П3": "Юг"}
        # Независимое представление тех же ветвей как явных множеств.
        branches = {
            "Все": set(parent),
            "Север": {"Север", "П1", "П2"},
            "Юг": {"Юг", "П3"},
            "П1": {"П1"}, "П2": {"П2"}, "П3": {"П3"},
        }

        def path_to_root(x):
            while x is not None:
                yield x
                x = parent[x]

        def nearest(x, assigned):
            return next((h for h in path_to_root(x) if h in assigned), None)

        discounts = {"Все": 2, "Север": 5, "П1": 0}
        self.assertEqual([discounts[nearest(x, discounts)] for x in ("П1", "П2", "П3")], [0, 5, 2])
        del discounts["П1"]
        self.assertEqual(discounts[nearest("П1", discounts)], 5)

        for assigned in subsets(parent):
            nodes = sorted(assigned)
            areas = [branches[h] for h in nodes]
            for x in parent:
                h = nearest(x, assigned)
                winners = {nodes[i] for i in maximal(areas, x)}
                self.assertEqual(winners, set() if h is None else {h})
                path = list(path_to_root(x))[::-1]
                marks = [k for k, node in enumerate(path) if node in assigned]
                k = boundary(marks, len(path) - 1, "floor")
                self.assertEqual(h, None if k is None else path[k])

        # Если доступны только листья, две разные вершины дают одну область.
        leaves = {"П1", "П2", "П3"}
        pair = [branches["Юг"], branches["П3"]]
        self.assertEqual(maximal(pair, "П3"), {1})
        self.assertEqual(maximal([a & leaves for a in pair], "П3"), {0, 1})
        # Общее подразделение у двух ветвей с разными наборами потомков.
        self.assertEqual(maximal([branches["Север"], branches["Юг"] | {"П2"}], "П2"), {0, 1})

    def test_logging_levels(self):
        shop = logging.getLogger("shop")
        north = shop.getChild("north")
        p2 = north.getChild("p2")
        for logger, level in [(shop, logging.WARNING), (north, logging.INFO), (p2, logging.NOTSET)]:
            self.addCleanup(logger.setLevel, logger.level)
            logger.setLevel(level)
        self.assertEqual(p2.getEffectiveLevel(), logging.INFO)
        north.setLevel(logging.NOTSET)
        self.assertEqual(p2.getEffectiveLevel(), logging.WARNING)

    def test_laminar(self):
        domain = {0, 1, 2}
        nonempty = [frozenset(a) for a in subsets(domain) if a]
        for family in subsets(nonempty):
            laminar = all(a.isdisjoint(b) or a <= b or b <= a for a in family for b in family)
            unique = True
            for enabled in subsets(family):
                areas = list(enabled)
                for x in domain:
                    count = len(maximal(areas, x))
                    covered = any(x in a for a in areas)
                    if count != (1 if covered else 0):
                        unique = False
            self.assertEqual(unique, laminar, family)

    def test_two_floors(self):
        rows = [(60, 7), (40, 14)]
        joint = tuple(map(max, zip(*rows)))
        self.assertNotIn(joint, rows)
        domain = set(product((40, 45, 60, 65, 70), (7, 8, 14, 16, 18)))
        areas = [{(a, d) for a, d in domain if a >= x and d >= y} for x, y in rows]
        self.assertEqual(maximal(areas, (65, 8)), {0})
        self.assertEqual(maximal(areas, (45, 16)), {1})
        self.assertEqual(maximal(areas, (70, 18)), {0, 1})
        areas.append({(a, d) for a, d in domain if a >= joint[0] and d >= joint[1]})
        self.assertEqual(areas[2], areas[0] & areas[1])
        self.assertEqual(maximal(areas, (60, 14)), {2})
        self.assertEqual(maximal(areas, (70, 18)), {2})

    def test_order_and_inclusion(self):
        domain = range(5)
        for marks in subsets(domain):
            ordered = sorted(marks)
            for mode, match in (("floor", le), ("ceiling", ge)):
                areas = [{x for x in domain if match(b, x)} for b in ordered]
                for x in domain:
                    values = [ordered[i] for i in maximal(areas, x)]
                    result = boundary(ordered, x, mode)
                    self.assertEqual(values, [] if result is None else [result])

    def test_zero_discount(self):
        rates = {0: 100, 4: 50, 16: 0}
        ages = (3, 4, 5, 15, 16, 70)
        chosen = [boundary(sorted(rates), x, "floor") for x in ages]
        self.assertEqual(chosen, [0, 4, 4, 4, 16, 16])
        self.assertEqual([rates[b] for b in chosen], [100, 50, 50, 50, 0, 0])

    def test_floor_ceiling_grid(self):
        # Для нижних и верхних границ проверяем все непустые части сетки 2 × 2.
        grid = set(product((0, 14), (3, 7)))
        domain = set(product((0, 14, 18), (1, 3, 5, 7)))
        for rows in subsets(grid):
            ordered = sorted(rows)
            areas = [{(x, y) for x, y in domain if x >= a and y <= b} for a, b in ordered]
            for point in domain:
                matches = [r for r, area in zip(ordered, areas) if point in area]
                if not matches:
                    self.assertFalse(maximal(areas, point))
                    continue
                pair = max(a for a, b in matches), min(b for a, b in matches)
                best = {ordered[i] for i in maximal(areas, point)}
                if pair in rows:
                    self.assertEqual(best, {pair})
                else:
                    self.assertGreater(len(best), 1)

    def test_named_intervals(self):
        def category(age, start=60):
            b = boundary([0, 14, start], age, "floor")
            return {0: "Дети", 14: "Взрослые", start: "Пожилые"}[b]

        self.assertEqual(category(14), "Взрослые")
        ages = range(100)
        self.assertEqual(sum(a >= 14 for a in ages), 86)
        self.assertEqual(sum(category(a) == "Взрослые" for a in ages), 46)
        self.assertEqual([a for a in ages if category(a) != category(a, 65)], list(range(60, 65)))
        discounts = {"У1": {"Пожилые": 10, "Все": 0}, "У2": {"Все": 5}}
        for owner, age, expected in (("У1", 59, 0), ("У1", 60, 10), ("У1", 70, 10), ("У2", 70, 5)):
            rates = discounts[owner]
            self.assertEqual(rates.get(category(age), rates["Все"]), expected)

    def test_amplitudes(self):
        marks, levels = [0, 14, 60], [100, 120, 90]
        values = dict(zip(marks, levels))
        forward = [v - u for u, v in zip([0] + levels, levels)]
        backward = [u - v for u, v in zip(levels, levels[1:] + [0])]
        for x in range(-1, 72):
            from_left = sum(g for b, g in zip(marks, forward) if b <= x)
            from_right = sum(g for b, g in zip(marks, backward) if b >= x)
            # В этой проверке явно заданы нулевые фоны по внешним краям.
            self.assertEqual(from_left, values.get(boundary(marks, x, "floor"), 0))
            self.assertEqual(from_right, values.get(boundary(marks, x, "ceiling"), 0))
            self.assertEqual(from_left, levels[-1] - sum(g for b, g in zip(marks, forward) if b > x))

    def test_preferences(self):
        dates = [d for d in (15, 17, 23, 25, 30) if 20 <= d <= 25]
        self.assertEqual(boundary(dates, 24, "floor"), 23)
        self.assertEqual(boundary(dates, 24, "ceiling"), 25)
        self.assertEqual(abs(23 - 24), abs(25 - 24))
        self.assertEqual(boundary(dates, 23, "ceiling"), 23)
        self.assertEqual(min(d for d in dates if d > 23), 25)
        self.assertIsNone(boundary(dates, 26, "ceiling"))

    def test_settings(self):
        names = ("Режим", "ДатаРождения", "Квалификация")
        users = ("Иванов", "Петров")
        everyone = set(users)
        rows = [
            (names[0], everyone, 8),
            (names[0], {users[0]}, 6),
            (names[1], everyone, "01.01.1980"),
            (names[1], {users[0]}, "15.02.1987"),
            (names[1], {users[1]}, "09.12.2008"),
            (names[2], {users[1]}, "Средняя"),
        ]
        results = {}
        for input_id, user in enumerate((*users, users[0])):
            for name in names:
                areas = [group if key == name else set() for key, group, _ in rows]
                results[input_id, name] = [(i + 1, rows[i][2]) for i in sorted(maximal(areas, user))]
        actual = [[results[q, name] for name in names] for q in range(3)]
        self.assertEqual(actual[0], [[(2, 6)], [(4, "15.02.1987")], []])
        self.assertEqual(actual[1], [[(1, 8)], [(5, "09.12.2008")], [(6, "Средняя")]])
        self.assertEqual(actual[0], actual[2])
        self.assertEqual([v for _, v in results[0, "Режим"] if v >= 7], [])


def batch(connection, version, mode):
    """Аналог запроса из раздела 11.1. В текст попадает только выбранная пара констант."""
    aggregate, comparison = {"floor": ("MAX", "<="), "ceiling": ("MIN", ">=")}[mode]
    sql = f"""
        WITH best AS (
            SELECT q.id, q.scale, {aggregate}(r.mark) AS mark
            FROM inputs AS q JOIN rules AS r
              ON r.version = :version AND r.scale = q.scale AND r.mark {comparison} q.x
            GROUP BY q.id, q.scale
        )
        SELECT q.id, b.mark, r.id, r.value
        FROM inputs AS q
        LEFT JOIN best AS b ON b.id = q.id AND b.scale = q.scale
        LEFT JOIN rules AS r
          ON r.version = :version AND r.scale = b.scale AND r.mark = b.mark
        ORDER BY q.id, r.id
    """
    return connection.execute(sql, {"version": version}).fetchall()


class Batch(unittest.TestCase):
    def test_boundaries(self):
        # Совпадения по отметке в разных шкалах и версиях, повтор входа, пустая шкала.
        inputs = [(1, "A", 0), (2, "A", 13), (3, "A", 14), (4, "A", 59),
                  (5, "A", 59), (6, "A", 60), (7, "A", 70), (8, "B", 1),
                  (9, "B", 14), (10, "C", 14)]
        rules = [(1, 1, "A", 0, 100), (2, 1, "A", 14, 120), (3, 1, "A", 60, 90),
                 (4, 1, "B", 14, 0), (5, 2, "A", 14, 0), (6, 2, "A", 14, 120)]
        with closing(sqlite3.connect(":memory:")) as db:
            db.execute("CREATE TABLE inputs(id INTEGER PRIMARY KEY, scale TEXT, x INTEGER)")
            db.execute("CREATE TABLE rules(id INTEGER PRIMARY KEY, version INTEGER, "
                       "scale TEXT, mark INTEGER, value INTEGER)")
            db.executemany("INSERT INTO inputs VALUES(?,?,?)", inputs)
            db.executemany("INSERT INTO rules VALUES(?,?,?,?,?)", rules)
            for version, mode in product((1, 2), ("floor", "ceiling")):
                expected = []
                for qid, scale, x in inputs:
                    # Прямой перебор с направленным расстоянием, независимо от SQL.
                    candidates = []
                    for rid, v, s, b, value in rules:
                        distance = x - b if mode == "floor" else b - x
                        if (v, s) == (version, scale) and distance >= 0:
                            candidates.append((distance, b, rid, value))
                    if not candidates:
                        expected.append((qid, None, None, None))
                        continue
                    nearest = min(d for d, *_ in candidates)
                    expected.extend((qid, b, rid, value) for d, b, rid, value in candidates
                                    if d == nearest)
                self.assertEqual(batch(db, version, mode), expected)


if __name__ == "__main__":
    unittest.main()
