"""Проверки оборотной ведомости. Запуск из этой папки — python -B check_turnover.py."""

from contextlib import ExitStack
from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import _table_paths
from stock_report import STORE, PACK
from turnover import DESCRIPTION, options, run
from turnover_data import source, template, catalog
from turnover_forms import create_formation, period_dates, values
from turnover_model import install, keys
from turnover_query import calculate
from turnover_text import totals, table
from warehouse import prepare, ARRIVE, SPLIT, SELL, FIX


def cli(*args):
    return run(options().parse_args(args))


def description():
    return json.loads(DESCRIPTION.read_text(encoding="utf-8"))


def report(spec=None, *, start=None, end=None, detail=None, known=None, flour=False):
    with template() as m, source(m, known=known, flour=flour) as db:
        items, _, dates = catalog(db)
        name = install(m, spec or description(), items)
        ref = create_formation(m, "Ф1", name, STORE, items.keys(), start or dates[0], end or dates[1])
        result = calculate(m, db, ref, detail)
        return result, table(m, name, result)


def total(r, item=None, month=None):
    return totals(r, [i for i, row in enumerate(r.rows)
                      if (not item or row[r.item] == item) and (not month or row[r.month] == month)])


class Formations(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.m = stack.enter_context(template())
        self.db = stack.enter_context(source(self.m))
        items, _, dates = catalog(self.db)
        self.report = install(self.m, description(), items)
        create_formation(self.m, "Ф1", self.report, STORE, ["Т2", "Т1", "Т1"], *dates)

    def test_keys_by_reference(self):
        m = self.m
        changes = m.db.total_changes
        self.assertTrue(m.fits("Ф1", "Формирования отчётов"))
        self.assertEqual(m.read("Ф1", "Отчёт"), self.report)
        self.assertEqual(tuple(map(str, period_dates(m, "Ф1"))), ("2027-01-01", "2027-03-31"))
        self.assertEqual(values(m, "Ф1", "Выбранный склад"), ["Основной"])
        self.assertEqual(values(m, "Ф1", "Выбранные товары"), ["Т1", "Т2"])
        self.assertEqual(values(m, "Ф1", "Месяцы периода"), ["2027-01", "2027-02", "2027-03"])
        self.assertCountEqual(keys(m, "Ф1"), [
            {"ОВ.Склад": STORE, "ОВ.Товар": item, "ОВ.Месяц": month}
            for item in ("Т1", "Т2") for month in ("2027-01", "2027-02", "2027-03")])
        self.assertEqual(m.db.total_changes, changes)

    def test_shared_months(self):
        m = self.m
        whole = keys(m, "Ф1")
        create_formation(m, "Ф2", self.report, STORE, ["Т1"], "2027-01-06", "2027-02-01")
        create_formation(m, "Ф3", self.report, STORE, ["Т2"], "2027-01-06", "2027-02-01")
        self.assertEqual(m.read("Ф2", "Период"), m.read("Ф3", "Период"))
        self.assertEqual(len(keys(m, "Ф2")), 2)
        self.assertEqual(total(calculate(m, self.db, "Ф2")), (80, 20, 0, 100))
        self.assertEqual(total(calculate(m, self.db, "Ф3")), (200, 40, 40, 200))
        self.assertEqual(keys(m, "Ф1"), whole)
        self.assertEqual(total(calculate(m, self.db, "Ф1")), (300, 70, 90, 280))

    def test_read_selection_from_model_again(self):
        m = self.m
        create_formation(m, "Ф2", self.report, STORE, ["Т2"], "2027-02-01", "2027-02-28")
        with m.change():
            m.db.execute("DELETE FROM fact WHERE x='Ф1' AND p='Товар выбран' AND ctx='Т2'")
        self.assertEqual(len(keys(m, "Ф1")), 3)
        self.assertEqual(total(calculate(m, self.db, "Ф1")), (100, 30, 20, 110))
        with m.change():
            m.db.execute("UPDATE fact SET v=? WHERE x='Ф1' AND p='Период'", (m.read("Ф2", "Период"),))
        self.assertEqual(keys(m, "Ф1"), [{"ОВ.Склад": STORE, "ОВ.Товар": "Т1", "ОВ.Месяц": "2027-02"}])
        self.assertEqual(total(calculate(m, self.db, "Ф1")), (80, 20, 0, 100))
        self.assertEqual(total(calculate(m, self.db, "Ф2")), (200, 0, 20, 180))

    def test_invalid_formation(self):
        with self.assertRaisesRegex(ValueError, "Неизвестное формирование"):
            keys(self.m, self.report)
        with self.assertRaisesRegex(ValueError, "Недопустимый товар"):
            create_formation(self.m, "Ф2", self.report, STORE, ["Т1", "Т3"], "2027-04-01", "2027-04-30")
        self.assertFalse(self.m.fits("Ф2", "Формирования отчётов"))
        self.assertFalse(self.m.fits("2027-04", "Месяцы ведомости"))
        with self.m.change():
            self.m.db.execute("DELETE FROM fact WHERE x='Ф1' AND p='Выбранный склад'")
        with self.assertRaisesRegex(ValueError, "Выбранный склад"):
            keys(self.m, "Ф1")

    def test_variable_names_come_from_the_model(self):
        spec = description()
        spec["Источники"]["Место"] = spec["Источники"].pop("Склад")
        for _, _, context in spec["Обращения"].values():
            if "Склад" in context:
                context["Склад"] = "Место"
        with template() as m:
            items, _, dates = catalog(self.db)
            name = install(m, spec, items)
            create_formation(m, "Ф1", name, STORE, ["Т1"], *dates)
            self.assertEqual(keys(m, "Ф1")[0],
                             {"ОВ.Место": STORE, "ОВ.Товар": "Т1", "ОВ.Месяц": "2027-01"})
            self.assertEqual(total(calculate(m, self.db, "Ф1")), (100, 30, 20, 110))

    def test_saved_model_without_json_or_journal(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "Формирования.sqlite"
            first = cli("--keys", "--save-model", str(path), "--formation", "Опыт")
            self.assertIn("ключей расчёта 6", first)
            before = path.read_bytes()
            with patch("turnover.settings", side_effect=AssertionError), \
                    patch("turnover.source", side_effect=AssertionError):
                self.assertEqual(cli("--keys-from", str(path), "--formation", "Опыт"), first)
                with self.assertRaisesRegex(ValueError, "Неизвестное формирование"):
                    cli("--keys-from", str(path), "--formation", "Ф1")
            self.assertEqual(before, path.read_bytes())


class Turnover(unittest.TestCase):
    def test_months_and_quarter(self):
        r, text = report(detail="Приход")
        self.assertEqual((len(r.rows), r.requests), (6, 20))
        self.assertEqual(total(r), (300, 70, 90, 280))
        self.assertEqual(total(r, "Т1"), (100, 30, 20, 110))
        self.assertEqual(total(r, "Т2"), (200, 40, 70, 170))
        self.assertEqual([total(r, month=f"2027-0{i}") for i in (1, 2, 3)],
                         [(300, 40, 60, 280), (280, 20, 20, 280), (280, 10, 10, 280)])
        self.assertEqual([(d[2], d[3], d[-1]) for d in r.details],
                         [("Д4", 1, 40), ("Д6", 1, 20), ("Д8", 1, 10)])
        self.assertIn("2027 · I кв.", text)
        self.assertIn("300 70 90 280", text)

    def test_direct_journal(self):
        # Независимая проверка по знаку допустима в опыте без исправлений.
        with template() as m, source(m) as db:
            items, _, dates = catalog(db)
            name = install(m, description(), items)
            ref = create_formation(m, "Ф1", name, STORE, items.keys(), *dates)
            r = calculate(m, db, ref)
            for item in (*items, None):
                expected = db.rows("""
                    SELECT sum(CASE WHEN д.Дата<'2027-01-01' THEN ж.Штук ELSE 0 END),
                           sum(CASE WHEN д.Дата>='2027-01-01' AND ж.Штук>0 THEN ж.Штук ELSE 0 END),
                           sum(CASE WHEN д.Дата>='2027-01-01' AND ж.Штук<0 THEN -ж.Штук ELSE 0 END),
                           sum(ж.Штук)
                    FROM Движения ж JOIN Документы д USING(Регистрация)
                    JOIN Позиции п ON п.Номер=ж.Позиция
                    WHERE (? IS NULL OR п.Товар=?) AND д.Дата<='2027-03-31'
                """, item, item)[0]
                self.assertEqual(total(r, item), expected)

    def test_adjacent_days_and_empty_month(self):
        r, _ = report(start="2027-01-31", end="2027-02-01")
        self.assertEqual(total(r), (320, 20, 40, 300))
        r, text = report(start="2027-04-01", end="2027-04-30")
        self.assertEqual(total(r), (280, 0, 0, 280))
        self.assertIn("Апрель", text)
        self.assertEqual(len(r.rows), 2)

    def test_empty_snapshot(self):
        r, _ = report(known=0)
        self.assertEqual(total(r), (0, 0, 0, 0))
        self.assertEqual(len(r.rows), 6)

    def test_multi_year_combined_key(self):
        spec = description()
        spec["Колонки"]["Группировки"][0]["Свёрнута"] = True
        r, text = report(spec, end="2028-01-01")
        self.assertIn("2027 · I кв.", text)
        self.assertIn("2028 · I кв.", text)
        self.assertNotIn("Январь", text)
        self.assertEqual(total(r), (300, 70, 90, 280))
        spec["Колонки"]["Группировки"][0]["Развороты"] = ["Квартал"]
        with self.assertRaisesRegex(ValueError, "смежные месяцы"):
            report(spec, end="2028-01-01")

    def test_user_description(self):
        spec = description()
        spec["Вывод"] = ["Расход", "Приход"]
        spec["Колонки"]["Группировки"] = []
        spec["Строки"]["Группировки"] = [{"Развороты": ["Товар"]}]
        with TemporaryDirectory() as folder:
            path = Path(folder) / "по товарам.json"
            path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            text = cli("--description", str(path))
        self.assertNotIn("Чайники", text)
        self.assertNotIn("Январь", text)
        self.assertIn("90 70", text)

    def test_compound_group_and_extra_resource(self):
        spec = description()
        spec["Строки"]["Группировки"] = [{"Развороты": ["Категория товара", "Товар"]}]
        spec["Вывод"] = ["Число движений", "Расход"]
        r, text = report(spec)
        self.assertEqual(total(r), (7, 90))
        self.assertEqual(r.requests, 12)
        self.assertIn("Чайники · Т1", text)
        self.assertFalse(any(line.startswith("Чайники ") and "·" not in line
                             for line in text.splitlines()))

    def test_renamed_resource_and_other_operations(self):
        spec = description()
        spec["Обращения"]["Минимальный приход"] = spec["Обращения"]["Приход"]
        spec["Ресурсы"]["Минимальный приход"] = {
            "Подпись": "Мин", "Товар": "Минимум", "Месяц": "Сумма"}
        spec["Ресурсы"]["Расход"]["Месяц"] = "Среднее"
        spec["Вывод"] = ["Минимальный приход", "Расход"]
        r, _ = report(spec)
        self.assertEqual(total(r), (30, 30))
        self.assertEqual(total(r, "Т1"), (30, Fraction(20, 3)))

    def test_change_binding(self):
        spec = description()
        spec["Обращения"]["Начальный остаток"][2]["Дата"] = "Конец"
        spec["Ресурсы"]["Начальный остаток"]["Месяц"] = "На конец периода"
        r, _ = report(spec)
        self.assertEqual(total(r), (280, 70, 90, 280))
        self.assertEqual(r.requests, 18)

    def test_reject_invalid_declaration(self):
        spec = description()
        spec["Ресурсы"]["Начальный остаток"]["Месяц"] = "Сумма"
        with self.assertRaisesRegex(ValueError, "Недопустимый итог"):
            report(spec)
        spec = description()
        spec["Обращения"]["Приход"][2].pop("Склад")
        with self.assertRaisesRegex(ValueError, "контекста"):
            report(spec)

    def test_transpose_and_repeated_selection(self):
        text = cli("--transpose", "--count", "--collapse", "Квартал",
                   "--product", "Т1", "--product", "Т1")
        self.assertIn("100 30 20 110 3", text)
        self.assertNotIn("Т2", text)
        self.assertNotIn("Январь", text)

    def test_file_and_correction(self):
        with TemporaryDirectory() as folder:
            with template() as model:
                path = prepare(model, Path(folder) / "склад.sqlite", ARRIVE, SPLIT, SELL, FIX)
            before = path.read_bytes()
            args = ("--view", str(path), "--product", PACK, "--details", "Расход", "--count")
            old = cli(*args, "--as-of", "3")
            new = cli(*args)
            self.assertIn("0 25 25 0 2", old)
            self.assertNotIn("Д4", old)
            self.assertIn("0 25 24 1 4", new)
            self.assertIn("Д4.1", new)
            self.assertIn("Д4.2", new)
            self.assertIn("Сумма вкладов   24", new)
            self.assertEqual(path.read_bytes(), before)

    def test_snapshot_and_empty_detail(self):
        r, _ = report(flour=True, start="2026-06-23", end="2026-06-23", detail="Расход")
        self.assertEqual(total(r, PACK), (1, 0, 0, 1))
        self.assertFalse(r.details)


if __name__ == "__main__":
    unittest.main()
