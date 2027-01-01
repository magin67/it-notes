"""Опыт 23. Контекст отбора, состав групп и два направления поиска по перечню."""

import itertools
import json
import sqlite3
import unittest

import _description_paths
from order_filters import (ANY, FILTER, GREATER, INTERVAL, LINKED, LIST, SUBSET,
                           VARIANT, add_discount, candidates, conditions, delivery,
                           encode, exact_discount, example, replace, select)
from projections import plan
from storage import describe


COUNT = (1, "Количество", GREATER, 7)
HOUSE = (2, "Дом", LIST, [7])


class OrderFilters(unittest.TestCase):
    def model(self, installation="У1", second=8):
        m = example(installation, second)
        self.addCleanup(m.db.close)
        return m

    def test_description_and_incomplete_context(self):
        m = self.model()
        self.assertTrue(plan(m, FILTER).single)
        self.assertEqual(m.attr(FILTER, "С.Тип"), "Селекторы")
        self.assertEqual(set(describe(m, "Условия отбора").keys[0]),
                         {"Усл.Владелец", "Усл.Группа", "Усл.Показатель"})
        replace(m, VARIANT, [COUNT, (1, "Дом", LIST, [12, 7, 12]), HOUSE])
        self.assertEqual(len(conditions(m, VARIANT)), 3)
        self.assertEqual(len(conditions(m, VARIANT, group=1)), 2)
        self.assertEqual(len(conditions(m, VARIANT, prop="Дом")), 2)
        self.assertEqual(conditions(m, VARIANT, group=1, prop="Дом"),
                         [{"Сел.Вид": LIST, "Сел.Аргумент": "[7,12]"}])
        self.assertEqual(conditions(m, VARIANT, group=2, prop="Количество"), [])

    def test_independent_condition_or_shared_source(self):
        for u in ("У1", "У2"):
            with self.subTest(u=u):
                m = self.model(u)
                replace(m, SUBSET, [COUNT])
                replace(m, VARIANT, [COUNT])
                self.assertEqual(conditions(m, LINKED, u), [])
                one = {7: {"Заказов": 1, "Количество": 8}}
                self.assertEqual(delivery(m, VARIANT, u), one)
                self.assertEqual(delivery(m, LINKED, u), one)
                replace(m, SUBSET, [(1, "Количество", GREATER, 8)])
                self.assertEqual(delivery(m, LINKED, u), {})
                self.assertEqual(delivery(m, VARIANT, u), one)
                replace(m, SUBSET, [(1, "Количество", GREATER, 6)])
                self.assertEqual(delivery(m, LINKED, u)[7]["Количество"], 15)
                self.assertEqual(delivery(m, VARIANT, u), one)

    def test_local_filter_can_only_narrow_source(self):
        m = self.model()
        replace(m, SUBSET, [COUNT])
        replace(m, LINKED, [(1, "Товар", LIST, ["Т1"])])
        self.assertEqual(select(m, LINKED), {})
        replace(m, LINKED, [])
        self.assertEqual(select(m, LINKED), {"З2": ()})

    def test_move_one_condition_to_another_group(self):
        for u, owner in itertools.product(("У1", "У2"), (SUBSET, VARIANT)):
            with self.subTest(u=u, owner=owner):
                m = self.model(u)
                replace(m, owner, [COUNT, (1, "Дом", LIST, [12])])
                self.assertEqual(select(m, owner, u), {})
                replace(m, owner, [COUNT, (2, "Дом", LIST, [12])])
                self.assertEqual(select(m, owner, u), {"З2": (1,)})
                replace(m, owner, [COUNT, (1, "Дом", LIST, [7])])
                self.assertEqual(select(m, owner, u), {"З2": (1,)})
                replace(m, owner, [COUNT, HOUSE])
                self.assertEqual(select(m, owner, u), {"З1": (2,), "З2": (1, 2)})
                variant = LINKED if owner == SUBSET else VARIANT
                self.assertEqual(delivery(m, variant, u), {7: {"Заказов": 2, "Количество": 15}})

    def test_no_mixing_conditions_from_different_groups(self):
        m = self.model()
        replace(m, VARIANT, [COUNT, (1, "Дом", LIST, [12]), HOUSE, (2, "Количество", GREATER, 8)])
        self.assertEqual(select(m, VARIANT), {})
        replace(m, VARIANT, [COUNT, (1, "Дом", LIST, [7, 12]), HOUSE, (2, "Количество", LIST, [7])])
        self.assertEqual(select(m, VARIANT), {"З1": (2,), "З2": (1,)})

    def test_no_filter_universe_empty_and_singleton(self):
        m = self.model()
        for rows, expected in [([], ["З1", "З2"]), ([(1, "Товар", ANY, None)], ["З1", "З2"]),
                               ([(1, "Товар", LIST, [])], []), ([(1, "Товар", LIST, ["Т2"])], ["З2"])]:
            replace(m, VARIANT, rows)
            self.assertEqual(sorted(select(m, VARIANT)), expected)
            self.assertEqual(len(conditions(m, VARIANT)), len(rows))

    def test_universe_and_all_products_checked_today(self):
        m = self.model()
        today = [x for (x,) in m.rows("SELECT Ссылка FROM Товары")]
        replace(m, SUBSET, [(1, "Товар", LIST, today)])
        replace(m, VARIANT, [(1, "Товар", ANY, None)])
        self.assertEqual(select(m, SUBSET), select(m, VARIANT))
        # Дополняем и описание ссылок, и каталог рабочей копии. В З2 меняем товар.
        with m.change():
            m.register("Т4", "Товары")
            m.db.execute("INSERT INTO Товары (Ссылка) VALUES ('Т4')")
            m.db.execute("UPDATE остальные SET v='Т4' WHERE x='З2' AND p='Товар'")
        self.assertEqual(sorted(select(m, SUBSET)), ["З1"])
        self.assertEqual(sorted(select(m, VARIANT)), ["З1", "З2"])

    def test_same_boundary_for_different_properties(self):
        m = self.model()
        replace(m, VARIANT, [COUNT])
        self.assertEqual(list(select(m, VARIANT)), ["З2"])
        replace(m, VARIANT, [(1, "Дом", GREATER, 7)])
        self.assertEqual(select(m, VARIANT), {})

    def test_no_deduplication_by_quantity(self):
        m = self.model(second=7)
        replace(m, VARIANT, [HOUSE, (1, "Количество", LIST, [7])])
        self.assertEqual(delivery(m, VARIANT), {7: {"Заказов": 2, "Количество": 14}})

    def test_duplicate_rejected_and_old_filter_survives(self):
        m = self.model()
        replace(m, VARIANT, [HOUSE])
        with self.assertRaises(sqlite3.IntegrityError):
            replace(m, VARIANT, [COUNT, (1, "Количество", GREATER, 8)])
        self.assertEqual(select(m, VARIANT), {"З1": (2,), "З2": (2,)})

    def test_open_interval(self):
        for second in (7, 8, 11, 12):
            m = self.model(second=second)
            replace(m, VARIANT, [(1, "Количество", INTERVAL, (7, 12))])
            self.assertEqual(list(select(m, VARIANT)), ["З2"] if second in (8, 11) else [])

    def test_invalid_condition(self):
        m = self.model()
        for row in [(0, "Дом", LIST, [7]), (1, "Количество", GREATER, 0.5),
                    (1, "Количество", LIST, [True]), (1, "Товар", GREATER, 7),
                    (1, "Товар", LIST, ["З1"]), (1, "Дом", INTERVAL, [9, 7]),
                    (1, "Дом", LIST, 7), (1, "Дом", ANY, 7)]:
            with self.subTest(row=row), self.assertRaises(ValueError):
                replace(m, VARIANT, [row])

    def test_missing_quantity_is_not_zero(self):
        m = self.model()
        replace(m, VARIANT, [COUNT])
        m.db.execute("DELETE FROM [Целые по заказам] WHERE Владелец='З1' AND Свойство='Количество'")
        with self.assertRaisesRegex(ValueError, "Не заполнено Количество"):
            select(m, VARIANT)


