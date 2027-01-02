"""Текстовая оборотная ведомость по данным первой версии склада. Нужен только Python 3.10+ с SQLite.

python -B turnover.py
python -B turnover.py --collapse Квартал --details Приход
python -B turnover.py --transpose --count
python -B turnover.py --flour --details Расход
python -B turnover.py --view склад.sqlite --as-of 3
python -B turnover.py --description turnover.json --from 2027-02-01 --to 2027-03-31
python -B turnover.py --keys --save-model модель.sqlite
python -B turnover.py --keys-from модель.sqlite --formation Ф1
"""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

import _table_paths
from self_description import require
from stock_report import STORE
from turnover_data import source, catalog, template
from turnover_forms import create_formation, period_dates, STORE_SOURCE
from turnover_model import AXES, install, keys
from turnover_query import calculate
from turnover_text import breakdown, table
from warehouse_store import Warehouse, create


DESCRIPTION = Path(__file__).with_suffix(".json")


def options():
    parser = argparse.ArgumentParser(description="Оборотная ведомость МКС. По умолчанию Т1 и Т2 за I квартал 2027 г.")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--flour", action="store_true", help="повторить пример с исправлением продажи муки")
    mode.add_argument("--view", type=Path, help="прочитать базу, сохранённую warehouse.py --save")
    mode.add_argument("--keys-from", type=Path, help="получить ключи из сохранённой модели без JSON и склада")
    parser.add_argument("--formation", default="Ф1", help="ссылка на формирование (по умолчанию Ф1)")
    parser.add_argument("--keys", action="store_true", help="вывести только ключи расчёта")
    parser.add_argument("--save-model", type=Path, help="сохранить модель с формированием в новый файл SQLite")
    parser.add_argument("--description", type=Path, default=DESCRIPTION, help="описание отчёта в JSON")
    parser.add_argument("--as-of", type=int, help="последняя учитываемая регистрация документа")
    parser.add_argument("--store", help="склад")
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


def key_table(m, formation):
    rows = keys(m, formation)
    fields = tuple(rows[0])
    names = tuple(m.attr(a, "А.Имя") for a in fields)
    data = [names, *(tuple(row[a] for a in fields) for row in rows)]
    widths = [max(map(len, col)) for col in zip(*data)]
    lines = [f"{formation} · {m.read(formation, 'Отчёт')} · ключей расчёта {len(rows)}"]
    for row in data:
        lines.append(" | ".join(v.ljust(w) for v, w in zip(row, widths)).rstrip())
    return "\n".join(lines)


def run(args):
    if args.keys_from:
        require(not (args.save_model or args.store or args.start or args.end or args.product
                     or args.as_of is not None or args.transpose or args.collapse or args.count
                     or args.details or args.sql or args.description != DESCRIPTION),
                "Для чтения ключей укажите только файл модели и ссылку на формирование")
        saved = Warehouse(args.keys_from, readonly=True)
        with closing(saved.db):
            saved.db.execute("BEGIN")
            return key_table(saved, args.formation)
    spec = settings(args)
    # Описания и календарь живут в памяти. В открываемый склад ничего не записываем.
    with template() as m, source(m, args.view, flour=args.flour, known=args.as_of) as db:
        items, unit, dates = catalog(db)
        report = install(m, spec, items)
        formation = create_formation(m, args.formation, report, args.store or STORE,
                                     args.product if args.product is not None else items.keys(),
                                     args.start or dates[0], args.end or dates[1])
        if args.save_model:
            create(m, args.save_model)
        if args.keys:
            return key_table(m, formation)
        result = calculate(m, db, formation, args.details)
        store = m.read(formation, STORE_SOURCE)
        start, end = period_dates(m, formation)
        labels = "   ".join(f"{r.label} — {r.name.lower()}" for r in result.resources)
        lines = [f"{report}   |   {store}   |   {start:%d.%m.%Y} — {end:%d.%m.%Y}   |   {unit}",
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
