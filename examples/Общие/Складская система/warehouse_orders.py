"""Часть X. Заказы и пункты выдачи на первой версии склада.

В распакованной поставке запустите python -B warehouse_orders.py.
Для опыта скопируйте исходную установку с помощью --copy.
"""

import argparse
from contextlib import contextmanager
import json
from pathlib import Path
import sqlite3

import _warehouse_paths
from self_description import require
from storage import members
from warehouse_store import Warehouse, create, template
from warehouse_modules import (COMMANDS, MODULE, ORIGIN, PROMISE, SUPPLIER, TARGET, add, execute,
                               install, releases, setup, write)


HOME = Path(__file__).resolve().parent
BASE = "Исходная.sqlite"
BEFORE = "До дополнения.sqlite"
ORDERS, PEOPLE, POINTS = "Заказы", "Покупатели", "Пункты выдачи"
POINT, PREFERENCE = "Пункт выдачи", "Предпочтительный пункт"
CUSTOMER, DAY, ISSUED, NOTE = "Покупатель", "Дата заказа", "Выдан", "Примечание"
REDIRECT = "Перенаправить"


@contextmanager
def opened(path, *, readonly=False):
    m = Warehouse(path, readonly=readonly)
    try:
        yield m
    finally:
        m.db.close()


def empty(path):
    with template() as m:
        setup(m)
        create(m, path)


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def point(code):
    # Короткие коды П1 и П2 в базе склада уже отведены позициям запаса.
    return "Пункт." + code


def sample(m):
    """Местные данные не входят в текст выпусков."""
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        require(m.fits(REDIRECT, COMMANDS), "Сначала установите описание пунктов выдачи")
        require(not members(m, ORDERS) and not members(m, PEOPLE) and not members(m, POINTS),
                "Для примера нужна установка без заказов, покупателей и пунктов")
        for code, title in (("П1", "Вокзал"), ("П2", "Площадь")):
            add(m, point(code), POINTS, {"Название пункта": title})
        add(m, "Ф1", PEOPLE, {PREFERENCE: point("П1")})
        add(m, "З1", ORDERS, {CUSTOMER: "Ф1", DAY: "2026-07-01", ISSUED: 0, NOTE: ""})
        write(m, "Ф1", PREFERENCE, point("П2"))
        add(m, "З2", ORDERS, {CUSTOMER: "Ф1", DAY: "2026-07-02", ISSUED: 0, NOTE: ""})


def pending(m, ref):
    require(m.fits(ref, POINTS), "Неизвестный пункт выдачи")
    return [order for order in members(m, ORDERS)
            if m.read(order, POINT) == ref and m.read(order, ISSUED) == 0]


def describe(m):
    for version in releases(m):
        print(m.read(version, MODULE), version, "—", m.read(version, SUPPLIER))
    if not m.fits(POINTS, "Категории"):
        print("Пункты выдачи ещё не описаны.")
        return
    for item in (ORDERS, POINTS, POINT, REDIRECT):
        version = m.read(item, ORIGIN)
        print(f"  {item} — {version}, {m.read(version, SUPPLIER)}")
    print(f"Команда «{REDIRECT}» изменяет свойство «{m.read(REDIRECT, TARGET)}».")
    print(m.read(REDIRECT, PROMISE))
    for buyer in members(m, PEOPLE):
        pref = m.read(buyer, PREFERENCE)
        print(buyer, "предпочитает", m.read(pref, "Название пункта") if pref else "—")
    print("Невыданные заказы")
    for ref in members(m, POINTS):
        orders = ", ".join(pending(m, ref)) or "нет"
        print(f"  {ref.removeprefix('Пункт.')} «{m.read(ref, 'Название пункта')}» — {orders}")


def main():
    parser = argparse.ArgumentParser(description="Установка и просмотр поставки склада")
    parser.add_argument("--db", type=Path, help="рабочая база, по умолчанию просмотр исходной")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--empty", type=Path, help="создать чистую базу склада для установки выпусков")
    actions.add_argument("--copy", type=Path, help="создать рабочую копию в новом файле")
    actions.add_argument("--install", type=Path, help="установить выпуск из JSON")
    actions.add_argument("--sample", action="store_true", help="ввести два заказа из задания")
    actions.add_argument("--redirect", nargs=2, metavar=("ЗАКАЗ", "ПУНКТ"), help="перенаправить заказ")
    args = parser.parse_args()
    path = args.db or HOME / BASE
    changes = bool(args.redirect or args.install or args.sample)
    originals = (HOME / BASE, HOME / BEFORE)
    protected = path.exists() and any(p.exists() and path.samefile(p) for p in originals)
    if changes and (not args.db or protected):
        parser.error("Для изменений сначала создайте --copy и укажите рабочий файл через --db")
    try:
        if args.empty:
            if args.db:
                parser.error("Для --empty укажите только имя нового файла")
            empty(args.empty)
            return
        with opened(path, readonly=not changes) as m:
            if args.copy:
                create(m, args.copy)
                return
            if args.install:
                install(m, load(args.install))
            if args.sample:
                sample(m)
            if args.redirect:
                order, code = args.redirect
                execute(m, REDIRECT, order, point(code))
            with m.db:
                m.db.execute("BEGIN")
                describe(m)
    except (ValueError, OSError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
