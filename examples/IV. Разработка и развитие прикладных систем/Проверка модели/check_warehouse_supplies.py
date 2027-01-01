"""Приёмка поставок до передачи заведующим. Все записи только в копиях.

python -B check_warehouse_supplies.py <папка с распакованными поставками>
"""

import argparse
from contextlib import contextmanager, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

import _supply_paths
import warehouse
from self_description import require
from storage import members
from warehouse import ARRIVE, SPLIT, SELL, FIX, equal
from warehouse_modules import (COMMANDS, ORIGIN, PROMISE, SUPPLIER, TARGET, TEST, EXPECTED,
                               execute, install, releases, write)
from warehouse_orders import (BASE, BEFORE, CUSTOMER, DAY, ISSUED, NOTE, ORDERS, PEOPLE,
                              POINT, POINTS, PREFERENCE, REDIRECT, empty, load, opened,
                              pending, point, sample)
from warehouse_store import create, snapshot


P1, P2 = point("П1"), point("П2")


@contextmanager
def refused(m, reason):
    changes = tuple(m.db.iterdump())
    try:
        yield
    except ValueError as error:
        require(reason in str(error), str(error))
        equal(tuple(m.db.iterdump()), changes)
    else:
        raise AssertionError(f"Ожидался отказ по причине «{reason}»")


def inspect_base(m, versions, author):
    with m.db:
        m.db.execute("BEGIN")
        m.validate()
        equal(m.rows("PRAGMA integrity_check"), [("ok",)])
        equal(m.rows("PRAGMA foreign_key_check"), [])
        equal(releases(m), versions)
        equal(m.read(ORDERS, ORIGIN), versions[0])
        for ref in (POINTS, POINT, PREFERENCE, "Название пункта", REDIRECT):
            equal(m.read(ref, ORIGIN), versions[-1])
            equal(m.read(versions[-1], SUPPLIER), author)
        equal(m.read(REDIRECT, TARGET), POINT)
        equal((m.read(REDIRECT, TEST), m.read(REDIRECT, EXPECTED)), (ISSUED, 0))
        equal(m.read(REDIRECT, PROMISE),
              "Любой невыданный заказ можно перенаправить в другой действующий пункт.")
        equal(m.fits("Ячейки", "Категории"), False)
        equal(m.fits("Ячейка хранения", "Свойства"), False)
        equal(members(m, PEOPLE), ["Ф1"])
        equal(members(m, ORDERS), ["З1", "З2"])
        equal(members(m, POINTS), [P1, P2])
        equal(m.read("Ф1", PREFERENCE), P2)
        equal([m.read(p, "Название пункта") for p in (P1, P2)], ["Вокзал", "Площадь"])
        for order, day, ref in (("З1", "2026-07-01", P1), ("З2", "2026-07-02", P2)):
            equal([m.read(order, p) for p in (CUSTOMER, DAY, POINT, ISSUED, NOTE)],
                  ["Ф1", day, ref, 0, ""])
        equal((pending(m, P1), pending(m, P2)), (["З1"], ["З2"]))


def try_orders(path):
    with opened(path) as m:
        execute(m, REDIRECT, "З1", P2)
    with opened(path) as m:
        with m.db:
            m.db.execute("BEGIN")
            equal((pending(m, P1), pending(m, P2)), ([], ["З1", "З2"]))
        with refused(m, "Недопустимое значение"):
            execute(m, REDIRECT, "З1", point("П3"))
        with refused(m, "Неизвестный владелец"):
            execute(m, REDIRECT, "З9", P1)
        execute(m, REDIRECT, "З1", P1)
        with m.change():
            write(m, "З1", ISSUED, 1)
        with refused(m, "Заказ уже выдан"):
            execute(m, REDIRECT, "З1", P2)
        equal(m.read("З1", POINT), P1)
        equal((pending(m, P1), pending(m, P2)), ([], ["З2"]))


