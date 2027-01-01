"""Опыт 56. Поставки, отмены и все пары списков для трёх человек."""

import sqlite3
import unittest
from itertools import product

import _module_paths
from lunch import (ANNA, BORIS, VERA, BY_REQUEST, HOTEL, INCLUDED, KITCHEN, LUNCH,
                   RULES, TODAY, TOMORROW, add_rule, cancel, installation, recipients, register)
from projections import project, projection
from storage import members


def both_rules(m):
    add_rule(m, BY_REQUEST, KITCHEN.prop)
    add_rule(m, INCLUDED, KITCHEN.prop, HOTEL.prop)


class Lunch(unittest.TestCase):
    def check_absent(self, m, source):
        self.assertFalse(m.rows("SELECT 1 FROM sqlite_master WHERE name=?", source.table))
        self.assertFalse(m.rows("SELECT 1 FROM ref WHERE id IN (?, ?)", source.table, source.prop))

    def test_hotel_alone(self):
        with installation(HOTEL) as m:
            self.check_absent(m, KITCHEN)
            self.assertFalse(m.fits(LUNCH, "Свойства"))
            self.assertFalse(m.fits(RULES, "Категории"))
            register(m, HOTEL, TODAY, ANNA, BORIS)
            self.assertEqual(project(m, HOTEL.prop, TODAY), [ANNA, BORIS])

    def test_missing_hotel_rejects_the_whole_rule(self):
        with installation(KITCHEN) as m:
            self.check_absent(m, HOTEL)
            add_rule(m, BY_REQUEST, KITCHEN.prop)
            with self.assertRaisesRegex(ValueError, "Проживают"):
                add_rule(m, INCLUDED, KITCHEN.prop, HOTEL.prop)
            self.assertFalse(m.fits(INCLUDED, "Категории"))
            self.assertEqual(members(m, RULES), [BY_REQUEST])
            self.assertEqual(members(m, INCLUDED), [])
            register(m, KITCHEN, TODAY, BORIS, VERA)
            self.assertEqual(recipients(m, TODAY, BY_REQUEST), [BORIS, VERA])

    def test_rule_is_the_context_and_needs_people_by_day(self):
        with installation(KITCHEN) as m:
            add_rule(m, BY_REQUEST, KITCHEN.prop)
            with m.change():
                projection(m, "Дни обедов", "Заявки", "Заявки.Человек", "Заявки.День")
            with self.assertRaisesRegex(ValueError, "людей по дню"):
                add_rule(m, INCLUDED, KITCHEN.prop, "Дни обедов")
            self.assertEqual(members(m, RULES), [BY_REQUEST])
            with self.assertRaisesRegex(ValueError, "контекст"):
                recipients(m, TODAY, INCLUDED)
            self.assertEqual(recipients(m, TODAY, BY_REQUEST), [])

    def test_two_people_with_the_same_name(self):
        people = ((BORIS, "Борис"), ("Ф4", "Борис"))
        with installation(HOTEL, KITCHEN, people=people) as m:
            both_rules(m)
            register(m, HOTEL, TODAY, BORIS)
            register(m, KITCHEN, TODAY, BORIS, "Ф4")
            self.assertEqual(recipients(m, TODAY, INCLUDED), [BORIS, "Ф4"])

    def test_rules_preserve_the_source_descriptions(self):
        def descriptions(m):
            return {table: set(m.rows(f"SELECT * FROM {table}"))
                    for table in ("ref", "field", "extra", "assignment", "fact", "sqlite_master")}

        with installation(HOTEL, KITCHEN) as m:
            before = descriptions(m)
            both_rules(m)
            after = descriptions(m)
            for table in ("ref", "field", "extra"):
                self.assertLessEqual(before[table], after[table], table)
            for table in ("assignment", "fact", "sqlite_master"):
                self.assertEqual(before[table], after[table], table)
            self.assertEqual(members(m, BY_REQUEST), [KITCHEN.prop])
            self.assertEqual(members(m, INCLUDED), sorted([KITCHEN.prop, HOTEL.prop]))

    def test_empty_hotel_and_cancellations(self):
        with installation(HOTEL, KITCHEN) as m:
            both_rules(m)
            register(m, KITCHEN, TODAY, BORIS, VERA)
            self.assertEqual(project(m, HOTEL.prop, TODAY), [])
            self.assertEqual(recipients(m, TODAY, INCLUDED), [BORIS, VERA])
            register(m, HOTEL, TODAY, ANNA, BORIS)
            register(m, KITCHEN, TOMORROW, BORIS)
            self.assertEqual(recipients(m, TODAY, BY_REQUEST), [BORIS, VERA])
            self.assertEqual(recipients(m, TODAY, INCLUDED), [ANNA, BORIS, VERA])
            cancel(m, KITCHEN, TODAY, BORIS)
            self.assertEqual(recipients(m, TODAY, BY_REQUEST), [VERA])
            self.assertEqual(recipients(m, TODAY, INCLUDED), [ANNA, BORIS, VERA])
            cancel(m, HOTEL, TODAY, BORIS)
            self.assertEqual(recipients(m, TODAY, INCLUDED), [ANNA, VERA])
            self.assertEqual(recipients(m, TOMORROW, INCLUDED), [BORIS])

    def test_stay_cancelled_first(self):
        with installation(KITCHEN, HOTEL) as m:
            both_rules(m)
            register(m, HOTEL, TODAY, BORIS)
            register(m, KITCHEN, TODAY, BORIS)
            cancel(m, HOTEL, TODAY, BORIS)
            self.assertEqual(recipients(m, TODAY, INCLUDED), [BORIS])
            cancel(m, KITCHEN, TODAY, BORIS)
            self.assertEqual(recipients(m, TODAY, INCLUDED), [])

    def test_key_in_one_table_does_not_exclude_a_row_in_the_other(self):
        with installation(HOTEL, KITCHEN) as m:
            for source in (HOTEL, KITCHEN):
                register(m, source, TODAY, BORIS)
                with self.assertRaises(sqlite3.IntegrityError):
                    register(m, source, TODAY, BORIS)
            self.assertEqual(m.rows("PRAGMA foreign_key_check"), [])

    def test_omitted_reference_passes_but_loses_anna(self):
        with installation(HOTEL, KITCHEN) as m:
            add_rule(m, INCLUDED, KITCHEN.prop)  # Пропустили «Проживают».
            register(m, HOTEL, TODAY, ANNA, BORIS)
            register(m, KITCHEN, TODAY, BORIS, VERA)
            m.validate()
            missing = set(project(m, HOTEL.prop, TODAY)) - set(recipients(m, TODAY, INCLUDED))
            self.assertEqual(missing, {ANNA})

    def test_all_pairs_in_both_orders(self):
        people = (ANNA, BORIS, VERA)
        lists = [tuple(x for x, yes in zip(people, flags) if yes)
                 for flags in product([False, True], repeat=len(people))]
        for order in [(HOTEL, KITCHEN), (KITCHEN, HOTEL)]:
            with installation(*order) as m:
                both_rules(m)
                same = overcount = 0
                for guests, requests in product(lists, repeat=2):
                    with self.subTest(order=order, guests=guests, requests=requests):
                        m.db.execute("DELETE FROM Проживания")
                        m.db.execute("DELETE FROM Заявки")
                        register(m, HOTEL, TODAY, *guests)
                        register(m, KITCHEN, TODAY, *requests)
                        by_request = recipients(m, TODAY, BY_REQUEST)
                        included = recipients(m, TODAY, INCLUDED)
                        sql = m.rows("""
                            SELECT Человек FROM Заявки WHERE День=?
                            UNION
                            SELECT Человек FROM Проживания WHERE День=?
                            ORDER BY Человек
                        """, TODAY, TODAY)
                        self.assertEqual(by_request, list(requests))
                        self.assertEqual(included, sorted(set(guests) | set(requests)))
                        self.assertEqual(included, [x for x, in sql])
                        same += by_request == included
                        overcount += len(guests) + len(requests) > len(included)
                self.assertEqual((same, overcount), (27, 37))


if __name__ == "__main__":
    unittest.main()
