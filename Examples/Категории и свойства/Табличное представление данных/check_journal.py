"""Часть XI, № 91. Одна ведомость, журнал документов и расшифровка расхода в одном срезе.

python -B "Examples/Категории и свойства/Табличное представление данных/check_journal.py"
"""

from collections import Counter
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

MKS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(MKS))

from stock_report import PACK, STORE
from turnover_data import catalog
from turnover_forms import create_formation, period_dates
from turnover_model import install, keys
from turnover_query import calculate
from turnover_text import totals
from warehouse import ARRIVE, SPLIT, SELL, FIX, DAY21, DAY22, connect, equal, prepare
from warehouse_store import snapshot, template


def read(model, path, formation, known=None):
    first, last = period_dates(model, formation)
    with snapshot(path, known) as db:
        # В журнале один документ встречается один раз, сколько бы у него ни было движений.
        journal = db.rows("""
            SELECT Ссылка, Операция, Количество, Исправляет
            FROM Документы WHERE Дата BETWEEN ? AND ? ORDER BY Дата, Регистрация
        """, first.isoformat(), last.isoformat())
        result = calculate(model, db, formation, "Расход")
        equal(len(result.rows), 1)
        statement = totals(result, [0])
        movements = [(doc, line, value) for _, _, doc, line, _, value in result.details]
        contributions = Counter()
        for doc, _, value in movements:
            contributions[doc] += value
        # Участие определяем по наличию движения, даже если два вклада взаимно погасились.
        selected = [(doc, contributions[doc]) for doc, *_ in journal if doc in contributions]
        equal({doc for doc, _ in selected}, set(contributions))
        equal(sum(value for _, value in selected), statement[2])
        print(f"\n{first} — {last}. Учтены регистрации по № {db.sequence()} включительно.")
        print("Начало, приход, расход, конец", *statement)
        print("Документ | Операция | Количество | Исправляет | Вклад в расход пачек")
        for doc, op, qty, original in journal:
            print(doc, op, qty, original or "—", f"{contributions[doc]:+d}", sep=" | ")
        print("После отбора по участию в расходе", *(f"{doc} ({v:+d})" for doc, v in selected))
        print("Расшифровка расхода", *(f"{doc}.{line} ({v:+d})" for doc, line, v in movements))
        return statement, journal, movements, selected


def check():
    with TemporaryDirectory() as folder, template() as model:
        path = prepare(model, Path(folder) / "склад.sqlite", ARRIVE, SPLIT, SELL)
        with snapshot(path) as db:
            items, _, _ = catalog(db)
            known = db.sequence()
        report = install(model, json.loads((MKS / "turnover.json").read_text(encoding="utf-8")), items)
        create_formation(model, "Ф1", report, STORE, [PACK], DAY22, DAY22)
        create_formation(model, "Ф2", report, STORE, [PACK], DAY21, DAY22)
        equal(keys(model, "Ф1"), [{"ОВ.Склад": STORE, "ОВ.Товар": PACK, "ОВ.Месяц": "2026-06"}])
        equal(keys(model, "Ф2"), keys(model, "Ф1"))

        before = read(model, path, "Ф1")
        equal(before, ((25, 0, 25, 0), [("Д3", "Продажа", 25, None)], [("Д3", 1, 25)], [("Д3", 25)]))
        with connect(path) as writer:
            equal(writer.post(FIX), "Д4")

        after = read(model, path, "Ф1")
        equal(after[0], (25, 0, 24, 1))
        equal(after[1], before[1] + [("Д4", "Исправление", 24, "Д3")])
        equal(after[2], before[2] + [("Д4", 1, -25), ("Д4", 2, 24)])
        equal(after[3], [("Д3", 25), ("Д4", -1)])

        # Добавился документ фасовки. В расшифровке расхода пачек он не участвует.
        extended = read(model, path, "Ф2")
        equal(extended[0], (0, 25, 24, 1))
        equal(extended[1], [("Д2", "Фасовка", 25, None)] + after[1])
        equal(extended[2:], after[2:])

        # В базе уже есть Д4. Повторяем все три чтения на прежней границе.
        equal(read(model, path, "Ф1", known), before)
        print("\nВсе четыре проверки пройдены.")


if __name__ == "__main__":
    check()
