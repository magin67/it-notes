"""Часть X. Одна приёмка для двух независимых дополнений к складу."""

import argparse
from pathlib import Path
from shutil import copyfile, copytree, ignore_patterns
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

import _supply_paths
from check_warehouse_supplies import P1, P2, inspect_base, try_stock
from self_description import require
from storage import members
from warehouse import equal
from warehouse_modules import ORIGIN, PROMISE, TARGET, add, releases, write
from warehouse_orders import BASE, ISSUED, NOTE, POINT, REDIRECT, load, opened, pending
from warehouse_supplies import assemble


ADDITIONS = Path(__file__).resolve().parent / "Дополнения заведующих"


def program(folder, *args, refusal=False):
    """Каждый вызов открывает базу заново, как при работе из командной строки."""
    result = subprocess.run([sys.executable, "-B", "-E", "-X", "utf8", *args], cwd=folder,
                            capture_output=True, encoding="utf-8", timeout=60)
    answer = (result.stdout + result.stderr).strip()
    require(result.returncode == (2 if refusal else 0) and "Traceback" not in answer,
            f"{args} — {answer}")
    return answer


def dump(path):
    with opened(path, readonly=True) as m:
        return tuple(m.db.iterdump())


def redirect(path, reason=None):
    """Не передаём диспетчеру программу заведующего или номер ячейки."""
    if reason:
        before = dump(path)
    answer = program(path.parent, "warehouse_orders.py", "--db", path, "--redirect",
                     "З1", "П2", refusal=bool(reason))
    if reason:
        require(reason in answer.lower(), answer)
        require(dump(path) == before, "База изменилась при отказе диспетчеру")
        message = answer.splitlines()[-1].split("error: ")[-1]
        require("7" not in message, "Диспетчеру показали номер ячейки")
        print("  Отказ диспетчеру.", message)


def check_orders(path, destination, *, note="", issued=0):
    with opened(path, readonly=True) as m:
        m.validate()
        equal(m.rows("PRAGMA integrity_check"), [("ok",)])
        equal(m.rows("PRAGMA foreign_key_check"), [])
        equal(m.read("З1", POINT), destination)
        equal(m.read("З1", ISSUED), issued)
        equal(m.read("З1", NOTE), note)
        equal(m.read("З2", POINT), P2)
        equal(m.read("З2", ISSUED), 0)
        equal(pending(m, P1), ["З1"] if destination == P1 and not issued else [])
        equal(pending(m, P2), ["З1", "З2"] if destination == P2 and not issued else ["З2"])
        equal(m.read(REDIRECT, TARGET), POINT)
        equal(m.read(REDIRECT, ORIGIN), m.read(POINT, ORIGIN))
        equal(m.read(REDIRECT, PROMISE),
              "Любой невыданный заказ можно перенаправить в другой действующий пункт.")


def model_data(m):
    return [set(m.rows(f"SELECT * FROM {table}"))
            for table in ("ref", "field", "extra", "assignment", "fact")]


def control(placed, packet, site, number, slot):
    """Повторяем те же факты, установив только полученный JSON, без SQL заведующего."""
    folder = placed.parent
    path = folder / "Контроль без SQL.sqlite"
    copyfile(folder / BASE, path)
    program(folder, "warehouse_orders.py", "--db", path, "--install", packet)
    category, = load(packet)["категории"]
    with opened(placed, readonly=True) as original, opened(path) as m:
        with m.change():
            for cell in members(original, category):
                add(m, cell, category, {p: original.read(cell, p) for p in (site, number)})
            write(m, "З1", slot, original.read("З1", slot))
        require(model_data(original) == model_data(m), "Описания или данные различаются")
    redirect(path)
    check_orders(path, P2)
    with opened(path, readonly=True) as m:
        cell = m.read("З1", slot)
        equal((m.read(cell, site), m.read(cell, number)), (P1, 7))
    print("  Только JSON и те же данные. З1 направлен в П2, ячейка осталась в П1.")


def inspect_address(ready, clerk, category, site, number, slot):
    """Вне условий приёмки. Как следующий разработчик может задать адрес?"""
    path = copyfile(ready, ready.parent / "Новая ячейка.sqlite")
    before = dump(path)
    with opened(path) as m:
        try:
            with m.change():
                add(m, "Я9", category, {site: P1, number: 9})
        except sqlite3.IntegrityError as error:
            require("реквизиты ячейки" in str(error), str(error))
            require(dump(path) == before, "После отказа осталась часть адреса")
            clerk(path, "--add", "П1", "9")
    clerk(path, "--place", "З1", "П1", "9")
    with opened(path, readonly=True) as m:
        cell = m.read("З1", slot)
        equal((m.read(cell, site), m.read(cell, number)), (P1, 9))
    print("  З1 в П1, № 9. Ссылка на ячейку —", cell)


