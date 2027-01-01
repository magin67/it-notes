"""Опыт 64. Запуск — python check_module_delivery.py -v."""

from collections import Counter
from itertools import product
import unittest
from unittest.mock import patch

import _module_paths
import camp_lunch as camp
import kitchen_orders as k
import module_delivery as d
from lunch import ANNA, BORIS, VERA, TODAY, NAME, PEOPLE, HOTEL, KITCHEN, INCLUDED, recipients
from projections import project
from shared_people import FOOD, LODGING, PERSONS, SUPPLIER, owners
from storage import members


class Delivery(unittest.TestCase):
    def setUp(self):
        source = d.catalog()
        self.source = source.__enter__()
        self.addCleanup(source.__exit__, None, None, None)

    def test_four_installations_and_kitchen_documents(self):
        basic = {PERSONS, FOOD}
        expectations = {
            d.CAFE: (basic, d.REQUESTS, d.USUAL, {BORIS, VERA}),
            d.HOUSE: (basic | {LODGING}, d.STAYS, d.USUAL, {ANNA, BORIS, VERA}),
            d.SPA: (basic | {LODGING, k.MEDICINE}, d.STAYS, d.DIET, {ANNA, BORIS, VERA}),
            d.CHILDREN: (basic | {d.CAMP}, d.MEAL_DAYS, d.USUAL, {ANNA, BORIS, camp.GLEB}),
        }
        s = self.source
        original = owners(s, d.CATALOG)
        self.assertEqual(len(original), 58)
        for name, (modules, who, what, people) in expectations.items():
            spec = d.request(s, name, d.EXAMPLES[name])
            with self.subTest(name=name), d.build(s, spec) as (p, m):
                self.assertEqual(p.modules, tuple(sorted(modules)))
                self.assertEqual((p.who, p.what), (who, what))
                # В каталоге есть и люди, и заявки, и правила старой установки.
                for category in (PEOPLE, camp.SHIFTS, k.ORDERS, k.SHEETS, d.SPECS):
                    self.assertEqual(members(m, category), [])
                self.assertEqual(m.rows('SELECT * FROM "Заявки"'), [])
                for item, supplier in original.items():
                    self.assertEqual(m.fits(item, "Категории") or m.fits(item, "Свойства")
                                     or m.fits(item, "Атрибуты"), supplier in modules, item)
                self.assertEqual(m.fits(k.MATCH, "Свойства"), name == d.SPA)
                self.assertEqual(m.fits(camp.DAILY, "Проекции"), name == d.CHILDREN)
                tables = {x for x, in m.rows("SELECT name FROM sqlite_schema")}
                self.assertEqual(HOTEL.table in tables, LODGING in modules)
                self.assertEqual(camp.CALENDAR in tables, d.CAMP in modules)

                d.sample(m)
                expected = dict.fromkeys(people, k.FIRST)
                if name == d.SPA:
                    expected[BORIS] = k.SECOND
                doc = k.prepare(m, TODAY)
                self.assertEqual(k.values(m, doc, k.MENU), expected)
                self.assertEqual(m.read(doc, k.NEED, k.SOUP), len(people))
                self.assertEqual(m.read(doc, k.NEED, k.BAKE), int(name == d.SPA))
                self.assertEqual(m.rows("PRAGMA foreign_key_check"), [])
        self.assertEqual(owners(s, d.CATALOG), original)

    def test_two_calendars_one_set_of_modules(self):
        s = self.source
        spec = d.request(s, "Заезд", {d.BASIS: d.SHIFTS, d.CHOICE: d.REGULAR})
        options = d.plans(s, spec)
        self.assertEqual({p.who for p in options}, {d.ALL_DAYS, d.MEAL_DAYS})
        self.assertEqual(len({p.modules for p in options}), 1)
        with patch.object(d, "assemble") as install, self.assertRaisesRegex(ValueError, "Уточните"):
            with d.build(s, spec):
                self.fail("Рано устанавливать")
        install.assert_not_called()
        people = {}
        for answer in (d.YES, d.NO):
            spec = d.request(s, answer, d.EXAMPLES[d.CHILDREN] | {d.ARRIVAL: answer})
            with d.build(s, spec) as (p, m):
                d.sample(m)
                self.assertEqual(set(project(m, camp.ON_DAY, TODAY)), {camp.S1, camp.S2})
                self.assertEqual(set(project(m, KITCHEN.prop, TODAY)), {BORIS, camp.GLEB})
                people[p.who] = set(recipients(m, TODAY, INCLUDED))
        self.assertEqual(people[d.MEAL_DAYS], {ANNA, BORIS, camp.GLEB})
        self.assertEqual(people[d.ALL_DAYS], people[d.MEAL_DAYS] | {VERA})

    def test_method_and_module_reasons(self):
        s = self.source
        a = d.request(s, "Без вывески", d.EXAMPLES[d.SPA])
        b = d.request(s, d.CAFE, dict(reversed(list(d.EXAMPLES[d.SPA].items()))))
        p = d.choose(s, a)
        self.assertEqual(d.choose(s, b), p)
        self.assertIn((d.STAYS, HOTEL.prop, LODGING), p.inputs)
        self.assertIn((d.DIET, k.ACTIVE, k.MEDICINE), p.inputs)
        self.assertIn((FOOD, "Заявки.Человек", PEOPLE, PERSONS), p.edges)
        self.assertIn((LODGING, "Проживания.Человек", PEOPLE, PERSONS), p.edges)
        self.assertNotIn(PERSONS, {module for _, _, module in p.inputs})

    def test_eight_pairs_really_run(self):
        s = self.source
        lists = [({d.BASIS: d.NONE}, {BORIS, VERA}),
                 ({d.BASIS: d.RESIDENTS}, {ANNA, BORIS, VERA}),
                 ({d.BASIS: d.SHIFTS, d.ARRIVAL: d.YES}, {ANNA, BORIS, VERA, camp.GLEB}),
                 ({d.BASIS: d.SHIFTS, d.ARRIVAL: d.NO}, {ANNA, BORIS, camp.GLEB})]
        seen = set()
        for (answers, people), choice in product(lists, (d.REGULAR, d.PRESCRIBED)):
            spec = d.request(s, str(len(seen)), answers | {d.CHOICE: choice})
            with d.build(s, spec) as (p, m):
                seen.add(p)
                d.sample(m)
                expected = dict.fromkeys(people, k.FIRST)
                if choice == d.PRESCRIBED:
                    expected[BORIS] = k.SECOND
                self.assertEqual(k.demand(m, TODAY)[0], expected)
        self.assertEqual(len(seen), 8)
        self.assertEqual(seen, set(d.plans(s, d.request(s, "Все способы", {}))))

    def test_medicine_in_camp_without_hotel(self):
        s = self.source
        spec = d.request(s, "Пятая сборка", d.EXAMPLES[d.CHILDREN] | {d.CHOICE: d.PRESCRIBED})
        with d.build(s, spec) as (p, m):
            self.assertEqual(set(p.modules), {PERSONS, FOOD, d.CAMP, k.MEDICINE})
            d.sample(m)
            self.assertEqual(m.attr(camp.GLEB, NAME), "Глеб")
            self.assertEqual(k.demand(m, TODAY)[0],
                             {ANNA: k.FIRST, BORIS: k.SECOND, camp.GLEB: k.FIRST})
            k.prescribe(m, BORIS, TODAY, k.A)
            self.assertEqual(k.demand(m, TODAY)[0][BORIS], k.FIRST)

    def test_unavailable_modules_and_no_silent_fallback(self):
        s = self.source
        for name, forbidden, reason in [(d.SPA, k.MEDICINE, "Назначение на обед.*Медицина"),
                                        (d.CAFE, PERSONS, "Питание.*Лица"),
                                        (d.HOUSE, LODGING, "Проживают.*Гостиница")]:
            spec = d.request(s, name, d.EXAMPLES[name], exclude=[forbidden])
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, reason):
                d.choose(s, spec)
        spec = d.request(s, "Без выбора меню", {d.BASIS: d.RESIDENTS}, exclude=[k.MEDICINE])
        self.assertEqual(d.choose(s, spec).what, d.USUAL)

    def test_missing_supplier_does_not_mean_empty_result(self):
        s = self.source
        spec = d.request(s, "Без поставщика", d.EXAMPLES[d.SPA])
        with s.change():
            s.db.execute("DELETE FROM fact WHERE x=? AND p=? AND ctx=?",
                         (k.ACTIVE, SUPPLIER, d.CATALOG))
        with self.assertRaisesRegex(ValueError, "нет поставщика.*Назначение на обед"):
            d.choose(s, spec)
        cafe = d.request(s, d.CAFE, d.EXAMPLES[d.CAFE])
        self.assertEqual(set(d.choose(s, cafe).modules), {FOOD, PERSONS})

    def test_reject_unknown_or_mistyped_conditions(self):
        s = self.source
        for wrong in ({"Автор": d.NONE}, {d.BASIS: d.REGULAR}):
            with self.assertRaises(ValueError):
                d.request(s, "Ошибка", wrong)
            self.assertEqual(members(s, d.SPECS), [])

    def test_all_36_sets_of_conditions(self):
        # Независимая таблица из восьми полных решений. None в задании — вопрос открыт.
        who = [(d.NONE, None, d.REQUESTS), (d.RESIDENTS, None, d.STAYS),
               (d.SHIFTS, d.YES, d.ALL_DAYS), (d.SHIFTS, d.NO, d.MEAL_DAYS)]
        what = [(d.REGULAR, d.USUAL), (d.PRESCRIBED, d.DIET)]
        answers = [(None, d.NONE, d.RESIDENTS, d.SHIFTS), (None, d.YES, d.NO),
                   (None, d.REGULAR, d.PRESCRIBED)]
        counts = Counter()
        for i, asked in enumerate(product(*answers)):
            expected = {(a, b) for basis, arrival, a in who for choice, b in what
                        if all(x is None or x == y
                               for x, y in zip(asked, (basis, arrival, choice)))}
            spec = d.request(self.source, str(i), {q: x for q, x in zip(
                (d.BASIS, d.ARRIVAL, d.CHOICE), asked) if x is not None})
            if expected:
                options = d.plans(self.source, spec)
                self.assertCountEqual([(p.who, p.what) for p in options], expected)
            else:
                with self.assertRaisesRegex(ValueError, "Нет способа"):
                    d.plans(self.source, spec)
            counts[len(expected)] += 1
        self.assertEqual(counts, {0: 12, 1: 12, 2: 8, 4: 3, 8: 1})


if __name__ == "__main__":
    unittest.main()
