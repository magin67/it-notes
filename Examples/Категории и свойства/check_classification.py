"""Проверки к заметке 12. Сначала устанавливаем группу, затем применяем скидку."""

from itertools import product
import sqlite3
import unittest

from classification import AGE, DAYS, LIST, Classification

JUNE, JULY, NEXT = DAYS
YOUNG, OLD = "junior", "senior"


class ClassifierTests(unittest.TestCase):
    def setUp(self):
        self.model = Classification()
        self.addCleanup(self.model.close)
        self.db = self.model.db

    def test_birthday_and_rule_origin(self):
        for day, expected in ((JUNE, (20, 20, None, 20)), (JULY, (0, 20, None, 20)),
                              (NEXT, (0, 20, None, 0))):
            rows = self.model.report(day, AGE, "У1")
            self.assertEqual(tuple(r.pct for r in rows), expected)
            self.assertEqual(rows[2].problem, "Нет даты рождения")
            self.assertIsNone(rows[2].rule)
        first = self.model.report(JULY, AGE, "У1")[0]
        self.assertEqual((first.years, first.band, first.rule, first.discount),
                         (14, OLD, "Р1", "0 %"))
        self.model.team.set_limit(15)
        moved = self.model.report(JULY, AGE, "У1")[0]
        self.assertEqual((moved.years, moved.band, moved.rule, moved.pct), (14, YOUNG, "Р2", 20))

    def test_draft_is_independent_of_age(self):
        rows = self.model.report(JULY, LIST, "У2")
        self.assertEqual([(r.person, r.band, r.problem, r.pct) for r in rows], [
            ("Ф1", YOUNG, "", 5), ("Ф2", None, "Две группы", None),
            ("Ф3", OLD, "", 5), ("Ф4", None, "Нет в списке", None)])
        self.assertEqual(rows[0].by_age, OLD)
        self.assertEqual(rows[1].draft, (YOUNG, OLD))
        self.assertIsNone(rows[2].years)
        self.assertEqual(rows[3].by_age, YOUNG)
        self.assertEqual([r.band for r in self.model.report(NEXT, LIST, "У1")],
                         [r.band for r in rows])
        self.model.assign("Ф2", [YOUNG])
        self.model.assign("Ф4", [OLD])
        self.assertEqual([r.pct for r in self.model.report(JULY, LIST, "У1")], [20, 20, 0, 0])
        self.assertEqual([r.pct for r in self.model.report(JULY, AGE, "У1")], [0, 20, None, 20])

    def test_missing_group_rate_and_zero_are_distinct(self):
        first, second, third, _ = self.model.report(JULY, AGE, "У3")
        self.assertEqual((first.band, first.rule, first.pct), (OLD, "Р4", 15))
        self.assertEqual((second.band, second.rule, second.problem), (YOUNG, None, "Нет правила скидки"))
        self.assertEqual((third.band, third.rule, third.problem), (None, None, "Нет даты рождения"))
        self.assertEqual(self.model.report(JULY, AGE, "У1")[0].pct, 0)
        # Явный ноль перекрывает общее значение 5.
        self.db.execute("INSERT INTO discount VALUES ('Р5','У2','junior',0)")
        rows = self.model.report(JULY, AGE, "У2")
        self.assertEqual([(r.rule, r.pct) for r in rows], [("Р3", 5), ("Р5", 0), (None, None), ("Р5", 0)])

    def test_category_reference_not_name(self):
        before = self.model.report(JULY, AGE, "У1")
        self.db.execute("UPDATE age_band SET label='Первая' WHERE id='junior'")
        self.assertEqual(self.model.report(JULY, AGE, "У1"), before)
        self.assertEqual(self.model.rules("У1")[1]["label"], "Первая")

    def test_invalid_assignments_are_atomic(self):
        original = self.model.report(JULY, LIST, "У2")
        for bands in ([YOUNG, "team"], [OLD, OLD], ["*"]):
            with self.assertRaises(sqlite3.IntegrityError):
                self.model.assign("Ф2", bands)
            self.assertEqual(self.model.report(JULY, LIST, "У2"), original)
        with self.assertRaises(ValueError):
            self.model.assign("Ф9", [])
        for args in (("У4", YOUNG, 15), ("У1", "team", 20), ("У1", "*", 50),
                     ("У3", YOUNG, -1), ("У3", YOUNG, 101)):
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute("INSERT INTO discount VALUES ('Р5',?,?,?)", args)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_invalid_query_and_undefined_age(self):
        for args in ((JULY, LIST, "У4"), (JULY, "Случайно", "У2"), ("2026-02-29", AGE, "У1")):
            with self.assertRaises(ValueError):
                self.model.report(*args)
        for source in (AGE, LIST):
            self.assertEqual(self.model.report("2012-06-30", source, "У2")[0].problem, "До рождения")
        self.db.execute("UPDATE age_band SET lower_bound=1 WHERE id='junior'")
        self.assertEqual(self.model.report("2012-07-01", AGE, "У1")[0].problem, "Нет границы")

    def test_all_drafts(self):
        # У каждой из четырёх анкет два независимых признака включения в список.
        choices = [(), (YOUNG,), (OLD,), (YOUNG, OLD)]
        rates = {"У1": {YOUNG: 20, OLD: 0}, "У2": {YOUNG: 5, OLD: 5}, "У3": {OLD: 15}}
        for draft in product(choices, repeat=4):
            for i, bands in enumerate(draft, 1):
                self.model.assign(f"Ф{i}", bands)
            for service, amounts in rates.items():
                rows = self.model.report(JULY, LIST, service)
                self.assertEqual([r.person for r in rows], ["Ф1", "Ф2", "Ф3", "Ф4"])
                for r, bands in zip(rows, draft):
                    band = bands[0] if len(bands) == 1 else None
                    self.assertEqual(r.draft, bands)
                    self.assertEqual((r.band, r.pct), (band, amounts.get(band)))
                    self.assertEqual(r.rule is None, r.pct is None)
                    self.assertEqual(bool(r.problem), r.pct is None)

    def test_bank_card_and_code(self):
        def read():
            return [(r["id"], r["listed"], r["by_code"], r["missing"]) for r in self.model.banks()]
        original = read()
        self.assertEqual(original, [("О1", 1, 1, 0), ("О2", 1, 0, 1), ("О3", 0, 0, 0)])
        self.model.set_bank("О2", " Б2 ")
        self.assertEqual(read()[1], ("О2", 1, 1, 0))
        self.assertEqual(self.model.banks()[1]["code"], "Б2")
        self.model.set_bank("О2", " ")
        self.assertEqual(read(), original)
        self.model.remove_bank("О2")
        self.assertEqual(read()[1], ("О2", 0, 0, 0))
        self.model.set_bank("О2", None)
        self.assertEqual(read(), original)
        with self.assertRaises(sqlite3.IntegrityError):
            self.model.set_bank("О9", "Б9")


if __name__ == "__main__":
    unittest.main()
