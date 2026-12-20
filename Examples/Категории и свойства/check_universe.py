"""Заметка 11. Проверяем значения, их основания, границы и отбор по универсуму."""

import itertools
import sqlite3
import unittest

from universe import Universe, ANY, EMPTY, NORM, LOT, COPIES

JUNE = "2026-06-30"
JULY = "2026-07-01"
LATER = "2026-07-02"


class UniverseTests(unittest.TestCase):
    def setUp(self):
        self.m = Universe()
        self.addCleanup(self.m.close)
        self.db = self.m.db

    def test_dates_and_origins(self):
        for day, expected in (
                (JUNE, [(10, "Р1"), (10, "Р5"), (50, "Р2"), (0, "Р3")]),
                (JULY, [(12, "Р4"), (10, "Р5"), (50, "Р2"), (0, "Р3")]),
                ("2026-07-14", [(12, "Р4"), (10, "Р5"), (50, "Р2"), (0, "Р3")]),
                ("2026-07-15", [(12, "Р4"), (10, "Р5"), (12, "Р4"), (0, "Р3")])):
            rows = {r.warehouse: (r.value, r.sources) for r in self.m.report(day, "Т1", NORM)}
            self.assertEqual([rows[k] for k in ("Новый", "Южный", "Северный", "Выставочный")],
                             expected)
        self.assertEqual(self.m.one(JULY, "Т1", NORM, "Северный").matches, (2, 4))

    def test_new_store_and_explicit_copy(self):
        before = self.db.execute("SELECT COUNT(*) FROM Правила").fetchone()[0]
        self.m.open_store("Речной", JUNE)
        self.assertEqual(self.m.one(JUNE, "Т1", NORM, "Речной").value, 10)
        self.assertEqual(self.m.one(JULY, "Т1", NORM, "Речной").value, 12)
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM Правила").fetchone()[0], before)
        self.m.set_rule(JUNE, "Т1", NORM, "Речной", None, 10)
        self.assertEqual(self.m.one(JULY, "Т1", NORM, "Речной").value, 10)
        self.assertEqual(self.m.report("2026-06-29", "Т1", NORM, warehouse="Речной"), [])
        with self.assertRaises(ValueError):
            self.m.one("2026-06-29", "Т1", NORM, "Речной")

    def test_blank_rule_zero_no_rule_and_stop(self):
        self.m.set_rule(JULY, "Т1", NORM, "Южный", None, None)
        blank = self.m.one(JULY, "Т1", NORM, "Южный")
        zero = self.m.one(JULY, "Т1", NORM, "Выставочный")
        missing = self.m.one(JULY, "Т2", NORM, "Южный")
        self.assertEqual((blank.status, blank.value, len(blank.winners)), ("Пусто", None, 1))
        self.assertEqual((zero.status, zero.value), ("Задано", 0))
        self.assertEqual((missing.status, missing.winners), ("Нет правила", ()))
        self.m.set_rule(LATER, "Т1", NORM, "Южный", None, None, stop=True)
        self.assertEqual(self.m.one(LATER, "Т1", NORM, "Южный").sources, "Р4")
        self.assertEqual(self.m.one(JULY, "Т1", NORM, "Южный"), blank)

    def test_ownerless_is_distinct_from_all_owners(self):
        self.assertEqual(self.m.one(JULY, None, COPIES).value, 2)
        self.assertEqual({r.prop for r in self.m.report(JULY)}, {COPIES})
        self.assertEqual({r.owner for r in self.m.report(JULY, ANY)}, {"Т1", "Т2"})
        self.assertEqual(self.m.report(JULY, ANY, COPIES), [])
        self.assertEqual(self.m.report(JULY, None, NORM), [])
        self.assertEqual(self.m.one(JULY, "Т2", NORM, "Новый").status, "Нет правила")
        with self.assertRaises(ValueError):
            self.m.set_rule(JULY, ANY, NORM, ANY, None, 9)

    def test_report_and_empty_selector(self):
        rows = self.m.report(JULY, "Т1")
        self.assertEqual(len(rows), 12)
        self.assertEqual(len(self.m.report(JULY, "Т1", LOT, warehouse="Северный")), 2)
        self.assertEqual(self.m.report(JULY, "Т1", NORM, warehouse=EMPTY), [])
        self.assertEqual(self.m.report(JULY, "Т1", EMPTY), [])
        for row in rows:
            self.assertEqual(row, self.m.one(JULY, row.owner, row.prop, row.warehouse, row.method))

    def test_partial_inputs_are_not_exact_queries(self):
        for args in (("Т1", NORM), ("Т1", NORM, ANY), ("Т1", LOT, "Новый"),
                     ("Т1", NORM, "Новый", "Самовывоз"), ("Т1", COPIES),
                     (None, COPIES, "Новый"), (None, LOT), (ANY, LOT), ("Т3", NORM, "Новый")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.m.one(JULY, *args)

    def test_invalid_assignments(self):
        for args in (("Т1", NORM, "Несуществующий", None, 1),
                     ("Т1", NORM, "Новый", ANY, 1), ("Т1", LOT, None, ANY, 1),
                     ("Т1", LOT, "Новый", "Почта", 1), ("Т2", NORM, EMPTY, None, 1),
                     ("Т1", NORM, ANY, None, -1), ("Т1", NORM, ANY, None, False),
                     ("Т1", NORM, ANY, None, 1_000_000)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.m.set_rule(JULY, *args)
        with self.assertRaises(ValueError):
            self.m.set_rule("2026-02-29", "Т1", NORM, ANY, None, 1)
        with self.assertRaises(ValueError):
            self.m.open_store(ANY, JULY)
        for args in [("Т1", NORM, "Южный", ""), ("Т2", NORM, "Новый", "*"),
                     ("Т1", LOT, "*", "Почта"), ("", NORM, "*", ""), ("*", NORM, "*", "")]:
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute("INSERT INTO Правила VALUES (NULL,?,?,?,?, '2026-06-10',1,5)", args)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_collision_and_joint_exception(self):
        key = ("Т1", LOT, "Северный", "Самовывоз")
        first = self.m.one(JULY, *key)
        self.assertEqual(first.matches, (7, 8, 9))
        self.assertEqual(first.status, "Коллизия")
        self.assertEqual(first.winners, ((8, 50), (9, 10)))
        self.assertIsNone(first.value)
        self.m.set_rule(JULY, *key, 20)
        self.assertEqual(self.m.one(JULY, *key).value, 20)
        self.assertEqual(self.m.one(JULY, "Т1", LOT, "Новый", "Доставка").value, 30)
        self.assertEqual(self.m.one(JULY, "Т1", LOT, "Новый", "Самовывоз").value, 10)
        self.assertEqual(self.m.one(JULY, "Т1", LOT, "Северный", "Доставка").value, 50)
        self.m.set_rule(LATER, *key, None, stop=True)
        self.assertEqual(self.m.one(LATER, *key), first)

    def test_equal_answers_do_not_hide_two_sources(self):
        self.m.set_rule(JULY, "Т1", LOT, ANY, "Самовывоз", 50)
        ans = self.m.one(JULY, "Т1", LOT, "Северный", "Самовывоз")
        self.assertEqual((ans.status, ans.value, len(ans.winners)), ("Задано", 50, 2))
        self.m.set_rule(JULY, "Т1", LOT, ANY, "Самовывоз", None)
        self.assertEqual(self.m.one(JULY, "Т1", LOT, "Северный", "Самовывоз").status, "Коллизия")

    def test_scheduled_end_is_preserved(self):
        self.m.set_rule(JULY, "Т1", NORM, "Северный", None, 45)
        self.m.set_rule(JULY, "Т1", NORM, "Северный", None, 40)
        self.m.set_rule(LATER, "Т1", NORM, ANY, None, 13)
        self.assertEqual(self.m.one(JUNE, "Т1", NORM, "Северный").value, 50)
        self.assertEqual(self.m.one("2026-07-14", "Т1", NORM, "Северный").value, 40)
        self.assertEqual(self.m.one("2026-07-15", "Т1", NORM, "Северный").value, 13)

    def test_domains_by_enumeration(self):
        # Для Т2 перебираем четыре условия и четыре состояния каждого.
        # Непосредственно сравниваем множества входов, без функции narrower.
        stores, methods = self.m.stores(JULY), self.m.methods()
        domain = set(itertools.product(stores, methods))
        areas = {}
        for store, method in itertools.product((ANY, "Северный"), (ANY, "Самовывоз")):
            areas[store, method] = {(s, m) for s, m in domain
                                    if store in (s, ANY) and method in (m, ANY)}
        for states in itertools.product(("снято", None, 0, 10), repeat=4):
            for (s, m), v in zip(areas, states):
                stop = v == "снято"
                self.m.set_rule(JULY, "Т2", LOT, s, m, None if stop else v, stop=stop)
            active = self.m.active(JULY, "Т2", LOT)
            self.assertEqual(len(active), 4 - states.count("снято"))
            rules = {r["Код"]: (areas[r["Склад"], r["Способ"]], r["Значение"]) for r in active}
            rows = self.m.report(JULY, "Т2", LOT)
            self.assertEqual({(r.warehouse, r.method) for r in rows}, domain)
            for row in rows:
                point = row.warehouse, row.method
                hits = {k: a for k, (a, v) in rules.items() if point in a}
                self.assertEqual(set(row.matches), set(hits))
                expected = {(k, rules[k][1]) for k, a in hits.items()
                            if not any(other < a for other in hits.values())}
                self.assertEqual(set(row.winners), expected, (states, point))
                values = {v for _, v in expected}
                status = ("Нет правила" if not values else "Коллизия" if len(values) > 1
                          else "Пусто" if None in values else "Задано")
                self.assertEqual(row.status, status)


if __name__ == "__main__":
    unittest.main()
