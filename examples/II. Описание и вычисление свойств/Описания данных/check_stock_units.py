"""Проверки опыта 22. Один счёт, четыре состава и разные способы выдать 5 м."""

import sqlite3
import unittest

import _description_paths
from stock_units import (ACCOUNT, BALANCE, BY_PRODUCT, CABLE, CUT, EMPTY, EXACT, LAYOUT,
                         PACKED, SAMPLES, example, extension, issue, layouts, pieces,
                         position, prepare, settings, totals)


class Config(unittest.TestCase):
    def test_conflict_and_intersection(self):
        m = settings(intersection=False)
        self.addCleanup(m.db.close)
        with self.assertRaisesRegex(ValueError, "Коллизия.*Р1, Р2"):
            prepare(m)
        with m.change():
            m.put("СА.Товар", LAYOUT, "По длине", CABLE)
        self.assertEqual(extension(m, "СА.Товар", CABLE), "По длине")
        m = settings()
        self.addCleanup(m.db.close)
        self.assertEqual(extension(m, "СА.Товар", CABLE), "По виду запаса")
        self.assertEqual(extension(m, "СА.Товар", "Мука"), "По фасовке")
        self.assertEqual(extension(m, "СА.Товар", "Чайник"), EMPTY)

    def test_no_setting_is_not_an_empty_context(self):
        m = settings()
        self.addCleanup(m.db.close)
        with m.change():
            m.register("Новый товар", "Номенклатура")
        with self.assertRaisesRegex(ValueError, "Не задан состав"):
            prepare(m)

    def test_two_rules_with_same_answer(self):
        m = settings(intersection=False)
        self.addCleanup(m.db.close)
        with m.change():
            m.db.execute("UPDATE field SET v='По длине' WHERE x='Р2' AND a='Р.Состав'")
        self.assertEqual(extension(m, "СА.Товар", CABLE), "По длине")

    def test_cycle(self):
        m = settings()
        self.addCleanup(m.db.close)
        with m.change():
            m.db.execute("UPDATE fact SET v=? WHERE x=? AND p=? AND ctx=?",
                         ("Складская аналитика", "В.Вид", LAYOUT, CUT))
        with self.assertRaisesRegex(ValueError, "Цикл"):
            list(layouts(m, m.read(ACCOUNT, LAYOUT)))


class Stock(unittest.TestCase):
    def setUp(self):
        self.m = example()
        self.addCleanup(self.m.db.close)

    def test_units_and_layouts(self):
        m = self.m
        self.assertEqual([m.read(x, "Единица") for x in
                          ("Д.Длина", "Число отрезков", "Общая длина")], ["м", "шт.", "м"])
        self.assertCountEqual(m.rows("SELECT Товар, Вид, ПоФасовке, ПоДлине FROM Составы"), [
            ("Чайник", "", 0, 0), ("Мука", "", 1, 0), (CABLE, PACKED, 1, 0), (CABLE, CUT, 0, 1)])

    def test_unique_keys_including_inapplicable_fields(self):
        # Для сравнения проверяем обычный ключ на двух одинаковых строках с NULL.
        self.m.db.execute("CREATE TABLE Проба (Товар, Длина, UNIQUE (Товар, Длина))")
        self.m.db.execute("INSERT INTO Проба VALUES ('Чайник', NULL), ('Чайник', NULL)")
        self.assertEqual(self.m.rows("SELECT count(*) FROM Проба"), [(2,)])
        for args in SAMPLES:
            p = position(self.m, *args)
            self.assertEqual(position(self.m, *args), p)
            with self.subTest(args=args), self.assertRaisesRegex(sqlite3.IntegrityError, "UNIQUE"):
                self.m.db.execute("INSERT INTO Позиции VALUES (NULL,?,?,?,?,?,?)",
                                  (ACCOUNT, "Основной", *args))
        self.assertNotEqual(position(self.m, *SAMPLES[0]),
                            position(self.m, *SAMPLES[0], warehouse="Северный"))

    def test_wrong_fields_and_packaging(self):
        for args in [("Чайник", CUT, None, 25), ("Мука",), ("Мука", None, "Бухта 100 м"),
                     (CABLE, CUT), (CABLE, PACKED, None, 25), (CABLE, CUT, "Бухта 100 м", 25)]:
            with self.subTest(args=args), self.assertRaises(sqlite3.IntegrityError):
                position(self.m, *args)
        for bad in (0, -1, 2.5, "25"):
            with self.subTest(length=bad), self.assertRaises(ValueError):
                position(self.m, CABLE, CUT, length=bad)

    def test_cut_ten_in_half(self):
        issue(self.m, 10)
        self.assertEqual(pieces(self.m, 0), {10: 3, 20: 1, 25: 2})
        self.assertEqual(pieces(self.m, 1), {5: 2, 10: 2, 20: 1, 25: 2})
        self.assertEqual(pieces(self.m, 2), {5: 1, 10: 2, 20: 1, 25: 2})
        self.assertEqual(totals(pieces(self.m, 2)), (6, 95, 2))

    def test_cut_twenty_five_reuses_twenty(self):
        p = position(self.m, CABLE, CUT, length=20)
        issue(self.m, 25)
        self.assertEqual(self.m.rows(BALANCE, p, 2), [(2,)])
        self.assertEqual(totals(pieces(self.m, 1)), (7, 100, 1))
        self.assertEqual(pieces(self.m, 2), {10: 3, 20: 2, 25: 1})
        self.assertEqual(totals(pieces(self.m, 2)), (6, 95, 1))

    def test_one_long_piece_can_supply_several_short_ones(self):
        self.assertEqual(totals({50: 1}, 25), (1, 50, 2))
        self.assertEqual(totals({10: 5}, 25), (5, 50, 0))

    def test_whole_piece_and_failed_issue(self):
        for length in (0, 4, 30):
            with self.assertRaises(ValueError):
                issue(self.m, length)
        self.assertEqual(self.m.rows("SELECT Номер FROM Позиции WHERE Длина=30"), [])
        issue(self.m, 10, 10)
        self.assertEqual(pieces(self.m, 2), {10: 2, 20: 1, 25: 2})
        self.assertFalse(self.m.rows("SELECT 1 FROM Движения WHERE Шаг=1"))

    def test_reads_without_metadata(self):
        m = self.m
        issue(m, 25)

        def authorize(action, table, column, db, source):
            if action == sqlite3.SQLITE_READ and table not in ("Позиции", "Движения"):
                return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        m.db.set_authorizer(authorize)
        prefix = (ACCOUNT, "Основной", CABLE)
        p, = m.rows(EXACT, *prefix, CUT, None, 25)[0]
        self.assertIn((p,), m.rows(BY_PRODUCT, *prefix))
        self.assertEqual(m.rows(BALANCE, p, 2), [(1,)])
        self.assertEqual(totals(pieces(m, 2)), (6, 95, 1))


if __name__ == "__main__":
    unittest.main()
