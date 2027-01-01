"""Повторная приёмка АЯ1. Каждый опыт начинается с копии полученных заказов."""

import argparse
import hashlib
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory

from warehouse_modules import ORIGIN, add, write
from warehouse_orders import (
    BASE, CUSTOMER, DAY, HOME, ISSUED, NOTE, POINT, PREFERENCE, opened, pending, point,
)
from . import (
    BLOCKED, CELLS, HERE, NUMBER, PLACE, SITE, VERSION, cell_id, compatible, contents,
    locate, ready,
)

P1, P2 = point("П1"), point("П2")
A = ("-m", "cells_a")
DISPATCH = ("warehouse_orders.py",)
Z1, Z2 = "З1", "З2"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def launch(*args, refusal=None):
    result = subprocess.run([sys.executable, "-X", "utf8", "-B", *args], cwd=HOME,
                            capture_output=True, encoding="utf-8")
    if refusal is None:
        check(result.returncode == 0, result.stderr or str(args))
    else:
        check(result.returncode == 2 and result.stderr.strip().endswith(refusal),
              f"Ожидали отказ «{refusal}». {result.stdout} {result.stderr}")
        return result.stderr.strip().splitlines()[-1]
    return result.stdout.strip()


def facts(db):
    with opened(db, readonly=True) as m:
        return m.rows("SELECT * FROM fact ORDER BY x, p, ctx")


def denied(db, program, *args, reason):
    before = facts(db)
    text = launch(*program, "--db", db, *args, refusal=reason)
    check(facts(db) == before, "После отказа изменились факты")
    return text


def write_value(db, prop, value):
    with opened(db) as m, m.change():
        m.db.execute("BEGIN IMMEDIATE")
        write(m, Z1, prop, value)


def verify(db, command, site=P1, stored=False, note="", issued=0):
    with opened(db, readonly=True) as m:
        m.db.execute("BEGIN")
        ready(m)
        check(compatible(m) == command, "Изменились сведения о прежней команде")
        check(all(m.read(x, ORIGIN) == VERSION for x in (CELLS, SITE, NUMBER, PLACE)),
              "Неверное происхождение описаний ячеек")
        check(m.read("Ф1", PREFERENCE) == P2, "Изменилось предпочтение Ф1")
        for order, day, ref, flag in ((Z1, "2026-07-01", site, issued), (Z2, "2026-07-02", P2, 0)):
            check((m.read(order, CUSTOMER), m.read(order, DAY), m.read(order, POINT), m.read(order, ISSUED))
                  == ("Ф1", day, ref, flag), f"Не совпадают данные заказа {order}")
        check(m.read(Z1, NOTE) == note, "Ошибка в примечании")
        check(locate(m, Z1) == ((P1, 7) if stored else None) and locate(m, Z2) is None,
              "Ошибка поиска по заказу")
        check(contents(m, P1, 7) == ([Z1] if stored else []) and contents(m, P2, 7) == [],
              "Ошибка поиска по ячейке")
        a, b = pending(m, P1), pending(m, P2)
        check(a == ([Z1] if not issued and site == P1 else [])
              and b == ([Z1, Z2] if not issued and site == P2 else [Z2]), "Не совпали списки пунктов")
        check(m.rows("PRAGMA integrity_check") == [("ok",)] and not m.rows("PRAGMA foreign_key_check"),
              "Нарушена целостность базы")
        m.validate()
        return (f"З1 в {site.removeprefix('Пункт.')}, "
                f"{'ячейка № 7' if stored else 'размещения нет'}. "
                f"Ожидают в П1 — {', '.join(a) or 'нет'}, в П2 — {', '.join(b) or 'нет'}.")


def descriptions_only(source):
    """Контрольная копия без SQL-правил. Описания одни не остановят прежнюю запись."""
    with TemporaryDirectory(dir=HERE) as directory:
        db = Path(directory) / "Только описания.sqlite"
        launch(*DISPATCH, "--db", source, "--copy", db)
        launch(*DISPATCH, "--db", db, "--install", HERE / "АЯ1.json")
        with opened(db) as m, m.change():
            m.db.execute("BEGIN IMMEDIATE")
            for ref in (P1, P2):
                add(m, cell_id(ref, 7), CELLS, {SITE: ref, NUMBER: 7})
            write(m, Z1, PLACE, cell_id(P1, 7))
            check(locate(m, Z1) == (P1, 7) and m.read(Z1, POINT) == P1
                  and m.read(Z1, ISSUED) == 0 and m.read(Z2, POINT) == P2, "Ошибка подготовки контроля")
        launch(*DISPATCH, "--db", db, "--redirect", Z1, "П2")
        with opened(db, readonly=True) as m:
            check(locate(m, Z1) == (P1, 7) and m.read(Z1, POINT) == P2
                  and m.read(Z2, POINT) == P2, "Проверьте действие одного JSON после обновления")
    print("Контроль без SQL-правил. Один JSON допустил смену пункта З1 на П2 при хранении в П1.")
    print("Далее проверяется полное дополнение АЯ1.")


