"""Опыт 58. Проверки работающей базы, отказов и состава чистых поставок."""

import sqlite3
import unittest
from itertools import combinations

import _module_paths
from lunch import (ANNA, BORIS, VERA, TODAY, TOMORROW, DAYS, PEOPLE, NAME, HOTEL,
                   KITCHEN, BY_REQUEST, INCLUDED, cancel, recipients, register)
from projections import project
from shared_people import (FOOD, PERSONS, LODGING, FULL_NAME, TABLE_NO, EDITIONS,
                           SUPPLIER, PREVIOUS, AUTHOR, MOMENT, SHARED, V1, V2, V3,
                           cafe, extract, attach_hotel, settle, owners, assemble, new_person)
from storage import members


def schema(m):
    return m.rows("SELECT name, rootpage, sql FROM sqlite_master ORDER BY name")


class SharedPeople(unittest.TestCase):
    def check_old_answers(self, m):
        self.assertEqual(m.read(BORIS, FULL_NAME), "Белов Борис Иванович")
        self.assertEqual(m.read(BORIS, TABLE_NO, TODAY), 7)
        self.assertEqual(m.read(BORIS, TABLE_NO, TOMORROW), 3)
        self.assertEqual(recipients(m, TODAY, BY_REQUEST), [BORIS, VERA])
        self.assertEqual(recipients(m, TOMORROW, BY_REQUEST), [BORIS])
        self.assertEqual(m.rows("SELECT issuer FROM ref WHERE id=?", BORIS), [(PEOPLE,)])
        self.assertEqual(m.rows("PRAGMA foreign_key_check"), [])
        self.assertEqual(m.rows("PRAGMA integrity_check"), [("ok",)])
        m.validate()

    def test_move_preserves_all_rows_and_the_physical_schema(self):
        with cafe() as m:
            self.check_old_answers(m)
            before = set(m.db.iterdump())
            tables = schema(m)
            self.assertFalse(m.fits(HOTEL.prop, "Свойства"))
            extract(m)
            self.assertFalse(before - set(m.db.iterdump()))
            self.assertEqual(schema(m), tables)
            self.assertEqual(members(m, PEOPLE), [BORIS, VERA])
            self.check_old_answers(m)

    def test_incomplete_and_foreign_items_leave_no_trace(self):
        with cafe() as m:
            before = list(m.db.iterdump())
            for move, problem in [((PEOPLE,), "состав категории"),
                                  ((PEOPLE, NAME), "ФИО"), ((BORIS,), "описания")]:
                with self.subTest(move=move):
                    with self.assertRaisesRegex(ValueError, problem):
                        extract(m, move)
                    self.assertEqual(list(m.db.iterdump()), before)
                    self.assertEqual(members(m, EDITIONS), [V1])
            extract(m)
            self.check_old_answers(m)

    def test_edition_history_and_property_assignments(self):
        with cafe() as m:
            extract(m)
            attach_hotel(m)
            for item in SHARED:
                self.assertEqual([m.read(item, SUPPLIER, v) for v in (V1, V2, V3)],
                                 [FOOD, PERSONS, PERSONS])
            self.assertEqual(m.read(V3, PREVIOUS), V2)
            self.assertEqual(m.read(V2, PREVIOUS), V1)
            self.assertIsNone(m.read(V1, PREVIOUS))
            self.assertEqual(m.attr(V2, AUTHOR), "Разработчик Б")
            self.assertLess(m.attr(V1, MOMENT), m.attr(V2, MOMENT))
            self.assertEqual(owners(m, V2), {**owners(m, V1), **dict.fromkeys(SHARED, PERSONS)})
            self.assertEqual(owners(m, V3)[TABLE_NO], FOOD)
            self.assertEqual(owners(m, V3)[HOTEL.prop], LODGING)
            self.assertNotIn(BORIS, owners(m, V3))
            self.assertNotIn(BY_REQUEST, owners(m, V3))

    def test_connecting_hotel_adds_only_one_table(self):
        with cafe() as m:
            with self.assertRaisesRegex(ValueError, "Р2"):
                attach_hotel(m)
            extract(m)
            before = set(m.db.iterdump())
            tables = set(schema(m))
            attach_hotel(m)
            extra = set(schema(m)) - tables
            self.assertEqual([name for name, _, _ in extra], [HOTEL.table])
            settle(m)
            self.assertFalse(before - set(m.db.iterdump()))
            self.check_old_answers(m)
            self.assertEqual(members(m, PEOPLE), [ANNA, BORIS, VERA])
            for t in (HOTEL.table, KITCHEN.table):
                targets = {row[2] for row in m.rows(f'PRAGMA foreign_key_list("{t}")')}
                self.assertEqual(targets, {PEOPLE, DAYS})
            self.assertEqual(project(m, HOTEL.prop, TODAY), [ANNA, BORIS])
            self.assertEqual(recipients(m, TODAY, INCLUDED), [ANNA, BORIS, VERA])
            cancel(m, KITCHEN, TODAY, BORIS)
            self.assertEqual(recipients(m, TODAY, BY_REQUEST), [VERA])
            self.assertEqual(recipients(m, TODAY, INCLUDED), [ANNA, BORIS, VERA])

    def test_failure_after_create_table_rolls_back_even_the_table(self):
        with cafe() as m:
            extract(m)
            with m.change():
                m.category(V3)  # Ссылка будущей редакции уже занята местным описанием.
            before = list(m.db.iterdump())
            with self.assertRaises(sqlite3.IntegrityError):
                attach_hotel(m)
            self.assertEqual(list(m.db.iterdump()), before)
            self.assertFalse(m.rows("SELECT 1 FROM sqlite_master WHERE name=?", HOTEL.table))
            self.check_old_answers(m)

    def test_same_caption_does_not_transfer_references(self):
        with cafe() as m:
            other = "Другая категория"
            with m.change():
                m.register(other, "Категории")
                m.field(other, "К.Имя", m.attr(PEOPLE, "К.Имя"))
            self.assertFalse(m.fits(BORIS, other))
            extract(m)
            self.check_old_answers(m)

    def test_same_name_does_not_merge_people(self):
        with cafe() as m:
            extract(m)
            attach_hotel(m)
            settle(m)
            new_person(m, "Ф4", "Борис", m.read(BORIS, FULL_NAME))
            register(m, HOTEL, TODAY, "Ф4")
            self.assertEqual(recipients(m, TODAY, INCLUDED), [ANNA, BORIS, VERA, "Ф4"])

    def test_every_nonempty_selection_in_all_three_editions(self):
        with cafe() as m:
            extract(m)
            attach_hotel(m)
            settle(m)
            for v, modules in [(V1, [FOOD]), (V2, [FOOD, PERSONS]), (V3, [FOOD, PERSONS, LODGING])]:
                for size in range(1, len(modules) + 1):
                    for selected in combinations(modules, size):
                        with self.subTest(edition=v, selected=selected):
                            if v != V1 and PERSONS not in selected:
                                with self.assertRaisesRegex(ValueError, "Физические лица.*Лица"):
                                    with assemble(m, v, *selected):
                                        self.fail("Удалось собрать без общего справочника")
                                continue
                            with assemble(m, v, *selected) as db:
                                self.assertEqual(members(db, PEOPLE), [])
                                self.assertFalse(db.fits(BY_REQUEST, "Категории"))
                                self.assertFalse(db.fits(INCLUDED, "Категории"))
                                self.assertEqual(db.fits(KITCHEN.prop, "Свойства"), FOOD in selected)
                                self.assertEqual(db.fits(HOTEL.prop, "Свойства"), LODGING in selected)
                                self.assertEqual(db.fits(TABLE_NO, "Свойства"), FOOD in selected)
                                self.assertEqual(db.rows("PRAGMA foreign_key_check"), [])

    def test_fresh_hotel_accepts_its_own_guest(self):
        with cafe() as m:
            extract(m)
            attach_hotel(m)
            settle(m)
            with assemble(m, V3, PERSONS, LODGING) as hotel:
                self.assertFalse(hotel.rows("SELECT 1 FROM sqlite_master WHERE name=?", KITCHEN.table))
                self.assertFalse(hotel.rows("SELECT 1 FROM fact WHERE p=?", FULL_NAME))
                self.assertEqual(hotel.rows('SELECT * FROM "Физические лица"'), [])
                with hotel.change():
                    hotel.register("Д9", DAYS)
                    hotel.db.execute('INSERT INTO "Дни" (Ссылка) VALUES (?)', ("Д9",))
                new_person(hotel, "Ф9", "Ирина", "Лесина Ирина Петровна")
                register(hotel, HOTEL, "Д9", "Ф9")
                self.assertEqual(project(hotel, HOTEL.prop, "Д9"), ["Ф9"])
                self.assertEqual(hotel.read("Ф9", FULL_NAME), "Лесина Ирина Петровна")
                self.assertFalse(m.fits("Ф9", PEOPLE))


if __name__ == "__main__":
    unittest.main()
