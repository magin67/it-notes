"""Часть X. Проверить продолжение работы на копиях, собранных на третьем этапе.

python -B check_warehouse_update.py
python -B check_warehouse_update.py --source <папка приёмки> --out <новая папка>
"""

import argparse
import json
from pathlib import Path
from shutil import copyfile, copytree, ignore_patterns
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

import _supply_paths
import check_warehouse_cells as cells
from check_warehouse_supplies import P1, P2, refused, try_stock
from self_description import require
from storage import members
from warehouse import equal
from warehouse_consent import digest
from warehouse_modules import (INITIAL, ORIGIN, SUPPLIER, VIA, install, releases, write)
from warehouse_orders import (BASE, BEFORE, CUSTOMER, DAY, ISSUED, NOTE, ORDERS, POINT,
                              POINTS, PREFERENCE, REDIRECT, load, opened, pending, point)
from warehouse_preflight import RULES, extension
from warehouse_store import create
from warehouse_supplies import PROGRAMS, SOURCE, source_file
import warehouse_update as upgrade


PLACED = "Размещён.sqlite"
ORIGINAL = "До обновления.sqlite"
SAMPLES = ("Ячейки", "Два заказа", "Границы", "Новая ячейка", "Выдан")


def clone(source, target):
    with opened(source, readonly=True) as m:
        create(m, target)
    return target


def contents(folder):
    return {p.name: p.read_text(encoding="utf-8-sig")
            for p in folder.iterdir() if p.suffix in (".json", ".py", ".sql")}


