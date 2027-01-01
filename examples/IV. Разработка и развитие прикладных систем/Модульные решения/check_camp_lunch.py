"""Опыт 57. Две смены, отдельные заявки, перенос заезда и проверка описаний."""

import sqlite3
import unittest
from itertools import product

import _module_paths
from camp_lunch import (CALENDAR, ROSTER, S1, S2, GLEB, PEOPLE_IN_EXAMPLE,
                        SHIFT_DAYS, PARTICIPANTS, ON_DAY, DAILY, PAIRS, FIRST,
                        SECOND, AT_LUNCH, add_camp, add_daily, add_meal_calendar,
                        by_shifts, fill)
from lunch import (ANNA, BORIS, VERA, TODAY, TOMORROW, KITCHEN, HOTEL, INCLUDED,
                   BY_REQUEST, RULES, add_rule, cancel, installation, recipients, register)
from projections import project
from storage import members


def connect(m):
    add_camp(m)
    add_daily(m)
    add_rule(m, INCLUDED, KITCHEN.prop, DAILY)


class CampLunch(unittest.TestCase):
    def test_day_is_not_a_shift(self):
        with installation(KITCHEN) as m:
            add_camp(m)
            add_rule(m, BY_REQUEST, KITCHEN.prop)
            with self.assertRaisesRegex(ValueError, "по дню"):
                add_rule(m, INCLUDED, KITCHEN.prop, PARTICIPANTS)
            self.assertEqual(members(m, RULES), [BY_REQUEST])
            self.assertFalse(m.fits(INCLUDED, "Категории"))
            with self.assertRaisesRegex(ValueError, "тип аргумента"):
                project(m, PARTICIPANTS, TODAY)

    def test_camp_alone_and_missing_camp(self):
        with installation() as m:
            add_camp(m)
            self.assertFalse(m.fits(KITCHEN.prop, "Проекции"))
            self.assertFalse(m.fits(DAILY, "Свойства"))
            self.assertEqual(project(m, SHIFT_DAYS, S1), [])
        with installation(KITCHEN) as m:
            with self.assertRaisesRegex(ValueError, SHIFT_DAYS):
                add_daily(m)
            self.assertFalse(m.fits(ON_DAY, "Проекции"))

    def test_invalid_chain_rolls_back(self):
        with installation(KITCHEN) as m:
            add_camp(m)
            # На входе второго свойства нужен день. С первой проекции пришла смена.
            with self.assertRaisesRegex(ValueError, "не подходит второму"):
                add_daily(m, second=KITCHEN.prop)
            # У обеих проекций совпали промежуточные типы, но результатом стал день.
            with self.assertRaisesRegex(ValueError, "результат новой проекции"):
                add_daily(m, second=SHIFT_DAYS)
            self.assertFalse(m.fits(ON_DAY, "Проекции"))
            self.assertFalse(m.fits(DAILY, "Проекции"))
            self.assertFalse(m.rows("SELECT 1 FROM sqlite_master WHERE name=?", PAIRS))
            add_daily(m)
            self.assertEqual(project(m, DAILY, TODAY), [])

    def test_existing_descriptions_and_data_are_preserved(self):
        with installation(KITCHEN, people=PEOPLE_IN_EXAMPLE) as m:
            add_camp(m)
            add_rule(m, BY_REQUEST, KITCHEN.prop)
            fill(m)
            old = set(m.db.iterdump())
            add_daily(m)
            add_rule(m, INCLUDED, KITCHEN.prop, DAILY)
            self.assertFalse(old - set(m.db.iterdump()))
            self.assertFalse(m.fits(HOTEL.prop, "Свойства"))
            self.assertEqual(m.attr(DAILY, FIRST), ON_DAY)
            self.assertEqual(m.attr(DAILY, SECOND), PARTICIPANTS)
            self.assertEqual(m.rows("SELECT type FROM sqlite_master WHERE name=?", PAIRS),
                             [("view",)])
            self.assertEqual(project(m, SHIFT_DAYS, S2), [TODAY, TOMORROW])
            self.assertEqual(project(m, PARTICIPANTS, S1), [ANNA, BORIS])
            self.assertEqual(recipients(m, TODAY, BY_REQUEST), [BORIS, GLEB])
            self.assertEqual(m.rows("PRAGMA foreign_key_check"), [])

    def test_reschedule_and_no_shifts(self):
        with installation(KITCHEN, people=PEOPLE_IN_EXAMPLE) as m:
            connect(m)
            fill(m)
            self.assertEqual(project(m, ON_DAY, TODAY), [S1, S2])
            self.assertEqual(recipients(m, TODAY, INCLUDED), [ANNA, BORIS, VERA, GLEB])
            with m.db:
                m.db.execute('DELETE FROM "Календарь смен" WHERE День=? AND Смена=?', (TODAY, S2))
            self.assertEqual(recipients(m, TODAY, INCLUDED), [ANNA, BORIS, GLEB])
            self.assertEqual(recipients(m, TOMORROW, INCLUDED), [BORIS, VERA])
            with m.db:
                m.db.execute('DELETE FROM "Календарь смен" WHERE День=?', (TODAY,))
            self.assertEqual(project(m, DAILY, TODAY), [])
            self.assertEqual(recipients(m, TODAY, INCLUDED), [BORIS, GLEB])

    def test_arrival_after_lunch_keeps_the_day(self):
        with installation(KITCHEN, people=PEOPLE_IN_EXAMPLE) as m:
            add_camp(m)
            fill(m)
            add_meal_calendar(m)
            add_daily(m, first=AT_LUNCH)
            add_rule(m, INCLUDED, KITCHEN.prop, DAILY)
            sql = 'INSERT INTO "Без обеда" (Смена, День) VALUES (?, ?)'
            with self.assertRaises(sqlite3.IntegrityError), m.db:
                m.db.execute(sql, (S1, TOMORROW))  # Такого дня у С1 нет.
            with m.db:
                m.db.execute(sql, (S2, TODAY))
            self.assertEqual(project(m, ON_DAY, TODAY), [S1, S2])
            self.assertEqual(project(m, AT_LUNCH, TODAY), [S1])
            self.assertEqual(project(m, SHIFT_DAYS, S2), [TODAY, TOMORROW])
            self.assertEqual(by_shifts(m, TODAY), [ANNA, BORIS, VERA])
            self.assertEqual(by_shifts(m, TODAY, AT_LUNCH), [ANNA, BORIS])
            self.assertEqual(recipients(m, TODAY, INCLUDED), [ANNA, BORIS, GLEB])
            self.assertEqual(recipients(m, TOMORROW, INCLUDED), [BORIS, VERA])
            with m.db:
                m.db.execute('DELETE FROM "Календарь смен" WHERE Смена=? AND День=?', (S2, TODAY))
            self.assertEqual(m.rows('SELECT * FROM "Без обеда"'), [])

    def test_each_basis_can_disappear_separately(self):
        with installation(KITCHEN, people=PEOPLE_IN_EXAMPLE) as m:
            connect(m)
            fill(m)
            cancel(m, KITCHEN, TODAY, BORIS)
            self.assertIn(BORIS, recipients(m, TODAY, INCLUDED))
            for shift, expected in ((S1, True), (S2, False)):
                with m.db:
                    m.db.execute('DELETE FROM "Состав смен" WHERE Смена=? AND Человек=?',
                                 (shift, BORIS))
                for day in (TODAY, TOMORROW):
                    self.assertEqual(BORIS in recipients(m, day, INCLUDED), expected)

    def test_keys_and_foreign_keys(self):
        with installation(KITCHEN) as m:
            add_camp(m)
            for table, field, value in ((CALENDAR, "День", TODAY), (ROSTER, "Человек", BORIS)):
                sql = f'INSERT INTO "{table}" (Смена, "{field}") VALUES (?, ?)'
                with m.db:
                    m.db.execute(sql, (S1, value))
                for args in ((S1, value), ("С9", value), (S1, "Нет ссылки")):
                    with self.assertRaises(sqlite3.IntegrityError), m.db:
                        m.db.execute(sql, args)

    def test_all_256_combinations(self):
        people = (ANNA, BORIS)
        groups = [(), (ANNA,), (BORIS,), people]
        calendars = [(), (S1,), (S2,), (S1, S2)]
        duplicates = 0
        with installation(KITCHEN) as m:
            connect(m)
            for active, first, second, requests in product(calendars, groups, groups, groups):
                with self.subTest(active=active, first=first, second=second, requests=requests):
                    rosters = {S1: first, S2: second}
                    with m.db:
                        m.db.execute('DELETE FROM "Календарь смен"')
                        m.db.execute('DELETE FROM "Состав смен"')
                        m.db.execute("DELETE FROM Заявки")
                        m.db.executemany('INSERT INTO "Календарь смен" (Смена, День) VALUES (?, ?)',
                                         [(s, TODAY) for s in active])
                        m.db.executemany('INSERT INTO "Состав смен" (Смена, Человек) VALUES (?, ?)',
                                         [(s, p) for s in rosters for p in rosters[s]])
                    register(m, KITCHEN, TODAY, *requests)

                    # Независимая проверка по каждому человеку из исходных списков.
                    expected = [p for p in people if any(p in rosters[s] for s in active)]
                    meals = [p for p in people if p in requests or p in expected]
                    self.assertEqual(by_shifts(m, TODAY), expected)
                    self.assertEqual(project(m, DAILY, TODAY), expected)
                    self.assertEqual(recipients(m, TODAY, INCLUDED), meals)
                    duplicates += sum(len(rosters[s]) for s in active) > len(expected)
        self.assertEqual(duplicates, 28)


if __name__ == "__main__":
    unittest.main()