class ProductSets(unittest.TestCase):
    def setUp(self):
        self.m = example()
        self.addCleanup(self.m.db.close)

    def test_canonical_encoding(self):
        codes = set()
        for length in range(6):
            for seq in itertools.product((1, 2, 3, 4), repeat=length):
                code = encode(self.m, "Целые", LIST, seq)
                self.assertEqual(json.loads(code), sorted(set(seq)))
                codes.add(code)
        self.assertEqual(len(codes), 16)

    def test_set_as_key_and_item_as_query(self):
        first = add_discount(self.m, ["Т2", "Т1"], 5)
        second = add_discount(self.m, ["Т2", "Т3"], 7)
        with self.assertRaises(sqlite3.IntegrityError):
            add_discount(self.m, ["Т2", "Т1", "Т1"], 9)
        self.assertEqual(exact_discount(self.m, ["Т1", "Т2", "Т2"]), 5)
        self.assertIsNone(exact_discount(self.m, ["Т2"]))
        self.assertEqual(candidates(self.m, "Т2"), [(first, 5), (second, 7)])

    def test_reverse_index_follows_changes(self):
        m = self.m
        n = add_discount(m, [], 0)
        self.assertEqual(exact_discount(m, []), 0)
        self.assertEqual(candidates(m, "Т2"), [])
        for products in (["Т1", "Т2"], ["Т2", "Т3"], []):
            arg = encode(m, "Товары", LIST, products)
            m.db.execute("UPDATE Скидки SET Аргумент=? WHERE Номер=?", (arg, n))
            for product in ("Т1", "Т2", "Т3"):
                self.assertEqual(candidates(m, product), [(n, 0)] if product in products else [])
        add_discount(m, ["Т2"], 5)
        m.db.execute("DELETE FROM Скидки")
        self.assertEqual(candidates(m, "Т2"), [])

    def test_direct_sql_cannot_bypass_set_validation(self):
        m = self.m
        n = add_discount(m, ["Т1"], 5)
        for arg in ('["Т2","Т1"]', '["Т1","Т1"]', '["З1"]', '"Т1"'):
            with self.subTest(arg=arg), self.assertRaises(sqlite3.IntegrityError):
                m.db.execute("UPDATE Скидки SET Аргумент=? WHERE Номер=?", (arg, n))
            self.assertEqual(candidates(m, "Т1"), [(n, 5)])


if __name__ == "__main__":
    unittest.main()
