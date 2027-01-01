"""Повторная приёмка ЯБ1 на копиях полученной базы. Ничего не дописывает в поставку."""

from contextlib import closing
from hashlib import sha256
from pathlib import Path
from tempfile import mkdtemp
import argparse
import json
import sqlite3
import subprocess
import sys

from cells import (ROOT, TRIAL, PACKET, OWNER, NUMBER, SLOT, CELLS, require, Model,
                   opened, create, point, add, write, install, setup_copy, new_cell,
                   where, contents, get_cell, placement)
from warehouse_modules import execute, PROMISE, ORIGIN, TEXT, releases
from warehouse_orders import BASE, POINT, REDIRECT, ISSUED, NOTE, PREFERENCE, pending


Z, OTHER = TRIAL["исходный заказ"], TRIAL["второй заказ"]
(P, N), (Q, M) = TRIAL["ячейки"]
SPARE = TRIAL["резервный номер"]
HELD = "Сначала подтвердите извлечение заказа"
PROTOCOL = []


def log(line):
    PROTOCOL.append(line)
    print(line)


def facts(m, ref):
    return m.rows("SELECT p,ctx,v FROM fact WHERE x=? ORDER BY p,ctx", ref)


def change(m, ref, prop, value):
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        write(m, ref, prop, value)


def refused(m, action, reason):
    before = m.rows("SELECT * FROM fact ORDER BY x,p,ctx")
    try:
        action()
    except (ValueError, sqlite3.IntegrityError) as error:
        require(reason in str(error), f"Несовпадение причины отказа — {error}")
        require(before == m.rows("SELECT * FROM fact ORDER BY x,p,ctx"), "Отказ изменил данные")
        return str(error)
    raise AssertionError("Ожидался отказ — " + reason)


def describe_state(m, destination, stored, second, *, issued=False):
    require(facts(m, OTHER) == second and m.read(OTHER, POINT) == point(Q), "Изменился З2")
    require(m.read(Z, POINT) == point(destination), "Неверный пункт у З1")
    require(m.read(Z, ISSUED) == int(issued), "Неверный признак выдачи")
    require(m.read("Ф1", PREFERENCE) == point(Q), "Изменилось предпочтение Ф1")
    require(where(m, Z) == ((P, N) if stored else None), "Неверное место З1")
    require(where(m, OTHER) is None, "Неожиданное размещение З2")
    require(contents(m, P, N) == ([Z] if stored else []) and not contents(m, Q, M),
            "Неверный состав ячейки")
    parts = []
    for code, number in TRIAL["ячейки"]:
        expected = ([OTHER] if code == Q else []) + ([Z] if destination == code and not issued else [])
        actual = pending(m, point(code))
        require(actual == sorted(expected), "Ошибка списка невыданных заказов")
        inside = contents(m, code, number)
        parts.append(f"{code} [{', '.join(actual)}], № {number} [{', '.join(inside)}]")
    require(m.read(REDIRECT, PROMISE) == TRIAL["старое обязательство"], "Подмена обязательства")
    m.validate()
    require(not m.rows("PRAGMA foreign_key_check") and m.rows("PRAGMA integrity_check") == [("ok",)],
            "Нарушена целостность БД")
    return f"З1 → {destination}, размещение {where(m, Z) or 'нет'}. " + ". ".join(parts)


def dispatcher(path, reason=None):
    # Настоящий полученный процесс. Ни импортов дополнения, ни подмены обработчика.
    args = ["warehouse_orders.py", "--db", str(path), "--redirect", Z, Q]
    result = subprocess.run([sys.executable, "-B", "-X", "utf8", *args], cwd=ROOT,
                            capture_output=True, encoding="utf-8")
    path.with_suffix(".txt").write_text(
        f"warehouse_orders.py --db {path.name} --redirect {Z} {Q}\nКод {result.returncode}\n"
        + result.stdout + result.stderr, encoding="utf-8")
    if reason:
        require(result.returncode == 2 and result.stderr.rstrip().endswith("error: " + reason),
                result.stderr or "Команда выполнилась вместо отказа")
    else:
        require(result.returncode == 0, result.stderr)


def descriptions_only(source):
    # Отрицательный контроль. Без правил SQLite сохраняется обещание В1,
    # а согласованность размещения нарушается. Эта модель существует только в памяти.
    m = Model()
    with closing(m.db):
        with opened(source, readonly=True) as base:
            base.db.backup(m.db)
        install(m, PACKET)
        with m.change():
            add(m, "Контрольная ячейка", CELLS, {OWNER: point(P), NUMBER: N})
            write(m, Z, SLOT, "Контрольная ячейка")
        execute(m, REDIRECT, Z, point(Q))
        m.validate()
        require(m.read(Z, POINT) == point(Q) and where(m, Z) == (P, N),
                "Контроль изменился. Пересмотрите необходимость правил")
        log("Контроль без SQL в памяти. В1 разрешил перенаправление, у З1 пункт П2 и место П1 № 7. "
            "Проверка типов это расхождение пропустила.")


