"""Опыт 9 (адреса) и опыт 10 (позиции). Запуск из любой рабочей папки."""

import sqlite3
import unittest

from analytics import Delivery, ALL, START
from positions import Ledger, FIRST, NEXT

BEFORE = "2026-06-30"
AFTER = "2026-07-02"
STOCK = ("Запасы", {"Товар": "Т1", "Склад": "Новый"})
BANK = ("51", {"БанковскийСчёт": "Б1"})


class DeliveryTests(unittest.TestCase):
    def setUp(self):
        self.model = Delivery()
        self.addCleanup(self.model.close)
        self.db = self.model.db

    def test_change_only_for_organizations(self):
        for day in (BEFORE, START):
            self.assertEqual(self.model.one("Ф1", day)["Адрес"], "А4")
            self.assertIsNone(self.model.one("Ф2", day)["Адрес"])
        self.assertEqual(self.model.one("О1", BEFORE)["Источник"], "")
        self.assertEqual(self.model.one("О1", START, "Центр")["Источник"], ALL)
        self.assertEqual(self.model.one("О1", START, "Север")["Адрес"], "А2")
        self.assertEqual([len(self.model.report(d)) for d in (BEFORE, START)], [4, 5])

    def test_unknown_owner_inapplicable_branch_and_incomplete_query(self):
        for args in (("Ф1", START, "Север"), ("О1", BEFORE, "Север"),
                     ("О1", START, ALL), ("О1", START), ("О2", START),
                     ("О2", START, "Центр"), ("О3", START), ("Ф1", "2026-05-01")):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.model.one(*args)
        self.assertIsNone(self.model.one("О2", START, "Юг")["Адрес"])

    def test_database_guards(self):
        for args in (("Ф1", START, ALL), ("О1", BEFORE, ALL), ("О1", START, ""),
                     ("О1", START, "Юг"), ("О2", START, "Север")):
            with self.subTest(args=args), self.assertRaises(sqlite3.IntegrityError):
                self.model.assign(*args, "А1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.model.assign("О1", START, ALL, "А9")
        with self.assertRaises(ValueError):
            self.model.assign("О1", "2026-02-29", ALL, "А2")
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_general_can_end_without_restoring_old_version(self):
        self.model.assign("О1", AFTER, ALL, None)
        self.assertIsNone(self.model.one("О1", AFTER, "Центр")["Адрес"])
        self.assertEqual(self.model.one("О1", AFTER, "Север")["Адрес"], "А2")
        self.assertEqual(self.model.one("О1", START, "Центр")["Адрес"], "А3")
        self.assertEqual(self.model.one("О1", BEFORE)["Адрес"], "А3")

    def test_ending_exception_exposes_current_general_rule(self):
        self.model.assign("О1", AFTER, ALL, "А1")
        self.assertEqual(self.model.one("О1", AFTER, "Север")["Адрес"], "А2")
        self.model.assign("О1", AFTER, "Север", None)
        self.assertEqual(self.model.one("О1", AFTER, "Север")["Адрес"], "А1")
        self.assertEqual(self.model.one("О1", AFTER, "Север")["Источник"], ALL)
        self.assertEqual(self.model.one("О1", START, "Север")["Адрес"], "А2")

    def test_equal_values_new_branch_and_new_version(self):
        self.model.assign("О1", START, "Центр", "А3")
        self.model.assign("О1", AFTER, ALL, "А1")
        self.db.execute("INSERT INTO Филиалы VALUES ('О1','Восток')")
        self.assertEqual(self.model.one("О1", AFTER, "Центр")["Адрес"], "А3")
        self.assertEqual(self.model.one("О1", AFTER, "Восток")["Адрес"], "А1")
        self.db.execute("INSERT INTO Назначения VALUES ('Организации','С3','2026-08-01','Дата')")
        self.assertIsNone(self.model.one("О1", "2026-08-01")["Адрес"])


class LedgerTests(unittest.TestCase):
    def setUp(self):
        self.model = Ledger(examples=False)
        self.addCleanup(self.model.close)
        self.db = self.model.db

    def total(self, account, day=NEXT, start=FIRST):
        row = next(r for r in self.model.report(day, start, totals=True) if r["Счёт"] == account)
        return tuple(row[k] for k in ("Входящий", "Дт", "Кт", "Остаток"))

    def test_shapes_and_wrong_keys(self):
        self.assertEqual(self.model.fields("51"), ("БанковскийСчёт",))
        self.assertEqual(self.model.fields("62"), ("Контрагент", "Документ"))
        for account, fields in [("51", {}), ("51", {"Склад": "Новый"}),
                                ("62", {"Контрагент": "К1", "Документ": "Д99"}),
                                ("62", {"Контрагент": "К1", "Документ": "Д17", "Склад": ""}),
                                ("Запасы", {"Товар": "Т1", "Склад": "*"})]:
            with self.assertRaises(ValueError):
                self.model.find(account, FIRST, **fields)

    def test_read_does_not_issue_id(self):
        self.assertIsNone(self.model.find(STOCK[0], FIRST, **STOCK[1]))
        zeros = {r["Склад"]: r["Номер"] for r in self.model.report(FIRST)
                 if r["Счёт"] == "Запасы" and not r["Остаток"]}
        self.assertEqual(zeros, {"Выставочный": 2, "Новый": None})
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM Позиции").fetchone()[0], 5)

    def test_internal_transfer(self):
        self.assertEqual(self.model.move(NEXT, 6), (6, 1))
        self.assertEqual(self.total("Запасы", FIRST), (50, 0, 0, 50))
        self.assertEqual(self.total("Запасы"), (50, 6, 6, 50))
        self.assertIsNone(self.model.find(STOCK[0], FIRST, **STOCK[1]))
        self.assertEqual(self.model.find(STOCK[0], NEXT, **STOCK[1]), 6)
        self.assertEqual(self.model.move(NEXT, 6), (6, 1))
        self.assertEqual(self.total("Запасы"), (50, 12, 12, 50))
        self.assertEqual(len(self.model.journal(NEXT)), 2)
        self.assertEqual(len(self.model.journal(FIRST)), 0)

    def test_payment_and_later_interval(self):
        self.assertEqual(self.model.payment(NEXT, 30000), (3, 4))
        self.assertEqual(self.total("51"), (20000, 30000, 0, 50000))
        self.assertEqual(self.total("62"), (140000, 0, 30000, 110000))
        self.assertEqual({r["Документ"]: r["Остаток"] for r in self.model.report(NEXT)
                          if r["Счёт"] == "62"}, {"Д17": 70000, "Д18": 40000})
        self.model.payment("2026-06-22", 5000, "Д18")
        self.assertEqual(self.total("62", "2026-06-22", "2026-06-22"), (110000, 0, 5000, 105000))
        with self.assertRaises(ValueError):
            self.model.report(FIRST, NEXT)

    def test_rollback_of_new_reference_and_invalid_pair(self):
        for other, err in [(BANK, sqlite3.IntegrityError), (STOCK, sqlite3.IntegrityError),
                           (("62", {"Контрагент": "К1"}), ValueError)]:
            with self.assertRaises(err):
                self.model.post(NEXT, "Проверка", STOCK, other, 1)
            self.assertIsNone(self.model.find(STOCK[0], NEXT, **STOCK[1]))
            self.assertEqual(self.model.journal(NEXT), [])
        for bad in (0, -1, 0.1, True):
            with self.assertRaises(ValueError):
                self.model.move(NEXT, bad)
        self.assertEqual(self.model.move(NEXT, 1), (6, 1))

    def test_unique_and_immutable(self):
        self.model.move(NEXT, 6)
        for key in range(1, 7):
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute("""
                    INSERT INTO Позиции SELECT NULL, Счёт, Склад, Товар,
                    БанковскийСчёт, Контрагент, Документ, Открыта, Входящий
                    FROM Позиции WHERE Номер=?
                """, (key,))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE Позиции SET Склад='Северный' WHERE Номер=6")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO Позиции (Счёт, Открыта) VALUES ('51','2026-06-21')")
        with self.assertRaises(ValueError):
            self.model.move(FIRST, 4)
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_projection_of_movements_matches_totals(self):
        self.model.move(NEXT, 6)
        self.model.payment(NEXT, 30000)
        self.model.move(NEXT, 2, origin="Новый", target="Северный")
        owners = dict(self.db.execute("SELECT Номер, Счёт FROM Позиции"))
        for row in self.model.report(NEXT, totals=True):
            sums = [sum(r["Величина"] for r in self.model.journal(NEXT)
                        if owners[r[side]] == row["Счёт"]) for side in ("Дебет", "Кредит")]
            self.assertEqual(sums, [row["Дт"], row["Кт"]])
            self.assertEqual(row["Остаток"], row["Входящий"] + sums[0] - sums[1])


if __name__ == "__main__":
    unittest.main()
