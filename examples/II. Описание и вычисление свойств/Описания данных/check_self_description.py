"""Опыт 19. Что задано до первого чтения и что можно добавить записями."""

import itertools
import sqlite3
import unittest

import _description_paths
from self_description import Model, add_orders, add_reports, orders, report


class SelfDescription(unittest.TestCase):
    def setUp(self):
        self.m = Model()
        self.addCleanup(self.m.db.close)

    def test_initial_descriptions(self):
        m = self.m
        self.assertTrue(m.fits("Категории", "Категории"))
        self.assertEqual(m.attr("А.Тип", "А.Тип"), "Категории")
        self.assertEqual(m.attr("С.Тип", "А.Тип"), "Категории")
        self.assertEqual(m.attr("С.Тип", "А.Категория"), "Свойства")
        self.assertEqual(m.attr("А.Тип", "А.Категория"), "Атрибуты")
        self.assertEqual(m.rows("SELECT * FROM fact"), [])
        self.assertEqual(m.rows("SELECT * FROM assignment"), [])

    def test_missing_type_of_type(self):
        m = self.m
        with self.assertRaisesRegex(ValueError, "Отсутствует атрибут А.Тип у А.Тип"):
            with m.change():
                m.db.execute("DELETE FROM field WHERE x='А.Тип' AND a='А.Тип'")
        self.assertEqual(m.attr("А.Тип", "А.Тип"), "Категории")

    def test_invalid_initial_contract(self):
        m = self.m
        for a in ("А.Категория", "А.Тип", "С.Тип"):
            with self.subTest(attribute=a):
                with self.assertRaisesRegex(ValueError, "исходное описание"):
                    with m.change():
                        m.db.execute("UPDATE field SET v='Строки' WHERE x=? AND a='А.Тип'", (a,))
                m.validate()

    def test_caption_is_not_an_id(self):
        m = self.m
        with m.change():
            m.db.execute("UPDATE field SET v='Тип ответа' WHERE x='С.Тип' AND a='А.Имя'")
        add_orders(m)
        add_reports(m)
        self.assertEqual(report(m, "Доставка", orders(m))[7]["Количество"], 14)
        self.assertEqual(report(m, "Комплектация", orders(m))[7]["Заказов"], 2)
        self.assertEqual(m.attr("С.Тип", "А.Имя"), "Тип ответа")
        self.assertEqual(m.attr("Количество", "С.Тип"), "Целые")

    def test_new_attribute_applies_to_existing_orders(self):
        m = self.m
        add_orders(m)

        def add_attribute():
            m.register("З.Код", "Атрибуты")
            m.describe("З.Код", "Заказы", "Код получения", "Строки")
            m.field("З1", "З.Код", "007")

        with self.assertRaisesRegex(ValueError, "Отсутствует атрибут З.Код у З2"):
            with m.change():
                add_attribute()
        with m.change():
            add_attribute()
            m.field("З2", "З.Код", "009")
        self.assertEqual(m.attr("З1", "З.Код"), "007")

    def test_report_extension_preserves_schema_and_data(self):
        m = self.m
        schema = m.rows("SELECT type, name, sql FROM sqlite_master ORDER BY type, name")
        add_orders(m)
        data = m.rows("SELECT * FROM fact ORDER BY x, p")
        add_reports(m)
        self.assertEqual(m.rows("SELECT type, name, sql FROM sqlite_master ORDER BY type, name"), schema)
        self.assertEqual(m.rows("SELECT * FROM fact WHERE p IN ('Дом','Количество') ORDER BY x, p"), data)
        self.assertEqual(m.read("З1", "Количество"), 7)
        self.assertEqual(m.read("Количество", "Роль", "Доставка"), "Сумма")
        self.assertEqual(m.read("Количество", "Роль", "Комплектация"), "Группа")

    def test_existing_values_after_change_of_type(self):
        m = self.m
        add_orders(m)
        with self.assertRaisesRegex(ValueError, "не соответствует типу Количество"):
            with m.change():
                m.db.execute("UPDATE field SET v='Строки' WHERE x='Количество' AND a='С.Тип'")
        self.assertEqual(m.attr("Количество", "С.Тип"), "Целые")
        self.assertEqual(m.read("З1", "Количество"), 7)

    def test_distinct_errors_and_no_value(self):
        m = self.m
        add_orders(m)
        add_reports(m)
        self.assertIsNone(m.read("Дом", "Роль", "Комплектация"))
        self.assertIsNone(m.read("Роль", "Роль", "Доставка"))
        with self.assertRaisesRegex(ValueError, "неприменимо"):
            m.read("З1", "Роль", "Доставка")
        with self.assertRaisesRegex(ValueError, "Недопустимый контекст"):
            m.read("Количество", "Роль", "З1")
        with self.assertRaisesRegex(ValueError, "не соответствует типу Роль"):
            with m.change():
                m.put("Дом", "Роль", "З2", "Комплектация")

    def test_one_fact_despite_two_reasons(self):
        m = self.m
        add_orders(m)
        bad = m.rows("""SELECT count(*), sum(f.v), sum(DISTINCT f.v)
                        FROM fact f JOIN reason r USING (x, p)
                        WHERE f.p='Количество' AND f.ctx='()'""")
        self.assertEqual(bad, [(3, 21, 7)])
        with self.assertRaises(sqlite3.IntegrityError):
            with m.change():
                m.put("З1", "Количество", 8)
        with m.change():
            m.db.execute("DELETE FROM extra WHERE x='З1' AND c='Срочные'")
        self.assertEqual(m.read("З1", "Количество"), 7)
        with self.assertRaisesRegex(ValueError, "неприменимо"):
            with m.change():
                m.db.execute("DELETE FROM extra WHERE x='З1' AND c='Оплаченные'")
        self.assertEqual(m.read("З1", "Количество"), 7)

    def test_conflicting_contexts_even_before_entry(self):
        m = self.m
        add_orders(m)
        add_reports(m)
        with m.change():
            m.db.execute("DELETE FROM fact WHERE x='З1' AND p='Количество'")
        with self.assertRaisesRegex(ValueError, "разные описания контекста"):
            with m.change():
                m.db.execute("UPDATE assignment SET ctx_type='Отчёты' WHERE c='Срочные'")
        self.assertIsNone(m.read("З1", "Количество"))

    def test_lists_and_totals(self):
        m = self.m
        add_orders(m)
        add_reports(m)
        subsets = [("Срочные",), ("Оплаченные",), ("Срочные", "Оплаченные")]
        for first, second, y in itertools.product(subsets, subsets, (0, 7, 8)):
            with self.subTest(first=first, second=second, quantity=y):
                with m.change():
                    m.db.execute("DELETE FROM extra WHERE x IN ('З1','З2')")
                    for x, categories in (("З1", first), ("З2", second)):
                        for c in categories:
                            m.include(x, c)
                    m.db.execute("UPDATE fact SET v=? WHERE x='З2' AND p='Количество'", (y,))
                self.assertEqual(report(m, "Доставка", orders(m)), {7: {"Заказов": 2, "Количество": 7 + y}})
                counts = {7: {"Заказов": 2}} if y == 7 else {7: {"Заказов": 1}, y: {"Заказов": 1}}
                self.assertEqual(report(m, "Комплектация", orders(m)), counts)

    def test_another_report_by_data_only(self):
        m = self.m
        add_orders(m)
        add_reports(m)
        with m.change():
            m.register("Заказы по домам", "Отчёты")
            m.put("Дом", "Роль", "Группа", "Заказы по домам")
        self.assertEqual(report(m, "Заказы по домам", orders(m)), {7: {"Заказов": 2}})

    def test_remove_reports_keep_properties(self):
        m = self.m
        add_orders(m)
        add_reports(m)
        with m.change():
            m.db.execute("DELETE FROM fact WHERE p='Роль'")
            m.db.execute("DELETE FROM ref WHERE issuer='Отчёты'")
        self.assertEqual(m.attr("Количество", "С.Имя"), "Количество к выдаче")
        self.assertEqual(m.attr("Количество", "С.Тип"), "Целые")
        self.assertEqual(m.read("З1", "Количество"), 7)

    def test_correct_types_impossible_report(self):
        m = self.m
        add_orders(m)
        add_reports(m)
        with m.change():
            m.db.execute("""UPDATE fact SET v=CASE x WHEN 'Дом' THEN 'Сумма' ELSE 'Группа' END
                            WHERE p='Роль' AND ctx='Доставка'""")
        self.assertEqual(report(m, "Доставка", orders(m), check_sums=False), {7: {"Заказов": 2, "Дом": 14}})
        with self.assertRaisesRegex(ValueError, "нельзя суммировать"):
            report(m, "Доставка", orders(m))


if __name__ == "__main__":
    unittest.main()
