"""ЯБ1. Установка в новую копию и работа кладовщика. Диспетчер использует warehouse_orders.py."""

import argparse
from contextlib import closing
from pathlib import Path
import sqlite3
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

from self_description import Model, require
from storage import members
from warehouse_modules import (COMMANDS, EXPECTED, ORIGIN, PROMISE, SUPPLIER, TARGET,
                               TEST, add, install, releases, signature, write)
from warehouse_orders import (BASE, BEFORE, ISSUED, ORDERS, POINT, POINTS, REDIRECT,
                              create, load, opened, point)


PACKET = load(HERE / "ЯБ1.json")
TRIAL = load(HERE / "проба.json")
VERSION = PACKET["выпуск"]
CELLS, OWNER, NUMBER, SLOT = "Ячейки выдачи", "Пункт ячейки", "Номер ячейки", "Ячейка заказа"


def inspect_commands(m):
    """Ищем все описанные команды, меняющие пункт заказа."""
    require(signature(m, POINT) == (ORDERS, POINTS), "Проверьте тип пункта выдачи")
    writers = [cmd for cmd in members(m, COMMANDS) if m.read(cmd, TARGET) == POINT]
    for cmd in writers:
        release = m.read(cmd, ORIGIN)
        print(f"«{cmd}» → «{POINT}», {release}, {m.read(release, SUPPLIER)}.")
        print(m.read(cmd, PROMISE))
    require(writers == [REDIRECT] and m.read(REDIRECT, TEST) == ISSUED
            and m.read(REDIRECT, EXPECTED) == 0
            and m.read(REDIRECT, PROMISE) == TRIAL["старое обязательство"],
            "Изменились команды или обязательство. Нужна повторная оценка совместимости")


def address(m, code, number):
    require(m.fits(point(code), POINTS), "Неизвестный пункт выдачи")
    require(type(number) is int, "Номер ячейки должен быть целым")
    rows = m.rows('SELECT Ячейка FROM "ЯБ1_Адреса" WHERE Пункт=? AND Номер=?',
                  point(code), number)
    require(len(rows) <= 1, "Неоднозначный адрес")
    return rows[0][0] if rows else None


def new_cell(m, code, number):
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        require(address(m, code, number) is None, "Этот номер уже занят в данном пункте")
        add(m, f"ЯБ1.{code}.{number}", CELLS, {OWNER: point(code), NUMBER: number})


def setup_copy(source, dest):
    """Собираем в памяти. Создаём новый файл только после проверки всех частей."""
    require(not dest.exists(), "Укажите новое имя для копии")
    m = Model()
    with closing(m.db):
        with opened(source, readonly=True) as base:
            base.db.backup(m.db)
        inspect_commands(m)
        require(VERSION not in releases(m), "Нужна копия до установки ЯБ1")
        install(m, PACKET)
        m.db.executescript((HERE / "правила.sql").read_text(encoding="utf-8"))
        for code, number in TRIAL["ячейки"]:
            new_cell(m, code, number)
        m.validate()
        create(m, dest)
    print(f"Опытная копия {dest.name} готова. Установлены описания и правила ЯБ1.")


def get_cell(m, code, number):
    cell = address(m, code, number)
    require(cell, "Такой ячейки в пункте нет")
    return cell


def where(m, order):
    require(m.fits(order, ORDERS), "Заказ не найден")
    cell = m.read(order, SLOT)
    if cell is None:
        return None
    return (m.read(cell, OWNER).removeprefix("Пункт."), m.read(cell, NUMBER))


def contents(m, code, number):
    cell = get_cell(m, code, number)
    return [x for (x,) in m.rows("""SELECT x FROM fact
            WHERE p='Ячейка заказа' AND ctx='()' AND v=? ORDER BY x""", cell)]


def placement(m, order, code, number, *, extract=False):
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        require(m.fits(order, ORDERS), "Заказ не найден")
        cell = get_cell(m, code, number)
        if extract:
            # Подтверждаем именно осмотренную ячейку. Ошибочный адрес ничего не снимет.
            cursor = m.db.execute("DELETE FROM fact WHERE x=? AND p=? AND ctx='()' AND v=?",
                                  (order, SLOT, cell))
            require(cursor.rowcount == 1, "Заказ не числится в этой ячейке")
        else:
            write(m, order, SLOT, cell)


def main():
    parser = argparse.ArgumentParser(description="Хранение заказов. Опытная копия ЯБ1")
    parser.add_argument("--db", type=Path, required=True, help="файл опытной копии")
    parser.add_argument("--source", type=Path, help="исходная база для --setup")
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument("--setup", action="store_true", help="создать и заполнить новую копию")
    actions.add_argument("--add", nargs=2, metavar=("ПУНКТ", "НОМЕР"), help="завести ячейку")
    actions.add_argument("--place", nargs=3, metavar=("ЗАКАЗ", "ПУНКТ", "НОМЕР"), help="разместить")
    actions.add_argument("--extract", nargs=3, metavar=("ЗАКАЗ", "ПУНКТ", "НОМЕР"),
                         help="подтвердить извлечение")
    actions.add_argument("--where", metavar="ЗАКАЗ", help="показать место хранения")
    actions.add_argument("--contents", nargs=2, metavar=("ПУНКТ", "НОМЕР"), help="состав ячейки")
    args = parser.parse_args()
    try:
        if args.setup:
            setup_copy(args.source or ROOT / BASE, args.db)
            return
        require(not args.source, "--source доступно только для --setup")
        require(not any(p.exists() and p.samefile(args.db) for p in (ROOT / BASE, ROOT / BEFORE)),
                "Работайте с опытной копией")
        with opened(args.db, readonly=bool(args.where or args.contents)) as m:
            require(VERSION in releases(m) and m.rows(
                "SELECT count(*) FROM sqlite_schema WHERE type='trigger' AND name LIKE 'ЯБ1_%'"
            ) == [(4,)], "Установите ЯБ1 целиком через --setup")
            if args.add:
                new_cell(m, args.add[0], int(args.add[1]))
                print("Ячейка создана.")
            elif args.place or args.extract:
                order, code, number = args.place or args.extract
                placement(m, order, code, int(number), extract=bool(args.extract))
                print("Извлечение подтверждено." if args.extract else "Размещение подтверждено.")
            else:
                with m.db:
                    m.db.execute("BEGIN")
                    if args.where:
                        loc = where(m, args.where)
                        print(f"{loc[0]}, ячейка № {loc[1]}" if loc else "Размещения нет")
                    else:
                        print(", ".join(contents(m, args.contents[0], int(args.contents[1])))
                              or "Ячейка пуста")
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