def run(source, folder):
    with opened(source, readonly=True) as m:
        command = compatible(m)
        check(m.read(POINT, ORIGIN) == "СП1", "Изменился поставщик свойства пункта")
        print(f"{command[0]} — {command[1]}, {command[2]}. {command[3]} = {command[4]}.")
        print(command[6])
    redirect = ("--redirect", Z1, "П2")
    put = ("--place", Z1, "П1", "7")
    take = ("--extract", Z1, "П1", "7")

    def fresh(name):
        db = folder / (name + ".sqlite")
        launch(*A, "--source", source, "--new", db)
        verify(db, command)
        return db

    print("Во всех опытах сначала З1 в П1 и З2 в П2. Оба не выданы. Обе ячейки № 7 пусты.")
    db = fresh("До размещения")
    launch(*DISPATCH, "--db", db, *redirect)
    print("1. До размещения. Команда выполнена.", verify(db, command, P2))

    db = fresh("Хранение")
    launch(*A, "--db", db, *put)
    verify(db, command, stored=True)
    print("2. Во время хранения.", denied(db, DISPATCH, *redirect, reason=BLOCKED))
    print("  ", verify(db, command, stored=True))
    for args, expected in ((("--order", Z1), "З1 — П1 «Вокзал», ячейка № 7"),
                           (("--cell", "П1", "7"), "П1, ячейка № 7 — З1"),
                           (("--cell", "П2", "7"), "П2, ячейка № 7 — пусто")):
        result = launch(*A, "--db", db, *args)
        check(result == expected, "Неверная выдача кладовщику")
        print("  ", result)

    db = fresh("Извлечение")
    launch(*A, "--db", db, *put)
    verify(db, command, stored=True)
    launch(*A, "--db", db, *take)
    verify(db, command)
    launch(*DISPATCH, "--db", db, *redirect)
    print("3. После извлечения. Команда выполнена.", verify(db, command, P2))

    db = fresh("Ограничения")
    print("4. Чужой пункт.", denied(db, A, "--place", Z1, "П2", "7",
                                   reason="Выберите ячейку пункта выдачи заказа."))
    print("5. Повтор номера.", denied(db, A, "--add", "П1", "7",
                                     reason="Такой номер в этом пункте уже занят."))
    launch(*A, "--db", db, "--add", "П1", "8")
    launch(*A, "--db", db, *put)
    for i, n in enumerate(("8", "7"), 1):
        print(f"6.{i}. Повторное размещение в № {n}.", denied(db, A, "--place", Z1, "П1", n,
              reason="Заказ уже размещён. Сначала подтвердите извлечение."))
    print("7. Ошибка при извлечении.", denied(db, A, "--extract", Z1, "П1", "8",
                                             reason="В указанной ячейке этого заказа нет."))
    note = "Проверить упаковку"
    write_value(db, NOTE, note)
    verify(db, command, stored=True, note=note)
    print(f"8. Примечание «{note}» сохранено при действующем размещении.")
    before = facts(db)
    for prop, value in ((POINT, P2), (PLACE, cell_id(P1, 8))):
        try:
            write_value(db, prop, value)
        except sqlite3.IntegrityError as exc:
            check("подтвердите извлечение" in str(exc), str(exc))
        else:
            raise AssertionError(f"write() заменил {prop}")
        check(facts(db) == before, "После отказа write() изменились факты")
    print("9. Прямая запись через write() отклонена и для смены пункта, и для замены ячейки.")

    db = fresh("Выдан")
    write_value(db, ISSUED, 1)
    print("10. После выдачи.", denied(db, DISPATCH, *redirect, reason="Заказ уже выдан"))
    print("   ", verify(db, command, issued=1))

    db = fresh("Два заказа")
    launch(*DISPATCH, "--db", db, *redirect)
    for order in (Z1, Z2):
        launch(*A, "--db", db, "--place", order, "П2", "7")
    with opened(db, readonly=True) as m:
        check(contents(m, P2, 7) == [Z1, Z2] and contents(m, P1, 7) == []
              and all(m.read(z, POINT) == P2 and locate(m, z) == (P2, 7) for z in (Z1, Z2)),
              "Ошибка поиска двух заказов")
    print("11. Два заказа в одной ячейке.", launch(*A, "--db", db, "--cell", "П2", "7"))


def main():
    parser = argparse.ArgumentParser(description="Повторная приёмка АЯ1 в новых копиях")
    parser.add_argument("--source", type=Path, default=HOME / BASE, help="проверяемая поставка")
    parser.add_argument("--keep", type=Path, help="новая папка для сохранения всех копий")
    args = parser.parse_args()
    source = args.source.resolve()
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    print(f"Python {sys.version.split()[0]}, SQLite {sqlite3.sqlite_version}. Источник — {source.name}.")
    descriptions_only(source)
    if args.keep:
        args.keep.mkdir()
        run(source, args.keep.resolve())
    else:
        with TemporaryDirectory(dir=HERE) as directory:
            run(source, Path(directory))
    check(hashlib.sha256(source.read_bytes()).hexdigest() == digest, "Исходная база изменилась")
    print("Все проверки пройдены. Исходная база не изменилась.")
    print("SHA-256", digest)


if __name__ == "__main__":
    main()
