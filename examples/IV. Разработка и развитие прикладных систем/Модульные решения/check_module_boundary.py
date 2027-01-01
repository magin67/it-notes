"""Опыт 63. Запуск — python check_module_boundary.py -v."""

import sqlite3
import unittest
from itertools import combinations

import _module_paths
import module_boundary as b
from lunch import (ANNA, BORIS, VERA, DAYS, TODAY, TOMORROW, NAME, PEOPLE, HOTEL, KITCHEN,
                   INCLUDED, BY_REQUEST, recipients)
from shared_people import (FOOD, FULL_NAME, LODGING, MODULES, PERSONS, PREVIOUS, SUPPLIER,
                           TABLE_NO, V1, V2, V3, assemble, attach_hotel, cafe, owners,
                           save_edition, settle)
from storage import describe, members


def trial_installations(m):
    """Контроль без обхода графа. В отдельной базе перебираем все составы с категорией."""
    source = owners(m, V1)
    other = sorted(set(source) - {PEOPLE})
    structural, suitable = set(), set()
    with m.change():
        m.register(PERSONS, MODULES)
        save_edition(m, "Проба", V1, {}, "Проверка", "2026-04-08 12:00")
        for n in range(len(other) + 1):
            for subset in combinations(other, n):
                chosen = frozenset((PEOPLE, *subset))
                # Меняем только пробный состав. Р1 остаётся исходной.
                m.db.executemany("UPDATE fact SET v=? WHERE x=? AND p=? AND ctx='Проба'",
                                 [(PERSONS if x in chosen else FOOD, x, SUPPLIER) for x in source])
                try:
                    with assemble(m, "Проба", PERSONS) as db:
                        structural.add(chosen)
                        for reading in b.HOTEL_NEEDS:
                            reading.check(db, PEOPLE)
                        suitable.add(chosen)
                except (ValueError, sqlite3.IntegrityError):
                    continue
    return structural, suitable


