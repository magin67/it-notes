"""Текстовая оборотная ведомость на складе из части X. Нужен только Python 3.10+ с SQLite.

python -B turnover.py
python -B turnover.py --collapse Квартал --details Приход
python -B turnover.py --transpose --count
python -B turnover.py --flour --details Расход
python -B turnover.py --view склад.sqlite --as-of 3
python -B turnover.py --description turnover.json --from 2027-02-01 --to 2027-03-31
"""

import argparse
from datetime import date
import json
from pathlib import Path
import sqlite3

from self_description import require
from stock_report import STORE
from turnover_data import source, catalog, template
from turnover_model import AXES, install
from turnover_query import calculate
from turnover_text import breakdown, table


DESCRIPTION = Path(__file__).with_suffix(".json")


def options():
    parser = argparse.ArgumentParser(description="Оборотная ведомость МКС. По умолчанию Т1 и Т2 за I квартал 2027 г.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--flour", action="store_true", help="повторить пример с исправлением продажи муки")
    mode.add_argument("--view", type=Path, help="прочитать базу, сохранённую warehouse.py --save")
    parser.add_argument("--description", type=Path, default=DESCRIPTION, help="описание отчёта в JSON")
    parser.add_argument("--as-of", type=int, help="последняя учитываемая регистрация документа")
    parser.add_argument("--store", default=STORE, help="склад")
    parser.add_argument("--product", action="append", help="товар или фасовка, можно повторять")
    parser.add_argument("--from", dest="start", help="первый день включительно, ГГГГ-ММ-ДД")
    parser.add_argument("--to", dest="end", help="последний день включительно, ГГГГ-ММ-ДД")
    parser.add_argument("--transpose", action="store_true", help="поменять оси местами")
    parser.add_argument("--count", action="store_true", help="показать число движений")
    parser.add_argument("--collapse", action="append", default=[], help="свернуть уровень по имени разворота")
    parser.add_argument("--details", help="расшифровка показателя за выбранный период, например Приход")
    parser.add_argument("--sql", action="store_true", help="показать SQL и количество разных обращений")
    return parser


def settings(args):
    spec = json.loads(args.description.read_text(encoding="utf-8-sig"))
    if args.transpose:
        spec["Строки"], spec["Колонки"] = spec["Колонки"], spec["Строки"]
    if args.count and "Число движений" not in spec["Вывод"]:
        spec["Вывод"].append("Число движений")
    for field in args.collapse:
        levels = [level for axis in AXES for level in spec[axis]["Группировки"]
                  if field in level["Развороты"]]
        require(len(levels) == 1, f"Не найден однозначный уровень «{field}»")
        levels[0]["Свёрнута"] = True
    return spec


def run(args):
    spec = settings(args)
    # Описания и календарь живут в памяти. В открываемый склад ничего не записываем.
    with template() as m, source(m, args.view, flour=args.flour, known=args.as_of) as db:
        items, dimension, unit, dates = catalog(db)
        if args.product:
            for item in args.product:
                require(item in items, f"Недопустимый товар или фасовка «{item}»")
            items = {item: items[item] for item in args.product}
        require(items, "Не выбрано ни одного товара")
        require(db.fits(args.store, "Склады"), f"Неизвестный склад «{args.store}»")
        start = date.fromisoformat(args.start or dates[0])
        end = date.fromisoformat(args.end or dates[1])
        report, sources = install(m, spec, items, start.isoformat(), end.isoformat(), args.store)
        result = calculate(m, db, report, sources, dimension, args.details)
        labels = "   ".join(f"{r.label} — {r.name.lower()}" for r in result.resources)
        lines = [f"{report}   |   {args.store}   |   {start:%d.%m.%Y} — {end:%d.%m.%Y}   |   {unit}",
                 f"Учтены регистрации по № {db.sequence()} включительно", "",
                 table(m, report, result), "", labels]
        if args.details:
            lines.extend(["", breakdown(db, args.details, result.details)])
        if args.sql:
            lines.extend(["", f"Ключей расчёта {len(result.rows)}, различных обращений к журналу "
                          f"{result.requests}", result.sql])
        return "\n".join(lines)


if __name__ == "__main__":
    parser = options()
    try:
        print(run(parser.parse_args()))
    except (ValueError, OSError, sqlite3.Error, KeyError, TypeError) as error:
        parser.error(str(error))
