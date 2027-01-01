"""Опыт 24. Состав обращения, зависимости вычислений и строки ведомости."""

import unittest

import _description_paths
import order_filters as filters
import projections
import stock_report as r
import stock_units as stock
from property_calls import PART, ROLE, add_calls, plan
from stock_report import BAG, DATES, FIRST, LAST, MOVES, PACK, REPORT
from storage import describe


class PropertyCalls(unittest.TestCase):
    def setUp(self):
        self.m, self.shapes = r.example()
        self.addCleanup(self.m.db.close)

    def test_keys_follow_the_account_then_product_and_kind(self):
        keys = {}
        for s in self.shapes:
            structure = describe(self.m, s.category)
            self.assertFalse(structure.referenced)
            self.assertEqual(len(structure.keys), 1)
            keys[tuple(s.when.values())] = {self.m.attr(a, "А.Имя") for a in structure.keys[0]}
            self.assertEqual(self.m.attr(s.prefix + "Позиция", "А.Тип"), "Позиции")
            self.assertFalse(self.m.rows("SELECT 1 FROM sqlite_master WHERE name=?", s.category))
        base = {"Счёт", "Склад", "Товар"}
        self.assertEqual(keys, {
            ("51",): {"Счёт", "Банковский счёт"},
            ("62",): {"Счёт", "Контрагент", "Расчётный документ"},
            (stock.ACCOUNT, "Чайник"): base,
            (stock.ACCOUNT, r.FLOUR): base | {"Фасовка"},
            (stock.ACCOUNT, stock.CABLE, stock.CUT): base | {"Вид", "Длина"},
            (stock.ACCOUNT, stock.CABLE, stock.PACKED): base | {"Вид", "Фасовка"}})

    def test_two_products_share_the_same_structure(self):
        m = stock.settings()
        self.addCleanup(m.db.close)
        projections.add_projections(m)
        add_calls(m)
        with m.change():
            m.register("Мука ржаная", "Номенклатура")
            m.include("Мука ржаная", "Фасованные")
        shapes = r.position_shapes(m)
        self.assertEqual(len(shapes), 7)
        self.assertEqual(len({s.category for s in shapes}), 6)
        self.assertEqual(len({s.category for s in shapes
                              if s.when.get("СА.Товар") in (r.FLOUR, "Мука ржаная")}), 1)
        r.calculations(m, shapes)
        self.assertTrue(m.fits("Мука ржаная", r.BY_PACKAGE))
        self.assertFalse(m.fits(stock.CABLE, r.BY_PACKAGE))
        self.assertFalse(m.fits("Чайник", r.BY_PACKAGE))

    def test_date_is_consumed_only_by_second_call(self):
        p = plan(self.m, "Расчёт остатка")
        self.assertEqual(set(p.inputs), {"О.Товар", "О.Склад", "О.Фасовка", "О.Дата"})
        self.assertEqual(list(p.calls), ["О.Позиция", "О.Остаток товара"])
        self.assertEqual(p.calls["О.Позиция"].context, {"М.Склад": "О.Склад", "М.Фасовка": "О.Фасовка"})
        self.assertEqual(p.calls["О.Остаток товара"].owner, "О.Позиция")
        self.assertEqual(p.calls["О.Остаток товара"].context, {None: "О.Дата"})

    def test_same_property_called_twice_before_difference(self):
        calls = plan(self.m, "Расчёт изменения").calls
        for result, date in [(FIRST, "Р.Начало"), (LAST, "Р.Конец")]:
            self.assertEqual(calls[result].prop, r.BALANCE)
            self.assertEqual(calls[result].context["Ср.Дата"], date)
            self.assertLess(list(calls).index(result), list(calls).index("Р.Изменение"))
        self.assertEqual(calls["Р.Изменение"].owner, LAST)
        self.assertEqual(calls["Р.Изменение"].context, {None: FIRST})

    def test_changing_the_binding_changes_the_result(self):
        r.repack(self.m)
        with self.m.change():
            self.m.db.execute("""UPDATE fact SET x='Р.Конец'
                                 WHERE ctx=? AND x='Р.Начало' AND p IN (?,?)""", (FIRST, ROLE, PART))
        row = r.calculate(self.m, end=DATES[1], pack=PACK)
        self.assertEqual((row[FIRST], row[LAST], row["Р.Изменение"]), (25, 25, 0))

    def test_missing_context_component(self):
        self.m.db.execute("DELETE FROM fact WHERE x='Р.Начало' AND ctx=? AND p=?", (FIRST, PART))
        with self.assertRaisesRegex(ValueError, "состав контекста"):
            plan(self.m, "Расчёт изменения")

    def test_component_without_context_role(self):
        with self.m.change():
            self.m.put("Р.Товар", PART, "Ср.Дата", FIRST)
        with self.assertRaisesRegex(ValueError, "Лишний компонент"):
            plan(self.m, "Расчёт изменения")

    def test_argument_from_another_description(self):
        with self.m.change():
            self.m.db.execute("""UPDATE fact SET x='Р.Товар' WHERE x='О.Дата' AND p=?""", (ROLE,))
        with self.assertRaisesRegex(ValueError, "Чужой аргумент"):
            plan(self.m, "Расчёт остатка")

    def test_wrong_type_for_date(self):
        with self.m.change():
            self.m.db.execute("UPDATE fact SET x='О.Фасовка' WHERE x='О.Дата' AND p=?", (ROLE,))
        with self.assertRaisesRegex(ValueError, "состав контекста"):
            plan(self.m, "Расчёт остатка")

    def test_cycle_through_result(self):
        with self.m.change():
            self.m.db.execute("UPDATE fact SET x='Р.Изменение' WHERE p=? AND ctx='Р.Изменение' AND x=?",
                              (ROLE, LAST))
        with self.assertRaisesRegex(ValueError, "Цикл вычислений"):
            plan(self.m, "Расчёт изменения")


