"""АЯ1. Хранение заказов. Только учебная копия полученной установки."""

from contextlib import closing
from pathlib import Path

from self_description import Model, require
from storage import members
from warehouse_modules import (
    COMMANDS, EXPECTED, ORIGIN, PROMISE, REFUSAL, SUPPLIER, TARGET, TEST,
    add, install, releases, signature, write,
)
from warehouse_orders import (
    BASE, HOME, ISSUED, ORDERS, POINT, POINTS, REDIRECT, create, load, opened, point,
)

HERE = Path(__file__).resolve().parent
VERSION = "АЯ1"
CELLS = "А.Ячейки"
SITE = "А.Пункт ячейки"
NUMBER = "А.Номер ячейки"
PLACE = "А.Ячейка заказа"
BLOCKED = "Сначала подтвердите извлечение заказа."


def affected(m):
    """Ищем по изменяемому свойству, получаем договор и происхождение команды."""
    return [(c, m.read(c, ORIGIN), m.read(m.read(c, ORIGIN), SUPPLIER),
             m.read(c, TEST), m.read(c, EXPECTED), m.read(c, REFUSAL), m.read(c, PROMISE))
            for c in members(m, COMMANDS) if m.read(c, TARGET) == POINT]


def compatible(m):
    require("СП1" in releases(m), "Нет СП1. Проверьте зависимость и условия нового выпуска.")
    require(signature(m, POINT) == (ORDERS, POINTS)
            and signature(m, ISSUED) == (ORDERS, "Целые"),
            "Изменилось описание заказа. Требуется повторная проверка.")
    commands = affected(m)
    require(len(commands) == 1 and commands[0][0:2] == (REDIRECT, "СП1")
            and commands[0][3:5] == (ISSUED, 0),
            "Изменились команды записи пункта или их условия. Требуется повторная проверка.")
    return commands[0]


def ready(m):
    guards = {name for name, in m.rows(
        "SELECT name FROM sqlite_master WHERE type='trigger' AND tbl_name='fact'"
    )}
    require(VERSION in releases(m) and {"cells_a_insert", "cells_a_update", "cells_a_delete"} <= guards,
            "Нет полной установки АЯ1. Создайте учебную копию через --new.")


def cell_id(ref, number):
    require(type(number) is int and 0 < number <= 2**63 - 1, "Нужен положительный целый номер")
    return f"А.Ячейка.{ref}.{number}"


def _add_cell(m, ref, number):
    require(m.fits(ref, POINTS), "Неизвестный пункт выдачи")
    cell = cell_id(ref, number)
    require(not m.fits(cell, CELLS), "Такой номер в этом пункте уже занят.")
    add(m, cell, CELLS, {SITE: ref, NUMBER: number})


def prepare(destination, source=HOME / BASE):
    """Пока не готовы и описания, и ограничения, копия остаётся в памяти."""
    candidate = Model()
    with closing(candidate.db):
        with opened(source, readonly=True) as original:
            original.db.backup(candidate.db)
        command = compatible(candidate)
        require(install(candidate, load(HERE / "АЯ1.json")), "АЯ1 уже установлен")
        with candidate.change():
            candidate.db.executescript("BEGIN IMMEDIATE;\n" + (HERE / "guards.sql").read_text("utf-8-sig"))
            for code, number in load(HERE / "Ячейки.json"):
                _add_cell(candidate, point(code), number)
            ready(candidate)
            require(compatible(candidate) == command, "Изменилось описание прежней команды")
        create(candidate, destination)  # В поставке это создание нового файла без замены.


def add_cell(m, ref, number):
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        _add_cell(m, ref, number)


def _cell(m, ref, number):
    cell = cell_id(ref, number)
    require(m.fits(cell, CELLS) and m.read(cell, SITE) == ref and m.read(cell, NUMBER) == number,
            "Такой ячейки в пункте нет.")
    return cell


def locate(m, order):
    require(m.fits(order, ORDERS), "Неизвестный заказ")
    cell = m.read(order, PLACE)
    return (m.read(cell, SITE), m.read(cell, NUMBER)) if cell else None


def contents(m, ref, number):
    cell = _cell(m, ref, number)
    return [x for x, in m.rows("SELECT x FROM fact WHERE p=? AND ctx='()' AND v=? ORDER BY x",
                               PLACE, cell)]


def place(m, order, ref, number):
    with m.db:
        m.db.execute("BEGIN IMMEDIATE")
        require(m.fits(order, ORDERS), "Неизвестный заказ")
        # Условия размещения проверяются и при вызове write() другими программами.
        write(m, order, PLACE, _cell(m, ref, number))


def extract(m, order, ref, number):
    with m.db:
        m.db.execute("BEGIN IMMEDIATE")
        require(m.fits(order, ORDERS), "Неизвестный заказ")
        cell = _cell(m, ref, number)
        removed = m.db.execute("DELETE FROM fact WHERE x=? AND p=? AND ctx='()' AND v=?",
                               (order, PLACE, cell))
        require(removed.rowcount == 1, "В указанной ячейке этого заказа нет.")