class ModuleBoundary(unittest.TestCase):
    def test_all_1024_choices_against_fresh_installations(self):
        with cafe() as m:
            original = owners(m, V1)
            self.assertEqual(len(original), 11)
            edges = b.links(m)
            simple = b.propose(m, V1, PEOPLE, PERSONS)
            hotel = b.propose(m, V1, PEOPLE, PERSONS, b.HOTEL_NEEDS)
            structural, suitable = trial_installations(m)
            self.assertEqual(owners(m, V1), original)
            self.assertEqual((len(structural), len(suitable)), (36, 18))
            for result, variants in ((simple, structural), (hotel, suitable)):
                self.assertIn(result.moved, variants)
                self.assertEqual(result.moved, frozenset.intersection(*variants))
            # Дополнительно сверим все варианты, а не только их пересечение.
            possible = set()
            other = sorted(set(original) - {PEOPLE})
            for n in range(len(other) + 1):
                for subset in combinations(other, n):
                    choice = frozenset((PEOPLE, *subset))
                    if all(e.target in choice or e.target in b.PLATFORM
                           for e in edges if e.source in choice):
                        possible.add(choice)
            self.assertEqual(possible, structural)
            self.assertEqual({s for s in possible if FULL_NAME in s}, suitable)

    def test_attribute_is_required_and_properties_follow_the_request(self):
        with cafe() as m:
            before = list(m.db.iterdump())
            simple = b.propose(m, V1, PEOPLE, PERSONS)
            self.assertEqual(simple.moved, {PEOPLE, NAME})
            self.assertIn("Обязательный атрибут", simple.paths[NAME])
            self.assertIn(FULL_NAME, simple.kept)
            hotel = b.propose(m, V1, PEOPLE, PERSONS, b.HOTEL_NEEDS)
            self.assertEqual(hotel.moved, {PEOPLE, NAME, FULL_NAME})
            self.assertEqual(len(hotel.kept), 8)
            other = b.propose(m, V1, PEOPLE, PERSONS, [b.Reading(TABLE_NO, "Целые", DAYS)])
            self.assertEqual(other.moved, {PEOPLE, NAME, TABLE_NO})
            self.assertEqual(list(m.db.iterdump()), before)

    def test_install_without_promising_full_name(self):
        with cafe() as m:
            b.apply(m, b.propose(m, V1, PEOPLE, PERSONS), V2)
            with assemble(m, V2, PERSONS) as small:
                self.assertEqual(describe(m, PEOPLE), describe(small, PEOPLE))
                self.assertFalse(small.fits(FULL_NAME, "Свойства"))
                self.assertEqual(members(small, PEOPLE), [])
            self.assertEqual(m.read(BORIS, FULL_NAME), "Белов Борис Иванович")
            self.assertEqual(m.read(FULL_NAME, SUPPLIER, V2), FOOD)

    def test_install_keep_history_and_find_consumers(self):
        with cafe() as m:
            initial = owners(m, V1)
            before = set(m.db.iterdump())
            p = b.propose(m, V1, PEOPLE, PERSONS, b.HOTEL_NEEDS)
            self.assertEqual(set(p.deps), {(FOOD, PERSONS)})
            self.assertEqual({e.source for e in p.deps[FOOD, PERSONS]},
                             {TABLE_NO, "Заявки.Человек", KITCHEN.prop, "Получат обед"})
            b.apply(m, p, V2)
            self.assertTrue(before <= set(m.db.iterdump()))
            self.assertEqual(owners(m, V1), initial)
            self.assertEqual(m.read(V2, PREVIOUS), V1)
            self.assertEqual(owners(m, V2), initial | dict.fromkeys(p.moved, PERSONS))
            self.assertEqual(m.read(BORIS, TABLE_NO, TODAY), 7)
            self.assertEqual(m.read(BORIS, TABLE_NO, TOMORROW), 3)
            self.assertEqual(recipients(m, TODAY, BY_REQUEST), [BORIS, VERA])
            attach_hotel(m)
            settle(m)
            self.assertEqual(recipients(m, TODAY, INCLUDED), [ANNA, BORIS, VERA])
            deps = b.dependencies(owners(m, V3), b.links(m))
            self.assertEqual(set(deps), {(FOOD, PERSONS), (LODGING, PERSONS)})
            self.assertEqual({e.source for e in deps[LODGING, PERSONS]},
                             {"Проживания.Человек", HOTEL.prop})
            with assemble(m, V3, *b.bundle(LODGING, deps)) as hotel:
                self.assertEqual(members(hotel, PEOPLE), [])
                self.assertFalse(hotel.fits(TABLE_NO, "Свойства"))
                self.assertFalse(hotel.fits(KITCHEN.table, "Категории"))
                b.HOTEL_NEEDS[0].check(hotel, PEOPLE)
            self.assertEqual(m.rows("PRAGMA foreign_key_check"), [])
            self.assertEqual(m.rows("PRAGMA integrity_check"), [("ok",)])

    def test_external_supplier_is_retained_and_transitive_dependency_found(self):
        with cafe() as m:
            b.add_countries(m)
            first = b.propose(m, b.EXTENDED, PEOPLE, PERSONS, b.HOTEL_NEEDS)
            self.assertEqual(set(first.deps), {(FOOD, PERSONS), (FOOD, b.CLASSIFIERS)})
            needs = (*b.HOTEL_NEEDS, b.Reading(b.RESIDENCE, b.COUNTRIES))
            p = b.propose(m, b.EXTENDED, PEOPLE, PERSONS, needs)
            self.assertEqual(p.moved, first.moved | {b.RESIDENCE})
            self.assertEqual(set(p.deps), {(FOOD, PERSONS), (PERSONS, b.CLASSIFIERS)})
            self.assertEqual(set(b.bundle(FOOD, p.deps)), {FOOD, PERSONS, b.CLASSIFIERS})
            b.apply(m, p, V2)
            self.assertEqual(owners(m, V2)[b.COUNTRIES], b.CLASSIFIERS)
            with self.assertRaisesRegex(ValueError, "Классификаторы"):
                with assemble(m, V2, PERSONS):
                    self.fail("Сборка без справочника стран")
            with assemble(m, V2, *b.bundle(PERSONS, p.deps)) as db:
                self.assertEqual(db.attr(b.RESIDENCE, "С.Тип"), b.COUNTRIES)
                self.assertFalse(db.fits(KITCHEN.table, "Категории"))

    def test_follow_key_types_and_roles_without_captions(self):
        with cafe() as m:
            p = b.propose(m, V1, KITCHEN.table, "Приём заявок")
            self.assertEqual(p.moved, {KITCHEN.table, "Заявки.День", "Заявки.Человек",
                                       "Ключ Заявки", PEOPLE, NAME})
            self.assertIn("А.Тип", p.paths[NAME])
            self.assertEqual({x.target for x in b.links(m) if x.reason == "Входит в ключ"},
                             {"Заявки.День", "Заявки.Человек"})
            self.assertIn(b.Link(KITCHEN.prop, "Заявки.Человек", "Роль в проекции"),
                          p.deps[FOOD, "Приём заявок"])
            b.apply(m, p, V2)

    def test_local_property_with_same_caption_stays_local(self):
        with cafe() as m:
            extra = "Пансионат.Подпись"
            with m.change():
                m.prop(extra, FULL_NAME, "Строки")
                m.assign(PEOPLE, extra)
                m.put(BORIS, extra, "Б. И. Белов")
            p = b.propose(m, V1, PEOPLE, PERSONS, b.HOTEL_NEEDS)
            self.assertEqual(p.local, (b.Link(extra, PEOPLE, "Кому назначено"),))
            self.assertNotIn(extra, p.moved)
            with self.assertRaisesRegex(ValueError, "местное"):
                b.propose(m, V1, PEOPLE, PERSONS, [b.Reading(extra, "Строки")])
            b.apply(m, p, V2)
            self.assertEqual(m.read(BORIS, extra), "Б. И. Белов")
            self.assertNotIn(extra, owners(m, V2))

    def test_reading_type_context_and_unknown_reference(self):
        with cafe() as m:
            for request, problem in ((b.Reading(FULL_NAME, "Целые"), "тип результата"),
                                     (b.Reading(TABLE_NO, "Целые"), "контекст"),
                                     (b.Reading("Нет такого", "Целые"), "Нет свойства")):
                with self.assertRaisesRegex(ValueError, problem):
                    b.propose(m, V1, PEOPLE, PERSONS, (request,))
            with m.change():
                m.category("Неизвестный тип")
                m.prop("Новое поле", "Новое поле", "Неизвестный тип")
                m.assign(PEOPLE, "Новое поле")
                save_edition(m, "Черновик", V1, {"Новое поле": FOOD}, "Автор", "2026-04-01")
            with self.assertRaisesRegex(ValueError, "нужен поставщик.*Неизвестный тип"):
                b.propose(m, "Черновик", PEOPLE, PERSONS)

    def test_indirect_return_to_original_module_is_reported(self):
        with cafe() as m:
            b.add_countries(m)
            with m.change():
                m.prop("Ссылка на правила", "Ссылка на правила", "Правила питания")
                m.assign(b.COUNTRIES, "Ссылка на правила")
                save_edition(m, "Черновик", b.EXTENDED, {"Ссылка на правила": b.CLASSIFIERS},
                             "Автор", "2026-04-01")
            with self.assertRaisesRegex(ValueError, "по-прежнему требует.*Питание"):
                b.propose(m, "Черновик", PEOPLE, PERSONS, [b.Reading(b.RESIDENCE, b.COUNTRIES)])

    def test_changed_plan_and_failure_at_clean_installation(self):
        with cafe() as m:
            p = b.propose(m, V1, PEOPLE, PERSONS)
            with m.change():
                m.prop("Местное", "Местное", "Строки")
                m.assign(PEOPLE, "Местное")
            with self.assertRaisesRegex(ValueError, "Повторите расчёт"):
                b.apply(m, p, V2)
            # Обязательное описание корректно как свойство, но роль проекции пропала.
            with m.change():
                m.db.execute("DELETE FROM fact WHERE p=? AND ctx=? AND x=?",
                             ("Роль в проекции", KITCHEN.prop, "Заявки.Человек"))
            p = b.propose(m, V1, PEOPLE, PERSONS, b.HOTEL_NEEDS)
            before = list(m.db.iterdump())
            with self.assertRaisesRegex(ValueError, "роль"):
                b.apply(m, p, V2)
            self.assertEqual(list(m.db.iterdump()), before)
            self.assertFalse(m.fits(PERSONS, MODULES))


if __name__ == "__main__":
    unittest.main()