def compare(folder, variant):
    assemble(folder, variant)
    if variant == "А":
        author, versions = "Поставщик складской системы", ["СП1"]
        name, release, prefix = "cells_a", "АЯ1", "А."
        worker, setup = ["-m", name], ["--new", "Ячейки.sqlite"]
        where, contents = "--order", "--cell"
    else:
        author, versions = "Служба доставки", ["С1", "В1"]
        name, release, prefix = "Ячейки", "ЯБ1", ""
        worker, setup = [name + "/cells.py"], ["--db", "Ячейки.sqlite", "--setup"]
        where, contents = "--where", "--contents"

    print(folder.name, "—", release)
    copytree(ADDITIONS / variant / name, folder / name, ignore=ignore_patterns("__pycache__"))
    packet = folder / name / (release + ".json")
    site, number, slot = (prefix + p for p in ("Пункт ячейки", "Номер ячейки", "Ячейка заказа"))
    source = folder / BASE
    before = source.read_bytes()
    with opened(source, readonly=True) as m:
        inspect_base(m, versions, author)
    program(folder, *worker, *setup)
    ready = folder / "Ячейки.sqlite"
    with opened(ready, readonly=True) as m:
        equal(releases(m), [*versions, release])
        equal([m.read(p, ORIGIN) for p in (site, number, slot)], [release] * 3)
        category, = load(packet)["категории"]
        equal(m.read(category, ORIGIN), release)
        cells = members(m, category)
        equal(sorted((m.read(c, site), m.read(c, number)) for c in cells), [(P1, 7), (P2, 7)])

    def clerk(path, *args, refusal=None):
        if refusal:
            old = dump(path)
        text = program(folder, *worker, "--db", path, *args, refusal=bool(refusal))
        if refusal:
            require(refusal in text.splitlines()[-1].lower(), text)
            require(dump(path) == old, f"Изменение при отказе {args}")
        return text

    def check_cell(path, filled):
        location = clerk(path, where, "З1")
        first = clerk(path, contents, "П1", "7")
        second = clerk(path, contents, "П2", "7")
        equal("З1" in first, filled)
        equal("З1" in second or "З2" in first or "З2" in second, False)
        if filled:
            require("П1" in location and "7" in location, location)
        else:
            require("размещения нет" in location.lower(), location)
        with opened(path, readonly=True) as m:
            cell = m.read("З1", slot)
            equal((m.read(cell, site), m.read(cell, number)) if cell else None,
                  (P1, 7) if filled else None)
            equal(m.read("З2", slot), None)

    # Одна и та же команда диспетчера. Каждый раз начинаем с З1 в П1.
    free = copyfile(ready, folder / "До размещения.sqlite")
    check_orders(free, P1)
    redirect(free)
    check_orders(free, P2)
    check_cell(free, False)

    placed = copyfile(ready, folder / "Размещён.sqlite")
    clerk(placed, "--place", "З1", "П1", "7")
    redirect(placed, "подтвердите извлечение")
    check_orders(placed, P1)
    check_cell(placed, True)

    taken = copyfile(placed, folder / "После извлечения.sqlite")
    clerk(taken, "--extract", "З1", "П1", "7")
    check_orders(taken, P1)
    check_cell(taken, False)
    redirect(taken)
    check_orders(taken, P2)
    check_cell(taken, False)
    print("  До размещения — П2. При хранении — П1, № 7. После извлечения — П2.")
    control(placed, packet, site, number, slot)
    inspect_address(ready, clerk, category, site, number, slot)

    together = copyfile(taken, folder / "Два заказа.sqlite")
    for order in ("З1", "З2"):
        clerk(together, "--place", order, "П2", "7")
    require("З1, З2" in clerk(together, contents, "П2", "7"), "Не нашли оба заказа в П2")
    with opened(together, readonly=True) as m:
        cell = m.read("З1", slot)
        equal((m.read(cell, site), m.read(cell, number)), (P2, 7))
        equal(m.read("З2", slot), cell)

    other = copyfile(ready, folder / "Границы.sqlite")
    clerk(other, "--add", "П1", "7", refusal="занят")
    clerk(other, "--place", "З1", "П2", "7", refusal="пункт")
    clerk(other, "--add", "П1", "8")
    clerk(other, "--place", "З1", "П1", "7")
    clerk(other, "--place", "З1", "П1", "8", refusal="уже размещён")
    clerk(other, "--extract", "З1", "П2", "7", refusal="ячейке")
    with opened(other) as m, m.change():
        write(m, "З1", NOTE, "Хрупкое")
    check_orders(other, P1, note="Хрупкое")
    check_cell(other, True)
    issued = copyfile(ready, folder / "Выдан.sqlite")
    with opened(issued) as m, m.change():
        write(m, "З1", ISSUED, 1)
    redirect(issued, "заказ уже выдан")
    check_orders(issued, P1, issued=1)

    with opened(placed, readonly=True) as m, TemporaryDirectory() as tmp:
        try_stock(m, Path(tmp))
        copies = list(Path(tmp).glob("*.sqlite"))
        equal(len(copies), 7)
        for path in copies:
            with opened(path, readonly=True) as checked:
                equal(checked.read("З1", slot), m.read("З1", slot))
    require(source.read_bytes() == before, "Изменилась исходная база")
    print("  Граничные случаи и семь проверок склада пройдены.")


def run(root):
    for variant in ("А", "Б"):
        compare(root / ("Склад " + variant), variant)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Принять дополнения заведующих на новых копиях")
    parser.add_argument("--out", type=Path, help="сохранить комплекты и опыты в новой папке")
    args = parser.parse_args()
    if args.out:
        if args.out.exists():
            parser.error("Папка уже существует. Укажите новое имя.")
        args.out.mkdir(parents=True)
        run(args.out.resolve())
    else:
        with TemporaryDirectory() as tmp:
            run(Path(tmp))
