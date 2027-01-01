"""Запуск из папки поставки: python -B -m cells_a --help."""

import argparse
from pathlib import Path
import sqlite3

from warehouse_orders import HOME, BASE, BEFORE, opened, point
from . import add_cell, affected, contents, extract, locate, place, prepare, ready


def main():
    parser = argparse.ArgumentParser(description="АЯ1. Опыт только в учебной копии")
    parser.add_argument("--db", type=Path, help="уже подготовленная копия")
    parser.add_argument("--source", type=Path, help="источник для --new или --inspect")
    ops = parser.add_mutually_exclusive_group(required=True)
    ops.add_argument("--new", type=Path, help="создать копию с дополнением и двумя ячейками № 7")
    ops.add_argument("--inspect", action="store_true", help="показать условия затронутых команд")
    ops.add_argument("--add", nargs=2, metavar=("ПУНКТ", "НОМЕР"), help="создать ещё одну ячейку")
    ops.add_argument("--place", nargs=3, metavar=("ЗАКАЗ", "ПУНКТ", "НОМЕР"), help="разместить")
    ops.add_argument("--extract", nargs=3, metavar=("ЗАКАЗ", "ПУНКТ", "НОМЕР"), help="подтвердить извлечение")
    ops.add_argument("--order", metavar="ЗАКАЗ", help="найти заказ")
    ops.add_argument("--cell", nargs=2, metavar=("ПУНКТ", "НОМЕР"), help="заказы в ячейке")
    args = parser.parse_args()
    source = args.source or HOME / BASE
    try:
        if args.inspect or args.new:
            if args.db:
                parser.error("Для --inspect и --new источник указывают через --source")
            if args.inspect:
                with opened(source, readonly=True) as m:
                    for cmd, version, supplier, prop, expected, refusal, promise in affected(m):
                        print(f"«{cmd}» — {version}, {supplier}. {prop} = {expected}.")
                        print(promise)
                        print(f"При нарушении условия — «{refusal}».")
            else:
                prepare(args.new, source)
                print("Учебная копия готова.", args.new.name)
            return

        if not args.db or args.source:
            parser.error("Укажите учебную копию через --db")
        changes = bool(args.place or args.extract or args.add)
        if changes and any(p.exists() and args.db.samefile(p) for p in (HOME / BASE, HOME / BEFORE)):
            parser.error("Исходная установка защищена")
        with opened(args.db, readonly=not changes) as m:
            if not changes:
                m.db.execute("BEGIN")
            ready(m)
            if args.order:
                location = locate(m, args.order)
                if location:
                    ref, n = location
                    print(f"{args.order} — {ref.removeprefix('Пункт.')} «{m.read(ref, 'Название пункта')}», ячейка № {n}")
                else:
                    print(f"{args.order} — размещения нет")
            elif args.cell:
                code, n = args.cell
                orders = ", ".join(contents(m, point(code), int(n))) or "пусто"
                print(f"{code}, ячейка № {n} — {orders}")
            elif args.add:
                code, n = args.add
                add_cell(m, point(code), int(n))
                print(f"{code}, ячейка № {n} создана")
            else:
                order, code, n = args.place or args.extract
                if args.place:
                    place(m, order, point(code), int(n))
                    print(f"{order} размещён. {code}, ячейка № {n}")
                else:
                    extract(m, order, point(code), int(n))
                    print(f"Извлечение {order} подтверждено.")
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.exit(2, f"{error}\n")


if __name__ == "__main__":
    main()
