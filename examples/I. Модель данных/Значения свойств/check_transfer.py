"""Опыт 14. Проверки перехода между двумя составами аналитики счёта 62."""

import sqlite3
import unittest

from transfer import AUGUST, JULY, JUNE, Transfer

A = ("К1", "Д17")
B = ("К1", "Д18")
SPLIT = {A: 70000, B: 40000}


class TransferTests(unittest.TestCase):
    def setUp(self):
        self.m = Transfer()
        self.addCleanup(self.m.close)
        self.db = self.m.db

    def postings(self, day):
        return [(r["Дебет"], r["Кредит"], r["Сумма"]) for r in self.m.journal() if r["День"] == day]

    def test_july_order_and_turnover(self):
        june = {3: 50000, 7: 110000, 4: 0, 5: 0}
        self.assertEqual(self.m.balances(JUNE), june)
        self.assertIsNone(self.m.balances(JULY))
        self.assertIsNone(self.m.turnover(JULY))
        self.m.split(SPLIT, "Сверка")
        self.m.payment(JULY, 70000, "Д17")
        self.assertEqual(self.m.balances(JUNE), june)
        self.assertEqual(self.m.balances(JULY, True), {3: 50000, 7: 0, 4: 70000, 5: 40000})
        self.assertEqual(self.m.balances(JULY), {3: 120000, 7: 0, 4: 0, 5: 40000})
        self.assertEqual(self.m.turnover(JULY), {"Перенос": (110000, 110000), "Оплата": (0, 70000)})
        self.assertEqual(self.postings(JULY), [(4, 7, 70000), (5, 7, 40000), (3, 4, 70000)])
        self.assertEqual([r["Основание"] for r in self.m.journal()], [None, "Сверка", "Сверка", None])

    def test_incomplete_or_excessive_split_is_atomic(self):
        for shares in ({}, {A: 70000}, {A: 70000, B: 39999}, {A: 70000, B: 40001}):
            with self.subTest(shares=shares), self.assertRaisesRegex(ValueError, "П7"):
                self.m.split(shares, "Проверка")
            self.assertEqual(self.postings(JULY), [])
            self.assertIsNone(self.m.setting(JULY)["Основание"])
            self.assertFalse(self.db.in_transaction)
        self.m.split(SPLIT, "Повтор после исправления")
        self.assertEqual(len(self.postings(JULY)), 2)

    def test_invalid_key_type_sign_or_basis(self):
        for shares in ({("К1", "Д19"): 110000}, {("К2", "Д17"): 110000},
                       {A: 110000, B: -1}, {A: 110000.0}, {A: True}, {A: 2**63}, {A: 110001}):
            with self.subTest(shares=shares), self.assertRaises(ValueError):
                self.m.split(shares, "Ручной ввод")
        with self.assertRaises(ValueError):
            self.m.split(SPLIT, "  ")
        self.assertEqual(self.postings(JULY), [])

    def test_cannot_replay_or_skip_a_transition(self):
        with self.assertRaises(ValueError):
            self.m.merge()
        self.m.split(SPLIT, "Сверка")
        with self.assertRaises(ValueError):
            self.m.split(SPLIT, "Дубль")
        self.m.merge()
        with self.assertRaises(ValueError):
            self.m.merge()
        self.assertEqual(len(self.m.journal()), 5)
        self.assertEqual(self.m.setting(JULY)["Основание"], "Сверка")

    def test_active_keys_and_late_payment(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.m.payment(JUNE, 1, "Д17")
        with self.assertRaises(ValueError):
            self.m.payment(JULY, 1, "Д17")
        self.m.split(SPLIT, "Сверка")
        with self.assertRaises(sqlite3.IntegrityError):
            self.m.payment(JULY, 1)
        with self.assertRaises(sqlite3.IntegrityError):
            self.m.payment(JUNE, 1)
        self.m.payment("2026-07-31", 1, "Д18")
        self.m.merge()
        with self.assertRaises(sqlite3.IntegrityError):
            self.m.payment(JULY, 1, "Д18")
        self.m.payment(AUGUST, 1)
        self.assertEqual(self.m.balances(AUGUST, True)[7], 109999)
        self.assertEqual(self.m.balances(AUGUST)[7], 109998)
        self.assertEqual(self.m.balances(JUNE)[7], 110000)

    def test_position_identity(self):
        for sql in ("UPDATE Позиции SET Документ='Д17' WHERE Номер=7",
                    "DELETE FROM Позиции WHERE Номер=4",
                    "INSERT INTO Позиции VALUES (8,'62',NULL,'К1',NULL,0)",
                    "INSERT INTO Позиции VALUES (9,'62',NULL,'К1','Д17',0)"):
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError), self.db:
                self.db.execute(sql)

    def test_negative_balance_reverses_both_legs(self):
        self.m.payment(JUNE, 120000)
        self.m.split({A: -6000, B: -4000}, "Сверка")
        self.assertEqual(self.postings(JULY), [(7, 4, 6000), (7, 5, 4000)])
        self.m.merge()
        self.assertEqual(self.postings(AUGUST), [(4, 7, 6000), (5, 7, 4000)])
        self.assertEqual(self.m.balances(AUGUST), self.m.balances(JUNE))

    def test_zero_positions_do_not_produce_postings(self):
        self.m.payment(JUNE, 110000)
        self.m.split({}, "Нулевой остаток")
        self.m.merge()
        self.assertEqual(self.postings(JULY) + self.postings(AUGUST), [])
        self.assertEqual(self.m.turnover(JULY), {})
        self.assertEqual(self.m.balances(AUGUST)[7], 0)

    def test_zero_total_still_requires_two_postings(self):
        self.m.split(SPLIT, "Сверка")
        self.m.payment(JULY, 110000, "Д17")
        self.m.merge()
        self.assertEqual(self.m.balances(JULY), {3: 160000, 7: 0, 4: -40000, 5: 40000})
        self.assertEqual(self.postings(AUGUST), [(4, 7, 40000), (7, 5, 40000)])
        self.assertEqual(self.m.balances(AUGUST), {3: 160000, 7: 0, 4: 0, 5: 0})

    def test_equal_totals_do_not_justify_mixing_partners(self):
        with self.db:
            self.db.execute("INSERT INTO Позиции VALUES (8,'62',NULL,'К2',NULL,-110000)")
            self.db.execute("INSERT INTO Позиции VALUES (9,'62',NULL,'К2','Д17',0)")
        with self.assertRaises(ValueError):
            self.m.split({}, "Общий ноль")
        with self.assertRaises(ValueError):
            self.m.split({A: 100000, ("К2", "Д17"): -100000}, "Тоже ноль")
        with self.assertRaises(sqlite3.IntegrityError), self.db:
            self.db.execute("INSERT INTO Проводки VALUES (2,?,'Перенос',9,7,110000)", (JULY,))
        self.assertEqual(self.postings(JULY), [])
        self.m.split({**SPLIT, ("К2", "Д17"): -110000}, "По контрагентам")
        self.assertEqual(self.m.balances(JULY)[9], -110000)
        self.m.merge()
        self.assertEqual(self.m.balances(AUGUST), self.m.balances(JUNE))

    def test_database_failure_rolls_back_first_pair(self):
        self.db.execute("""
            CREATE TRIGGER Прерывание BEFORE INSERT ON Проводки WHEN NEW.Дебет = 5
            BEGIN SELECT RAISE(ABORT, 'Сбой второй записи'); END
        """)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "Сбой"):
            self.m.split(SPLIT, "Сверка")
        self.assertEqual(self.postings(JULY), [])
        self.assertIsNone(self.m.balances(JULY))

    def test_all_splits_in_thousands(self):
        for part in range(0, 110001, 1000):
            with self.subTest(part=part):
                model = Transfer()
                try:
                    model.split({A: part, B: 110000 - part}, "Вариант")
                    model.payment(JULY, 70000, "Д17")
                    model.merge()
                    self.assertEqual(model.balances(JULY), {
                        3: 120000, 7: 0, 4: part - 70000, 5: 110000 - part})
                    self.assertEqual(model.balances(AUGUST), {3: 120000, 7: 40000, 4: 0, 5: 0})
                finally:
                    model.close()


if __name__ == "__main__":
    unittest.main()