def check(source, out):
    digest = sha256(source.read_bytes()).hexdigest()
    log(f"Python {sys.version.split()[0]}, SQLite {sqlite3.sqlite_version}.")
    log(f"Основа «{source.name}», SHA-256 {digest}.")
    with opened(source, readonly=True) as base:
        second = facts(base, OTHER)
        old = {r: base.read(r, TEXT) for r in releases(base)}
        require(base.read(Z, POINT) == point(P) and base.read(OTHER, POINT) == point(Q)
                and base.read(Z, ISSUED) == base.read(OTHER, ISSUED) == 0,
                "Для повторной приёмки нужна база с исходными невыданными З1 и З2")
    template = out / "00-Установка.sqlite"
    setup_copy(source, template)
    with opened(template, readonly=True) as base:
        require(all(base.read(r, TEXT) == old[r] for r in old), "Изменён прежний выпуск")
        require(all(base.read(x, ORIGIN) == PACKET["выпуск"] for x in [CELLS, OWNER, NUMBER, SLOT]),
                "Ошибка происхождения описания")
        log("Тексты исходных выпусков сохранены. " + describe_state(base, P, False, second))
    descriptions_only(source)
    for title, reason in (("01-До", None), ("02-Хранение", HELD), ("03-После", None),
                          ("04-Выдан", "Заказ уже выдан"), ("05-Проверки", HELD)):
        path = out / (title + ".sqlite")
        with opened(template, readonly=True) as base:
            create(base, path)
        log("\n" + title)
        with opened(path) as m:
            describe_state(m, P, False, second)
            if title.startswith("05"):
                new_cell(m, P, SPARE)
                def duplicate():
                    with m.change():
                        add(m, "Другая ссылка", CELLS, {NUMBER: N, OWNER: point(P)})
                log("Повтор номера под другой ссылкой. " + refused(m, duplicate, "номер уже занят"))
                require(not m.fits("Другая ссылка", CELLS), "Неполный откат ячейки")
                log("Чужой пункт. " + refused(m, lambda: placement(m, Z, Q, M), "должна принадлежать"))
            if title.startswith(("02", "03", "05")):
                placement(m, Z, P, N)
                describe_state(m, P, True, second)
            if title.startswith("03"):
                placement(m, Z, P, N, extract=True)
                log("Кладовщик подтвердил извлечение.")
            if title.startswith("04"):
                change(m, Z, ISSUED, 1)
            if title.startswith("05"):
                for number in (SPARE, N):
                    log(f"Второе размещение в № {number}. " + refused(
                        m, lambda: placement(m, Z, P, number), "уже размещён"))
                log("Извлечение с неверным адресом. " + refused(
                    m, lambda: placement(m, Z, Q, M, extract=True), "не числится"))
                log("Прямая запись пункта через write. " + refused(
                    m, lambda: change(m, Z, POINT, point(Q)), HELD))
                change(m, Z, NOTE, "Упаковка цела")
                require(m.read(Z, NOTE) == "Упаковка цела", "Не записано примечание")
                log("Сохранено примечание «Упаковка цела».")
            log("До команды. " + describe_state(m, P, reason == HELD, second,
                                               issued=title.startswith("04")))
            before = m.rows("SELECT * FROM fact ORDER BY x,p,ctx")
        dispatcher(path, reason)
        log("Перенаправить З1 П2 — " + (reason or "выполнено"))
        with opened(path, readonly=True) as m:
            if reason:
                require(before == m.rows("SELECT * FROM fact ORDER BY x,p,ctx"),
                        "Команда изменила данные при отказе")
            log("После команды. " + describe_state(m, P if reason else Q, reason == HELD, second,
                                                   issued=title.startswith("04")))
    require(sha256(source.read_bytes()).hexdigest() == digest, "Исходная база изменилась")
    log("\nВсе проверки пройдены. Исходная база сохранила SHA-256.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Приёмка ЯБ1 на отдельных копиях")
    parser.add_argument("--source", type=Path, default=ROOT / BASE)
    parser.add_argument("--save", type=Path, help="новая папка для копий и протоколов")
    args = parser.parse_args()
    if args.save:
        args.save.mkdir()
    else:
        args.save = Path(mkdtemp(prefix="Приёмка-", dir=ROOT))
    print("Каталог результатов —", args.save.name)
    try:
        check(args.source, args.save)
    except Exception as error:
        log(f"Проверка остановлена. {error}")
        raise
    finally:
        (args.save / "Протокол.txt").write_text("\n".join(PROTOCOL) + "\n", encoding="utf-8")