def try_stock(source, folder):
    """Начинаем каждый опыт с копии установки, в которой уже есть заказы."""
    sold = (ARRIVE, SPLIT, SELL)
    for test, commands in (
        (warehouse.trace, sold), (warehouse.empty_day, sold),
        (warehouse.retry, (ARRIVE, SPLIT)), (warehouse.shortage, sold),
        (warehouse.interrupted_repack, (ARRIVE,)), (warehouse.corrected, sold),
        (warehouse.competing_sales, (*sold, FIX)),
    ):
        path = warehouse.prepare(source, folder / (test.__name__ + ".sqlite"), *commands)
        with redirect_stdout(StringIO()):
            test(path)
        with snapshot(path) as m:
            for position, destination in (("П1", P1), ("П2", P2)):
                require(m.fits(position, "Позиции") and m.fits(destination, POINTS),
                        "Совпали ссылки на позицию запаса и пункт выдачи")
            equal((pending(m, P1), pending(m, P2)), (["З1"], ["З2"]))


def try_addition(path):
    """Пробное свойство у полученной категории. Ячейки оставляем заведующим."""
    with opened(path) as m:
        version = m.read(POINTS, ORIGIN)
        packet = {"модуль": "Контакты", "выпуск": "Т1", "поставщик": "Заведующий",
                  "требует": [version], "категории": [],
                  "свойства": {"Телефон пункта": [POINTS, "Строки"]}}
        with refused(m, "Не указана зависимость"):
            install(m, dict(packet, требует=[]))
        equal(install(m, packet), True)
        with m.change():
            write(m, P1, "Телефон пункта", "101")
        equal(install(m, packet), False)
        with refused(m, "Изменён текст"):
            install(m, dict(packet, поставщик="Другой автор"))
        equal(m.read(P1, "Телефон пункта"), "101")
        equal(m.read("Телефон пункта", ORIGIN), "Т1")
        equal(m.read(POINTS, ORIGIN), version)


def check(a, b):
    equal((a / "Задание.md").read_bytes(), (b / "Задание.md").read_bytes())
    for suffix in ("*.py", "*.sql"):
        equal({p.name: p.read_bytes() for p in a.glob(suffix)},
              {p.name: p.read_bytes() for p in b.glob(suffix)})
    combined = load(a / "Модули" / "01-СП1.json")
    base = load(b / "Модули" / "01-С1.json")
    branch = load(b / "Модули" / "02-В1.json")
    equal(combined["категории"], base["категории"] + branch["категории"])
    equal(combined["свойства"], base["свойства"] | branch["свойства"])
    for key in ("заполнение", "команды"):
        equal(combined[key], branch[key])
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "Склад.sqlite"
        empty(path)
        with opened(path) as m, refused(m, "нужен выпуск С1"):
            install(m, branch)
        with opened(b / BEFORE, readonly=True) as m:
            equal(releases(m), ["С1"])
            equal(m.fits(ORDERS, "Категории"), True)
            equal(m.fits(POINTS, "Категории"), False)
            equal(m.fits(POINT, "Свойства"), False)
            equal(m.fits(REDIRECT, COMMANDS), False)
            create(m, Path(tmp) / BEFORE)
        with opened(Path(tmp) / BEFORE) as m:
            install(m, branch)
            sample(m)
            inspect_base(m, ["С1", "В1"], "Служба доставки")
    print("Б. Пункты выдачи и команда появились только после установки В1 поверх С1.")
    for folder, versions, author in ((a, ["СП1"], "Поставщик складской системы"),
                                     (b, ["С1", "В1"], "Служба доставки")):
        with opened(folder / BASE, readonly=True) as m, TemporaryDirectory() as tmp:
            inspect_base(m, versions, author)
            try_stock(m, Path(tmp))
            for test in (try_orders, try_addition):
                path = Path(tmp) / (test.__name__ + ".sqlite")
                create(m, path)
                test(path)
            inspect_base(m, versions, author)
        print(f"{folder.name}. Проверены исходные заказы, перенаправление, отказы, "
              "семь опытов первой версии и пробное дополнение.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Проверить исходные установки обоих заведующих")
    parser.add_argument("directory", type=Path, help="папка с комплектами «Склад А» и «Склад Б»")
    args = parser.parse_args()
    check(args.directory / "Склад А", args.directory / "Склад Б")