def prepare(source, folder, variant, ext):
    folder.mkdir()
    for name in PROGRAMS:
        equal((source / name).read_text(encoding="utf-8-sig"),
              (source_file(name)).read_text(encoding="utf-8-sig"))
        copyfile(source_file(name), folder / name)
    equal(contents(source / "Модули"), contents(SOURCE / variant))
    equal(contents(source / ext.folder.name), ext.contents())
    equal(digest(ext.contents()), load(RULES)["поставки"][variant]["содержание"])
    copytree(SOURCE / variant, folder / "Модули")
    copytree(ext.folder, folder / ext.folder.name, ignore=ignore_patterns("__pycache__"))
    for name in (BASE, BEFORE):
        if (source / name).exists():
            clone(source / name, folder / name)
    copyfile(Path(upgrade.__file__), folder / "warehouse_update.py")
    first = load(next((folder / "Модули").glob("01-*.json")))
    new = upgrade.successor(first)
    (folder / "Обновление.json").write_text(
        json.dumps(new, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    clone(source / PLACED, folder / ORIGINAL)
    worker = " ".join(ext.worker)
    (folder / "Начните здесь.txt").write_text(f"""Склад {variant}. Учебное обновление до {new["выпуск"]}

В файле «Обновлённая.sqlite» З1 уже лежит в П1 № 7. Его положили туда до обновления.
Запустите из распакованной папки в PowerShell с Python 3.12. Работайте с новыми копиями.

python -B warehouse_update.py --find 20260701-З1
python -B warehouse_orders.py --db "Примеры/Ячейки.sqlite" --copy Свободен.sqlite
python -B warehouse_orders.py --db Свободен.sqlite --redirect З1 П2

Проверим переход ещё раз на отдельной копии. Сначала диспетчер получит отказ.

python -B warehouse_update.py --db "До обновления.sqlite" --out Опыт.sqlite
python -B warehouse_orders.py --db Опыт.sqlite --redirect З1 П2
python -B {worker} --db Опыт.sqlite --extract З1 П1 7
python -B warehouse_orders.py --db Опыт.sqlite --redirect З1 П2
python -B warehouse_update.py --db Опыт.sqlite --find 20260701-З1

Последний поиск покажет П2. Для повтора выберите новые имена файлов.
«Исходная.sqlite» относится к первой версии до работы заведующего.
warehouse_orders.py перечисляет историю выпусков, warehouse_update.py показывает действующие.
Обещание диспетчеру осталось прежним. Условия его изменения здесь не согласовывали.
""", encoding="utf-8-sig")


def compare(source, result, plan):
    """Сверяем строки, включая контекст и исходные ссылки. Порядок хранения меняется."""
    packets, new, _, rules = plan
    with opened(source, readonly=True) as old, opened(result, readonly=True) as m:
        equal(upgrade.active(m), [new["выпуск"], *(p["выпуск"] for p in packets[1:])])
        equal(releases(m), [*releases(old), new["выпуск"]])
        for packet in packets:
            upgrade.check_packet(m, packet)
        require(rules.items() <= upgrade.schema(m.db).items(), "Утрачены правила")
        require(upgrade.schema(m.db)["fact"].endswith(" WITHOUT ROWID"), "Остался старый формат")
        for (name,) in old.rows("SELECT name FROM sqlite_schema WHERE type='table'"):
            sql = f'SELECT * FROM "{name}"'
            previous, actual = set(old.rows(sql)), set(m.rows(sql))
            if name in ("ref", "field", "assignment", "fact"):
                require(previous <= actual, f"Потеря строк в таблице {name}")
            else:
                equal(actual, previous)
        equal(members(m, ORDERS), ["З1", "З2"])
        for i in (1, 2):
            equal(upgrade.find(m, f"2026070{i}-З{i}"), f"З{i}")
        m.validate()


def control(original, path, plan, ext):
    """Даже все сохранённые строки сами по себе не обеспечивают прежнего поведения."""
    packets, new, table, rules = plan
    clone(original, path)
    with opened(path) as m:
        with refused(m, "нужен выпуск"):
            upgrade.update(m, packets, {**new, "совместим с": []}, table, rules)

        # Намеренно пропускаем восстановление объектов после переноса фактов.
        rebuild = upgrade.rebuild
        with patch.object(upgrade, "rebuild", lambda m, t, r: rebuild(m, t, {})):
            with refused(m, "потеряны объекты схемы"):
                upgrade.update(m, *plan)
        equal(cells.dump(original), tuple(m.db.iterdump()))
    dispatcher(original.parent, path, "З1", "П2", True)

    # На расходной копии обходим проверку результата, чтобы увидеть последствие.
    with opened(path) as m, m.change():
        before = cells.model_data(m)
        m.db.execute("BEGIN IMMEDIATE")
        rebuild(m, table, {})
        equal(cells.model_data(m), before)
    dispatcher(original.parent, path, "З1", "П2", False)
    with opened(path, readonly=True) as m:
        cell = m.read("З1", ext.slot)
        equal((m.read("З1", POINT), m.read(cell, ext.site), m.read(cell, ext.number)), (P2, P1, 7))
    print("  Без восстановления правил З1 направлен в П2, ячейка осталась в П1. Откат проверен.")


def dispatcher(folder, path, order, destination, held):
    before = cells.dump(path) if held else None
    message = cells.program(folder, "warehouse_orders.py", "--db", path, "--redirect",
                            order, destination, refusal=held)
    if held:
        equal(message.splitlines()[-1].split("error: ")[-1].rstrip("."),
              "Сначала подтвердите извлечение заказа")
        equal(cells.dump(path), before)


def three_cases(folder, free, placed, tmp, ext):
    """З1 уже лежал в ячейке до обновления. З2 разместим программой заведующего теперь."""
    for order, other, site, dest in (("З1", "З2", "П1", "П2"), ("З2", "З1", "П2", "П1")):
        path = clone(free, tmp / f"{order}-свободен.sqlite")
        dispatcher(folder, path, order, dest, False)
        with opened(path, readonly=True) as m:
            equal(pending(m, point(dest)), ["З1", "З2"])
            equal(m.read(order, ext.slot), None)

        path = clone(placed if order == "З1" else free, tmp / f"{order}-занят.sqlite")

        def clerk(*args):
            return cells.program(folder, *ext.worker, "--db", path, *args)

        if order == "З2":
            clerk("--place", order, site, "7")
        where, listing = ("--order", "--cell") if ext.worker[0] == "-m" else ("--where", "--contents")
        require(site in clerk(where, order) and order in clerk(listing, site, "7"), "Заказ не найден")
        dispatcher(folder, path, order, dest, True)
        with opened(path, readonly=True) as m:
            cell = m.read(order, ext.slot)
            equal((m.read(cell, ext.site), m.read(cell, ext.number)), (point(site), 7))
            equal(pending(m, point(site)), [order])
            equal(pending(m, point(dest)), [other])
        clerk("--extract", order, site, "7")
        with opened(path, readonly=True) as m:
            equal((m.read(order, ext.slot), m.read(order, POINT)), (None, point(site)))
        dispatcher(folder, path, order, dest, False)
        require(order not in clerk(listing, site, "7"), "Ячейка не освободилась")
        with opened(path, readonly=True) as m:
            equal(pending(m, point(dest)), ["З1", "З2"])
            equal(m.read(order, ext.slot), None)
    print("  З1 и З2. До размещения — выполнено, в ячейке — отказ, после извлечения — выполнено.")


def reuse(folder, path, ext, variant):
    """Новый заказ использует старое заполнение. Следующий выпуск использует чужую ячейку."""
    with opened(path) as m:
        source = "СП1" if variant == "А" else "В1"
        for name in (POINTS, POINT, PREFERENCE, "Название пункта", REDIRECT):
            equal(m.read(name, ORIGIN), source)
        if variant == "Б":
            equal(m.read("В1", SUPPLIER), "Служба доставки")
        equal((m.read(POINT, VIA), m.read(POINT, INITIAL)), (CUSTOMER, PREFERENCE))
        equal([m.read(p, "Название пункта") for p in (P1, P2)], ["Вокзал", "Площадь"])
        with m.change():
            for i, expected in ((3, P2), (4, P1)):
                if i == 4:
                    write(m, "Ф1", PREFERENCE, P1)
                values = {CUSTOMER: "Ф1", DAY: f"2026-07-0{i}", ISSUED: 0, NOTE: ""}
                upgrade.add_order(m, f"З{i}", values)
                equal(m.read(upgrade.find(m, f"2026070{i}-З{i}"), POINT), expected)
        equal((pending(m, P1), pending(m, P2)), (["З1", "З4"], ["З2", "З3"]))
        category, = ext.packet["категории"]
        mark = "Пометка ячейки"
        packet = {"модуль": "Обход", "выпуск": "ОБ1", "поставщик": "Следующий разработчик",
                  "требует": [ext.packet["выпуск"]], "категории": [],
                  "свойства": {mark: [category, "Строки"]}}
        with refused(m, "Не указана зависимость"):
            install(m, {**packet, "требует": []})
        equal(install(m, packet), True)
        with m.change():
            write(m, m.read("З1", ext.slot), mark, "Проверено")
    with opened(path, readonly=True) as m:
        equal(m.read(m.read("З1", ext.slot), mark), "Проверено")
        equal(m.read(mark, ORIGIN), "ОБ1")
    dispatcher(folder, path, "З1", "П2", True)
    cells.program(folder, *ext.worker, "--db", path, "--add", "П2", "8")
    cells.program(folder, *ext.worker, "--db", path, "--place", "З3", "П2", "8")
    dispatcher(folder, path, "З3", "П1", True)
    with opened(path, readonly=True) as m:
        cell = m.read("З3", ext.slot)
        equal((m.read(cell, ext.site), m.read(cell, ext.number)), (P2, 8))
    print(f"  Заполнение из {source}. З3 — П2, З4 — П1. ОБ1 добавил пометку существующей ячейке.")


def check_examples(folder, tmp, ext):
    samples = folder / "Примеры"
    with opened(samples / "Новая ячейка.sqlite", readonly=True) as m:
        cell = m.read("З1", ext.slot)
        equal((m.read(cell, ext.site), m.read(cell, ext.number)), (P1, 9))
    cells.check_orders(samples / "Границы.sqlite", P1, note="Хрупкое")
    path = clone(samples / "Два заказа.sqlite", tmp / "Вместе.sqlite")
    with opened(path, readonly=True) as m:
        cell = m.read("З1", ext.slot)
        equal((m.read(cell, ext.site), m.read(cell, ext.number), m.read("З2", ext.slot)), (P2, 7, cell))
    cells.program(folder, *ext.worker, "--db", path, "--extract", "З1", "П2", "7")
    dispatcher(folder, path, "З1", "П1", False)
    dispatcher(folder, path, "З2", "П1", True)
    with opened(path, readonly=True) as m:
        equal((m.read("З1", ext.slot), m.read("З2", ext.slot)), (None, cell))
        equal((pending(m, P1), pending(m, P2)), (["З1"], ["З2"]))
    issued = clone(samples / "Выдан.sqlite", tmp / "Выдан.sqlite")
    message = cells.program(folder, "warehouse_orders.py", "--db", issued, "--redirect",
                            "З1", "П2", refusal=True)
    require("Заказ уже выдан" in message, message)
    equal(cells.dump(issued), cells.dump(samples / "Выдан.sqlite"))
    cells.check_orders(issued, P1, issued=1)
    print("  Два заказа в П2 № 7. Извлечён только З1. З2 остался на месте.")


def trial(source, folder, variant, tmp):
    print(folder.name)
    ext = extension(variant)
    prepare(source, folder, variant, ext)
    plan = upgrade.reference(folder)
    original, result = folder / ORIGINAL, folder / upgrade.UPDATED
    cells.program(folder, "warehouse_update.py", "--db", original, "--out", result)
    compare(original, result, plan)
    cells.check_orders(result, P1)
    with opened(result) as m:
        before = tuple(m.db.iterdump())
        equal(upgrade.update(m, *plan), False)
        equal(tuple(m.db.iterdump()), before)
        print("  Действуют", " + ".join(upgrade.active(m)))
    samples = folder / "Примеры"
    samples.mkdir()
    for name in SAMPLES:
        old = source / (name + ".sqlite")
        path = clone(old, samples / old.name)
        with opened(path) as m:
            equal(upgrade.update(m, *plan), True)
        compare(old, path, plan)

    incomplete = clone(source / "Контроль без SQL.sqlite", tmp / "Без правил.sqlite")
    with opened(incomplete) as m, refused(m, "Изменились SQL-правила"):
        upgrade.update(m, *plan)
    control(original, tmp / "Контроль.sqlite", plan, ext)
    for prefix, free, placed in (("До", source / "Ячейки.sqlite", original),
                                 ("После", samples / "Ячейки.sqlite", result)):
        branch = tmp / prefix
        branch.mkdir()
        print(" ", prefix, "обновления")
        three_cases(folder, free, placed, branch, ext)
    check_examples(folder, tmp, ext)
    reuse(folder, clone(result, tmp / "Проверка ОБ1.sqlite"), ext, variant)

    stock = tmp / "Склад"
    stock.mkdir()
    with opened(result, readonly=True) as m:
        try_stock(m, stock)
        paths = list(stock.glob("*.sqlite"))
        equal(len(paths), 7)
        for path in paths:
            with opened(path, readonly=True) as tested:
                equal(tested.read("З1", ext.slot), m.read("З1", ext.slot))
                equal(upgrade.find(tested, "20260701-З1"), "З1")
    print("  Семь проверок складского учёта пройдены.")


def archive(folder, tmp, ext):
    path = folder.with_suffix(".zip")
    with ZipFile(path, "x", compression=ZIP_DEFLATED) as bundle:
        for file in sorted(folder.rglob("*")):
            if file.is_file():
                bundle.write(file, file.relative_to(folder.parent))
    with ZipFile(path) as bundle:
        equal(bundle.testzip(), None)
        bundle.extractall(tmp)
    unpacked = tmp / folder.name
    require("З1 20260701-З1" in cells.program(unpacked, "warehouse_update.py", "--find", "20260701-З1"),
            "Нет поиска по коду после распаковки")
    path = unpacked / upgrade.UPDATED
    dispatcher(unpacked, path, "З1", "П2", True)
    cells.program(unpacked, *ext.worker, "--db", path, "--extract", "З1", "П1", "7")
    dispatcher(unpacked, path, "З1", "П2", False)
    cells.check_orders(path, P2)


def run(source, out):
    out.mkdir(parents=True)
    for variant in ("А", "Б"):
        old, folder = (root / ("Склад " + variant) for root in (source, out))
        before = {p: p.read_bytes() for p in old.glob("*.sqlite")}
        with TemporaryDirectory() as tmp:
            trial(old, folder, variant, Path(tmp))
            archive(folder, Path(tmp), extension(variant))
        require(all(p.read_bytes() == data for p, data in before.items()), "Изменились исходные базы")
        print("  Архив проверен после распаковки. Исходные базы не изменились.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Проверить обновление двух учебных поставок склада")
    parser.add_argument("--source", type=Path, help="папка с результатами check_warehouse_cells.py")
    parser.add_argument("--out", type=Path, help="сохранить комплекты и архивы в новой папке")
    args = parser.parse_args()
    if args.out and args.out.exists():
        parser.error("Папка уже существует, выберите новое имя")
    with TemporaryDirectory() as temp:
        if not args.source:
            cells.run(Path(temp))
        run(args.source.resolve() if args.source else Path(temp),
            args.out.resolve() if args.out else Path(temp) / "Обновление")
