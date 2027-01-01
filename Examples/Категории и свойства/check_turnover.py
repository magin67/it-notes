"""Проверки оборотной ведомости. Запуск из этой папки — python -B check_turnover.py."""

from fractions import Fraction
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from stock_report import STORE, PACK
from turnover import DESCRIPTION, options, run
from turnover_data import source, template, catalog
from turnover_model import install
from turnover_query import calculate
from turnover_text import totals, table
from warehouse import prepare, ARRIVE, SPLIT, SELL, FIX


def cli(*args):
    return run(options().parse_args(args))


def description():
    return json.loads(DESCRIPTION.read_text(encoding="utf-8"))


def report(spec=None, *, start=None, end=None, detail=None, known=None, flour=False):
    with template() as m, source(m, known=known, flour=flour) as db:
        items, dimension, _, dates = catalog(db)
        name, inputs = install(m, spec or description(), items, start or dates[0],
                               end or dates[1], STORE)
        result = calculate(m, db, name, inputs, dimension, detail)
        return result, table(m, name, result)


def total(r, item=None, month=None):
    return totals(r, [i for i, row in enumerate(r.rows)
                      if (not item or row[r.item] == item) and (not month or row[r.month] == month)])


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
            items, dim, _, dates = catalog(db)
            name, inputs = install(m, description(), items, *dates, STORE)
            r = calculate(m, db, name, inputs, dim)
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
