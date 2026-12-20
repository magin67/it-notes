"""Проверки общего запроса, включая чтение при незавершённом пересчёте."""

from contextlib import closing
from dataclasses import replace
from datetime import date, timedelta
import random
import unittest

from positions import Ledger
from property_queries import (
    ACTIVE, ADDRESS, AGE, ANY, BRANCH, CHANGE, CITY, COPIES, Column, DEBT,
    EMPTY, FILLED, FIRST, HOME, LAST, LOG, LOT, METHOD, NORM, ORGS, OWNER,
    PARTNERS, PEOPLE, PRODUCTS, Query, QueryBook, RULES, SETTINGS, STATUS,
    STOCK, STORE, render, state,
)
from totals import debt
from universe import ORDER, Policy

JUNE, JULY = "2026-06-10", "2026-07-01"
DAYS = [(date.fromisoformat(FIRST) + timedelta(days=d)).isoformat() for d in range(61)]


def values(report):
    return [tuple(row[c] for c in report.columns) for row in report.rows]


class QueryTests(unittest.TestCase):
    def setUp(self):
        self.book = QueryBook()
        self.addCleanup(self.book.close)
        self.ask = self.book.query

    def pay(self):
        self.book.register.post(DEBT, "РиК", "2026-06-07", -30)

    def test_filter_before_and_after_settlement(self):
        q = Query(PARTNERS, ANY, JUNE, (CITY,), where=((DEBT, ">", 50),))
        self.assertEqual(values(self.ask(q)), [("Маяк", "Ижевск"), ("РиК", "Ижевск")])
        self.pay()
        service = self.book.db.execute("""
            SELECT amount FROM summary JOIN series ON series.id=summary.series
            WHERE owner='РиК' AND day=?
        """, (JUNE,)).fetchone()
        self.assertEqual(service[0], 70)
        for day in (None, JUNE, "2026-06-20"):
            if day:
                self.book.register.settle(day)
            self.assertEqual(values(self.ask(q)), [("Маяк", "Ижевск")])
            self.assertEqual(self.ask(Query(PARTNERS, "РиК", JUNE, (DEBT,))).one()[DEBT], 40)
        # Общая история идёт до 31 июля. Следующая ещё не исправленная граница — 25 июня.
        self.assertEqual(list(map(tuple, self.book.db.execute(
            "SELECT day, amount FROM amplitude ORDER BY day"))), [("2026-06-25", -30), (LAST, 30)])
        for d in ("2026-06-25", "2026-06-30", "2026-07-10", "2026-07-20"):
            self.book.register.settle(d)
            self.assertEqual(self.ask(Query(PARTNERS, "РиК", d, (DEBT,))).one()[DEBT], 70)
        self.assertFalse(self.book.db.execute("SELECT 1 FROM amplitude").fetchone())

    def test_group_after_filter(self):
        q = Query(PARTNERS, ANY, JUNE, (DEBT,), group_by=(CITY,))
        self.assertEqual(values(self.ask(q)), [("Ижевск", 130, 2), ("Сарапул", 50, 2)])
        self.pay()
        self.assertEqual(values(self.ask(q)), [("Ижевск", 100, 2), ("Сарапул", 50, 2)])
        only = replace(q, where=((DEBT, ">", 50),))
        self.assertEqual(values(self.ask(only)), [("Ижевск", 60, 1)])
        self.assertEqual(values(self.ask(replace(q, group_by=()))), [(150, 4)])
        self.assertEqual(values(self.ask(replace(q, group_by=(), where=((DEBT, ">", 100),)))),
                         [(None, 0)])

    def test_period_includes_both_days(self):
        self.pay()
        with closing(debt()) as reference:
            reference.post([(7, -30)])
            for j in range(25):
                for i in range(j + 1):
                    q = Query(PARTNERS, "РиК", DAYS[j], (DEBT, CHANGE), start=DAYS[i])
                    row = self.ask(q).one()
                    self.assertEqual((row[DEBT], row[CHANGE]),
                                     (reference.balance(j + 1), reference.turnover(i, j + 1)))

    def test_all_resources_match_journal(self):
        rng = random.Random(16)
        with closing(QueryBook(LOG)) as journal:
            for book in (self.book, journal):
                for args in [(DEBT, "РиК", "2026-06-07", -30),
                             (DEBT, "Маяк", "2026-06-07", 12),
                             (STOCK, "Т1", "2026-06-21", -4, "Новый"),
                             (ACTIVE, "Р1", "2026-06-29", -1),
                             (ACTIVE, "Р1", "2026-06-30", 1),
                             (DEBT, "Луч", LAST, 5)]:
                    book.register.post(*args)
            for edge in (None, "2026-06-25", JUNE, "2026-07-10", JUNE):
                if edge:
                    self.book.register.settle(edge)
                for category, field, lo in ((PARTNERS, DEBT, 0), (PRODUCTS, STOCK, 19),
                                            (RULES, ACTIVE, 0)):
                    for j in range(lo, len(DAYS)):
                        q = Query(category, ANY, DAYS[j], (field, CHANGE),
                                  start=DAYS[rng.randint(lo, j)])
                        checked, direct = self.ask(q), journal.query(q)
                        self.assertEqual(values(checked), values(direct))
                        self.assertEqual(checked.sql, direct.sql)

    def test_group_with_other_property_in_condition(self):
        cond = ((STOCK, "<", Column(NORM)),)
        q = Query(PRODUCTS, ANY, JULY, (STOCK, NORM), cond)
        self.assertEqual(values(self.ask(q)), [("Т1", "Новый", 6, 12), ("Т1", "Северный", 44, 50)])
        self.assertEqual(values(self.ask(replace(q, fields=(STOCK,), group_by=(OWNER,)))),
                         [("Т1", 50, 2)])
        self.assertEqual(values(self.ask(replace(q, day="2026-07-15"))), [("Т1", "Новый", 6, 12)])
        self.assertEqual(values(self.ask(replace(q, where=(), context=((STORE, "Выставочный"),)))),
                         [("Т1", "Выставочный", 0, 0)])
        self.assertEqual(self.ask(replace(q, where=(), owner="Т2")).rows, ())

    def test_stock_matches_positions(self):
        with closing(Ledger()) as ledger:
            for day in ("2026-06-20", "2026-06-21", LAST):
                q = Query(PRODUCTS, ANY, day, (STOCK,))
                by_key = {(r[OWNER], r[STORE]): r[STOCK] for r in self.ask(q).rows}
                self.assertEqual(by_key, {(r["Товар"], r["Склад"]): r[STOCK]
                                          for r in ledger.report(day) if r["Счёт"] == "Запасы"})

    def test_activity_is_not_priority(self):
        q = Query(RULES, ANY, JULY, (ACTIVE,), ((ACTIVE, "=", 1),))
        self.assertEqual(values(self.ask(q)), [("Р2", 1), ("Р3", 1), ("Р4", 1), ("Р5", 1)])
        self.assertEqual(values(self.ask(replace(q, day="2026-07-15"))),
                         [("Р3", 1), ("Р4", 1), ("Р5", 1)])
        self.assertEqual(self.ask(Query(PRODUCTS, "Т1", JULY, (NORM,),
                                        context=((STORE, "Северный"),))).one()[NORM], 50)

    def test_same_day_different_operations(self):
        q = Query(PEOPLE, ANY, JULY, (AGE, HOME, ADDRESS))
        yesterday = values(self.ask(replace(q, day="2026-06-30")))
        self.assertEqual(yesterday[:2], [("Ф1", 13, "Ижевск", "А4"), ("Ф2", 13, "Ижевск", None)])
        self.assertEqual(values(self.ask(q))[:2], [("Ф1", 14, "Ижевск", "А4"),
                                                    ("Ф2", 13, "Сарапул", None)])
        r = self.ask(replace(q, where=((AGE, EMPTY, None),))).one()
        self.assertEqual((r[OWNER], render(r, AGE)), ("Ф3", "Нет данных"))
        self.assertEqual(len(self.ask(replace(q, where=((AGE, FILLED, None),))).rows), 3)
        self.book.team.move("Ф3", JULY, "Казань")
        self.assertEqual(self.ask(replace(q, owner="Ф3")).one()[HOME], "Казань")

    def test_address_context_depends_on_owner_and_date(self):
        q = Query(ORGS, "О1", JULY, (ADDRESS,))
        self.assertEqual(values(self.ask(replace(q, day="2026-06-30"))), [("О1", "А3")])
        self.assertEqual(values(self.ask(q)), [("О1", "Север", "А2"), ("О1", "Центр", "А3")])
        with self.assertRaises(ValueError):
            self.ask(q).one()
        north = replace(q, context=((BRANCH, "Север"),))
        self.assertEqual(self.ask(north).one()[ADDRESS], "А2")
        self.book.delivery.assign("О1", JULY, "Север", None)
        self.assertEqual(self.ask(north).one()[ADDRESS], "А3")
        with self.assertRaises(ValueError):
            self.ask(replace(north, category=PEOPLE, owner="Ф1"))

    def test_no_owner_is_not_all_owners(self):
        q = Query(SETTINGS, None, JULY, (COPIES,))
        self.assertEqual(values(self.ask(q)), [(None, 2)])
        with self.assertRaises(ValueError):
            self.ask(replace(q, owner=ANY))
        with self.assertRaises(ValueError):
            self.ask(Query(PRODUCTS, None, JULY, (NORM,)))

    def test_missing_empty_zero_and_conflict(self):
        q = Query(PRODUCTS, "Т2", JULY, (NORM,), context=((STORE, "Новый"),))
        self.assertEqual(self.ask(q).one()[state(NORM)], "Нет правила")
        self.book.rules.set_rule(JULY, "Т2", NORM, "Новый", None, None)
        self.assertEqual(self.ask(q).one()[state(NORM)], "Пусто")
        self.book.rules.set_rule(JULY, "Т2", NORM, "Новый", None, 0)
        self.assertEqual(self.ask(q).one()[NORM], 0)
        self.assertFalse(self.ask(replace(q, where=((NORM, EMPTY, None),))).rows)
        lot = Query(PRODUCTS, "Т1", JULY, (LOT,), ((LOT, STATUS, "Коллизия"),))
        r = self.ask(lot).one()
        self.assertEqual((r[STORE], r[METHOD]), ("Северный", "Самовывоз"))
        self.assertFalse(self.ask(replace(lot, where=((LOT, EMPTY, None),))).rows)
        self.book.rules.set_policy(JULY, PRODUCTS, LOT, Policy(ORDER))
        self.assertFalse(self.ask(lot).rows)

    def test_no_accidental_duplicate_totals(self):
        q = Query(PRODUCTS, ANY, JULY, (STOCK,), ((LOT, ">", 0),), group_by=())
        with self.assertRaisesRegex(ValueError, "Способ"):
            self.ask(q)
        self.assertEqual(values(self.ask(replace(q, context=((METHOD, "Доставка"),)))), [(50, 3)])
        with self.assertRaisesRegex(ValueError, "Способ"):
            self.ask(replace(q, context=((METHOD, ANY),)))

    def test_validate_bindings_types_and_identifiers(self):
        q = Query(PARTNERS, ANY, JUNE, (DEBT,))
        for invalid in [replace(q, fields=(AGE,)), replace(q, fields=()),
                        replace(q, fields=(DEBT, DEBT)), replace(q, fields=(CHANGE,)),
                        replace(q, fields=(CHANGE,), start=JULY),
                        replace(q, day="2026-06-31"), replace(q, day="2026-08-01"),
                        replace(q, fields=(CITY,), group_by=()),
                        replace(q, where=((DEBT, ">", "50"),)),
                        replace(q, where=((DEBT, ">", Column(CITY)),)),
                        replace(q, context=((STORE, "Новый"),)),
                        replace(q, where=((DEBT, "= 1 OR", 5),)),
                        replace(q, group_by=('x"',)), replace(q, fields=('x"',))]:
            with self.subTest(q=invalid), self.assertRaises(ValueError):
                self.ask(invalid)
        rhs = "Ижевск' или 'Любой"
        answer = self.ask(replace(q, where=((CITY, "=", rhs),)))
        self.assertNotIn(rhs, answer.sql)
        self.assertEqual(answer.params, {"p0": rhs})
        self.assertEqual(answer.rows, ())

    def test_read_only_one_set_query(self):
        self.pay()
        db = self.book.db
        db.execute("PRAGMA query_only=ON")
        sql = []
        db.set_trace_callback(sql.append)
        q = Query(PARTNERS, ANY, JUNE, (DEBT, CITY))
        report = self.ask(q)
        self.assertEqual(len(sql), 1)
        self.assertEqual(len(report.rows), 4)
        for token in ("summary", "movement", "amplitude", "checkpoints"):
            self.assertNotIn(token, report.sql)
        self.assertEqual(db.execute("PRAGMA integrity_check").fetchone()[0], "ok")
        self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])


if __name__ == "__main__":
    unittest.main()
