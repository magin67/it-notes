"""Проверки к заметке 13. Даты расчёта, действия и регистрации независимы."""

from datetime import date, timedelta
from itertools import product
import sqlite3
import unittest

from temporal import AS_OF, STOCK_DAYS, Temporal
from universe import ANY, NORM

JUNE, JULY = STOCK_DAYS[:2]
BEFORE, AFTER = AS_OF[-2:]


class TimeTests(unittest.TestCase):
    def setUp(self):
        self.model = Temporal()
        self.addCleanup(self.model.close)
        self.db = self.model.db

    def test_correction_includes_its_own_minute(self):
        first = self.model.guest("Ф1", JULY, JULY, BEFORE)
        second = self.model.guest("Ф1", JULY, JULY, AFTER)
        self.assertEqual((first.years, first.edition, first.full.floor, first.full.band,
                          first.full.pct, first.full.rule), (14, "Б1", 14, "senior", 0, "Р1"))
        self.assertEqual((second.years, second.edition, second.full.floor, second.full.band,
                          second.full.pct, second.full.rule), (14, "Б2", 0, "junior", 20, "Р2"))
        self.assertEqual(first.full, first.changes)
        self.assertEqual(second.full, second.changes)
        self.assertEqual(second.mistake.bounds, (0, 14, 15))
        self.assertEqual(second.mistake.pct, 0)
        self.assertEqual(first, self.model.guest("Ф1", JULY, JULY, BEFORE))

    def test_age_day_and_rule_day_are_independent(self):
        for age_day, rule_day, years, edition, pct in (
                (JUNE, JUNE, 13, "А", 20), (JUNE, JULY, 13, "Б2", 20),
                (JULY, JUNE, 14, "А", 0), (JULY, JULY, 14, "Б2", 20)):
            g = self.model.guest("Ф1", age_day, rule_day, AFTER)
            self.assertEqual((g.years, g.edition, g.full.pct), (years, edition, pct))
            self.assertEqual(g.full, g.changes)
        self.assertEqual(self.model.guest("Ф4", JULY, JUNE, AFTER).years, 13)
        self.assertEqual(self.model.guest("Ф4", "2026-07-02", JUNE, AFTER).years, 14)

    def test_future_and_unavailable_editions(self):
        self.assertEqual(self.model.guest("Ф1", JULY, JULY, AS_OF[0]).edition, "А")
        self.assertEqual(self.model.guest("Ф1", JULY, JUNE, BEFORE).edition, "А")
        self.assertEqual(self.model.guest("Ф1", JULY, JULY, "2026-06-28 09:00").edition, "Б1")
        for day, known in (("2026-05-31", AFTER), (JULY, "2026-06-01 08:59")):
            g = self.model.guest("Ф1", JULY, day, known)
            self.assertEqual((g.edition, g.problem), (None, "Нет редакции"))
            self.assertIsNone(g.full.pct)
            self.assertEqual(g.full, g.changes)
        # Поздно зарегистрированная июньская редакция не вытесняет июльскую.
        self.db.execute("INSERT INTO edition VALUES ('А2','2026-06-01','2026-07-04 10:00')")
        self.db.execute("INSERT INTO edition_bound VALUES ('А2',0,'junior')")
        later = "2026-07-04 10:01"
        self.assertEqual(self.model.thresholds(JUNE, later)[0], "А2")
        self.assertEqual(self.model.thresholds(JULY, later)[0], "Б2")

    def test_missing_data_does_not_inherit_general_rate(self):
        for person, day, problem in (("Ф3", JULY, "Нет даты рождения"),
                                    ("Ф1", "2012-06-30", "До рождения")):
            guest = self.model.guest(person, day, JULY, AFTER)
            self.assertEqual(guest.problem, problem)
            for _, row in guest.variants():
                self.assertEqual((row.floor, row.band, row.rule, row.pct), (None, None, None, None))
        self.db.execute("DELETE FROM edition_bound WHERE edition='Б2' AND years=0")
        self.assertEqual(self.model.guest("Ф1", JULY, JULY, AFTER).problem, "Нет границы")

    def test_thresholds_all_ages(self):
        # Независимая проверка по условию «достиг возраста», без поиска границы.
        for years in range(101):
            self.db.execute("UPDATE person SET birth=? WHERE id='Ф1'", (f"{2026-years}-07-01",))
            for rule_day, known in product((JUNE, JULY), AS_OF):
                g = self.model.guest("Ф1", JULY, rule_day, known)
                moved = rule_day == JULY and known >= AFTER
                senior = years >= (15 if moved else 14)
                self.assertEqual(g.years, years)
                self.assertEqual(g.full, g.changes)
                self.assertEqual(g.full.band, "senior" if senior else "junior")
                self.assertEqual(g.full.pct, 0 if senior else 20)
                self.assertEqual(g.mistake.band != g.full.band, moved and years == 14)

    def test_inputs_and_keys(self):
        for args in (("Ф1", JULY, JULY, "2026-07-03"), ("Ф1", JULY, JULY, AFTER + ":00"),
                     ("Ф1", JULY, JULY, "2026-07-03 25:05"), ("Ф1", JULY, "2026-06-31", AFTER),
                     (None, JULY, JULY, AFTER), ("Ф5", JULY, JULY, AFTER),
                     ("Ф1", "2026-02-29", JULY, AFTER)):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.model.guest(*args)
        for sql in ("INSERT INTO edition VALUES ('В','2026-07-01','2026-07-03 10:00')",
                    "INSERT INTO edition_bound VALUES ('Б2',15,'junior')",
                    "INSERT INTO edition_bound VALUES ('Б2',16,'unknown')",
                    "INSERT INTO bound_change VALUES (14,'2026-07-01','2026-07-03 10:00','senior')"):
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(sql)

    def test_active_rules_and_released_background(self):
        expected = [((1, 2), 10, 50, 2), ((2, 4), 12, 50, 2),
                    ((2, 4), 12, 50, 2), ((4,), 12, None, 4)]
        for day, item in zip(STOCK_DAYS, expected):
            r = self.model.warehouse(day)
            self.assertEqual((r.active, r.common, r.private, r.chosen), item)
            self.assertEqual(r.by_activity, r.by_assignment)
            self.assertEqual(r.by_activity, 50 if r.chosen == 2 else 12)

    def test_warehouse_calendar(self):
        for qty in (0, 10, 12, 37, 50):
            self.model.set_common(qty)
            for offset in range(61):
                day = (date(2026, 6, 1) + timedelta(days=offset)).isoformat()
                r = self.model.warehouse(day)
                general = 10 if day < JULY else qty
                expected = 50 if day < "2026-07-15" else qty
                self.assertEqual(r.common, general)
                self.assertEqual((r.by_assignment, r.by_activity), (expected, expected))
                answer = self.model.stock.one(day, "Т1", NORM, "Северный")
                self.assertEqual(answer.matches, r.active)
                self.assertEqual(answer.winners, ((r.chosen, expected),))
        for value in (None, True, 2.5, -1, 1_000_000):
            with self.assertRaises(ValueError):
                self.model.set_common(value)

    def test_simultaneous_end_and_change(self):
        self.model.stock.set_rule("2026-07-15", "Т1", NORM, ANY, None, 19)
        r = self.model.warehouse("2026-07-15")
        self.assertEqual((r.active, r.by_activity, r.by_assignment), ((11,), 19, 19))
        self.assertEqual(self.model.warehouse("2026-07-14").by_activity, 50)


if __name__ == "__main__":
    unittest.main()
