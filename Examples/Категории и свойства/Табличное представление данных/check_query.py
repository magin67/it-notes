"""Часть XI, № 92. Два представления одного ответа и две расшифровки одинаковых ведомостей.

python -B "Examples/Категории и свойства/Табличное представление данных/check_query.py"
"""

import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

MKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MKS))

from stock_report import PACK, STORE
from turnover_data import catalog, source
from turnover_forms import create_formation
from turnover_model import install, variable
from turnover_query import calculate
from turnover_text import axis, table, totals
from warehouse import ARRIVE, SPLIT, SELL, FIX, DAY22, equal, prepare
from warehouse_store import snapshot, template


def description():
    return json.loads((MKS / "turnover.json").read_text(encoding="utf-8"))


def show(model, report, result):
    print("\n" + table(model, report, result))
    rows, _ = axis(model, report, "Строки", result.rows)
    columns, _ = axis(model, report, "Колонки", result.rows)
    # Сохраним, какие пары «товар, месяц» стоят за каждым показанным числом.
    cells = {}
    for row in rows:
        for col in columns:
            indexes = row.indexes & col.indexes
            keys = {(result.rows[i][result.item], result.rows[i][result.month]) for i in indexes}
            cells[row.title, col.title] = (totals(result, indexes)[0], keys)
    return cells


def two_tables():
    spec = description()
    spec["Вывод"] = ["Приход"]
    for name, field in (("Строки", "Товар"), ("Колонки", "Месяц")):
        spec[name] = {"Общий итог": True, "Группировки": [{"Развороты": [field]}]}

    with template() as model:
        with source(model) as db:
            items, _, dates = catalog(db)
            report = install(model, spec, items)
            formation = create_formation(model, "Ф1", report, STORE, items, *dates)
            result = calculate(model, db, formation)
        # Складская база уже закрыта. Остаются описание и один результат расчёта.
        equal((len(result.rows), result.requests), (6, 6))
        first = show(model, report, result)
        equal(first["Т1", "Февраль"], (20, {("Т1", "2027-02")}))
        equal(first["Итого", "Февраль"], (20, {("Т1", "2027-02"), ("Т2", "2027-02")}))
        equal(first["Итого", "Итого"][0], 70)
        equal(len(first["Итого", "Итого"][1]), 6)

        # Меняем местами ссылки на две уже описанные группировки.
        with model.change():
            model.db.executemany(
                "UPDATE fact SET v=? WHERE x=? AND p='Корень группировок' AND ctx=?",
                [(model.read(report, "Корень группировок", "Колонки"), report, "Строки"),
                 (model.read(report, "Корень группировок", "Строки"), report, "Колонки")])
        second = show(model, report, result)
        equal(second, {(col, row): cell for (row, col), cell in first.items()})


def sale(*commands):
    with TemporaryDirectory() as folder, template() as model:
        path = prepare(model, Path(folder) / "склад.sqlite", ARRIVE, SPLIT, *commands)
        with snapshot(path) as db:
            items, _, _ = catalog(db)
            report = install(model, description(), items)
            formation = create_formation(model, "Ф1", report, STORE, [PACK], DAY22, DAY22)
            brief = calculate(model, db, formation)
            equal(len(brief.rows), 1)
            equal(totals(brief, [0]), (25, 0, 24, 1))
            equal(brief.details, [])
            count = variable("Число движений")
            equal(count in brief.rows[0], False)

            # На том же срезе запрашиваем ещё одно свойство и расшифровку расхода.
            with model.change():
                model.put(count, "Порядок вывода", 5, report)
            full = calculate(model, db, formation, "Расход")
            movements = [(doc, line, value) for _, _, doc, line, _, value in full.details]
            equal(sum(value for _, _, value in movements), 24)
            print("\nНачало, приход, расход, конец", *totals(brief, [0]))
            print("Число движений", full.rows[0][count])
            print("Расшифровка расхода", *(f"{doc}.{line} ({v:+d})" for doc, line, v in movements))
            return brief.rows, full.rows[0][count], movements


def check():
    two_tables()
    direct = sale(SELL._replace(quantity=24))
    corrected = sale(SELL, FIX)
    equal(direct[0], corrected[0])
    equal(direct[1:], (1, [("Д3", 1, 24)]))
    equal(corrected[1:], (3, [("Д3", 1, 25), ("Д4", 1, -25), ("Д4", 2, 24)]))
    print("\nОбе проверки пройдены.")


if __name__ == "__main__":
    check()