class StockReport(unittest.TestCase):
    def setUp(self):
        self.m, _ = r.example()
        self.addCleanup(self.m.db.close)

    def test_reading_does_not_open_a_position(self):
        before = self.m.db.total_changes
        row = r.calculate(self.m, end=DATES[0], pack=PACK)
        self.assertEqual((row[FIRST], row[LAST], row[MOVES]), (0, 0, 0))
        self.assertEqual(self.m.db.total_changes, before)
        self.assertEqual(self.m.rows("SELECT Фасовка FROM Позиции"), [(BAG,)])
        self.assertEqual(r.report(self.m, end=DATES[0])[1], [(BAG, 1, 1)])

    def test_scalar_and_table_at_one_date(self):
        r.repack(self.m)
        self.assertEqual(r.balance_on(self.m, DATES[1], pack=PACK), 25)
        self.assertEqual(r.balance_on(self.m, DATES[1]), [(BAG, 0), (PACK, 25)])
        self.assertEqual(r.balance_on(self.m, DATES[0]), [(BAG, 1), (PACK, 0)])
        with self.assertRaisesRegex(ValueError, "Недопустимая фасовка"):
            r.balance_on(self.m, DATES[0], pack="Бухта 100 м")

    def test_full_and_partial_context(self):
        r.repack(self.m)
        rows = r.calculate(self.m, end=DATES[1])
        self.assertEqual(rows, [r.calculate(self.m, end=DATES[1], pack=p) for p in (BAG, PACK)])
        self.assertEqual([(x["Р.Фасовка"], x[FIRST], x[LAST], x["Р.Изменение"]) for x in rows],
                         [(BAG, 1, 0, -1), (PACK, 0, 25, 25)])
        self.assertEqual(self.m.attr("П2", "Пз.Открыта"), 1)

    def test_nonexistent_context_is_not_zero(self):
        for args in ({"pack": "Бухта 100 м"}, {"warehouse": "Другой"}, {"product": stock.CABLE},
                     {"start": DATES[3]}, {"end": "2026-06-30"}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                r.calculate(self.m, **args)

    def test_two_zeroes_and_nonzero_activity(self):
        r.repack(self.m)
        r.sell(self.m)
        row = r.calculate(self.m, pack=PACK)
        self.assertEqual((row[FIRST], row[LAST], row["Р.Изменение"], row[MOVES]), (0, 0, 0, 2))
        self.assertEqual(r.report(self.m), (("Фасовка", "Начальный остаток", "Конечный остаток"),
                                            [(BAG, 1, 0), (PACK, 0, 0)]))
        self.assertEqual(r.report(self.m, DATES[2], DATES[3])[1], [])

    def test_endpoints_against_the_ledger(self):
        r.repack(self.m)
        r.sell(self.m)
        for i, start in enumerate(DATES):
            for j, end in enumerate(DATES):
                if i > j:
                    continue
                for row in r.calculate(self.m, start, end):
                    expected, count = self.m.rows("""
                        SELECT coalesce(sum(Штук),0), count(*) FROM Движения JOIN Позиции ON Позиция=Номер
                        WHERE Фасовка=? AND Шаг>? AND Шаг<=?""", row["Р.Фасовка"], i, j)[0]
                    self.assertEqual((row["Р.Изменение"], row[MOVES]), (expected, count))

    def test_remove_condition_only(self):
        r.repack(self.m)
        r.sell(self.m)
        filters.replace(self.m, REPORT, [(1, FIRST, filters.GREATER, 0), (2, LAST, filters.GREATER, 0)])
        self.assertEqual(r.report(self.m)[1], [(BAG, 1, 0)])
        filters.replace(self.m, REPORT, [])
        self.assertEqual(r.report(self.m, DATES[2], DATES[3])[1], [(BAG, 0, 0), (PACK, 0, 0)])

    def test_display_is_independent_of_filter(self):
        r.repack(self.m)
        r.sell(self.m)
        with self.m.change():
            self.m.put(MOVES, r.DISPLAY, "Колонка", REPORT)
        columns, rows = r.report(self.m)
        self.assertEqual(columns[-1], "Число движений")
        self.assertEqual(rows, [(BAG, 1, 0, 1), (PACK, 0, 0, 2)])

    def test_source_belongs_to_report_only(self):
        m = self.m
        filters.replace(m, REPORT, [])
        self.assertEqual(r.report(m)[1], [(BAG, 1, 1), (PACK, 0, 0)])
        with m.change():
            m.db.execute("CREATE VIEW Открытые AS SELECT DISTINCT Товар, Фасовка FROM Позиции")
            projections.record(m, "Открытые", "Отк.", {"Товар": "Номенклатура", "Фасовка": "Фасовки"})
            m.put("Открытые", "Таблица", "Открытые", "У1")
            projections.projection(m, "Открытые фасовки", "Открытые", "Отк.Товар", "Отк.Фасовка")
            m.db.execute("UPDATE fact SET v='Открытые фасовки' WHERE x=? AND p=?", (REPORT, r.SOURCE))
        self.assertEqual(r.report(m)[1], [(BAG, 1, 1)])
        self.assertEqual(len(r.calculate(m)), 2)
        self.assertEqual(r.calculate(m, pack=PACK)[LAST], 0)


if __name__ == "__main__":
    unittest.main()
