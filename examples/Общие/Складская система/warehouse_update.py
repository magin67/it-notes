"""Часть X. Два перехода между версиями склада в учебных копиях SQLite.

В распакованной поставке запустите python -B warehouse_update.py.
Для сборки и проверки обеих поставок в библиотеке есть check_warehouse_update.py.
"""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3

import _warehouse_paths
from self_description import SCHEMA, require
from storage import members
from warehouse_modules import (EXPECTED, INITIAL, MODULE, NUMBER, ORIGIN, PROMISE, REFUSAL,
                               RELEASES, SUPPLIER, TARGET, TEST, TEXT, VIA, add, releases, signature)
from warehouse_orders import DAY, HOME, ORDERS, POINT, load, opened
from warehouse_store import create


CODE = "Код отправления"
UPDATED = "Обновлённая.sqlite"
INDEX = f"CREATE UNIQUE INDEX КодОтправления ON fact(v) WHERE p='{CODE}' AND ctx='()'"
NEXT = {"СП1": "СП2", "С1": "С2"}


def successor(first):
    """Полный текст нового выпуска. Все старые определения унаследованы без правок."""
    parent = first["выпуск"]
    require(parent in NEXT and first["модуль"] == "Склад" and CODE not in first["свойства"],
            "Неизвестная исходная версия склада")
    return {**first, "выпуск": NEXT[parent], "предыдущий": parent, "совместим с": [parent],
            "свойства": {**first["свойства"], CODE: [ORDERS, "Строки"]}}


def active(m):
    """В реестре остаётся история. У каждого модуля действует один выпуск."""
    current = {}
    for ref in releases(m):
        packet = json.loads(m.read(ref, TEXT))
        module = m.read(ref, MODULE)
        require(packet["выпуск"] == ref and packet["модуль"] == module and
                packet.get("предыдущий") == current.get(module), "Разрыв истории выпусков")
        current[module] = ref
    return list(current.values())


def compatible(packets):
    """Проверяем зависимости в целевом составе без обращения к списку старых выпусков."""
    available = set()
    for packet in packets:
        for version in packet["требует"]:
            require(version in available, f'Для {packet["выпуск"]} нужен выпуск {version}')
        available.add(packet["выпуск"])
        available.update(packet.get("совместим с", []))


def check_packet(m, packet):
    """Проверяем также действующие описания. Сохранённого JSON для этого мало."""
    ref = packet["выпуск"]
    require(json.loads(m.read(ref, TEXT)) == packet and
            m.read(ref, SUPPLIER) == packet["поставщик"], f"Изменился выпуск {ref}")
    for item in (*packet["категории"], *packet["свойства"], *packet.get("команды", {})):
        require(m.read(item, ORIGIN) == ref, f"Изменился источник описания «{item}»")
    for prop, types in packet["свойства"].items():
        require(signature(m, prop) == tuple(types), f"Изменилось назначение «{prop}»")
        require([m.read(prop, key) for key in (VIA, INITIAL)] ==
                packet.get("заполнение", {}).get(prop, [None, None]), "Изменилось заполнение")
    for cmd, spec in packet.get("команды", {}).items():
        require([m.read(cmd, p) for p in (TARGET, TEST, EXPECTED, REFUSAL, PROMISE)] ==
                [spec["изменить"], *spec["условие"], spec["отказ"], spec["обязательство"]],
                f"Изменилась команда «{cmd}»")


def schema(db):
    return {name: sql for name, sql in db.execute(
        "SELECT name,sql FROM sqlite_schema WHERE sql IS NOT NULL ORDER BY rowid")}


def reference(folder):
    """Доверенные файлы именно этой поставки. SQL разбирает SQLite в отдельной базе."""
    packets = [load(p) for p in sorted((folder / "Модули").glob("*.json"))]
    new = load(folder / "Обновление.json")
    # В каждом комплекте ровно одна папка заведующего с SQL и выпуском.
    script, = folder.glob("*/*.sql")
    data = [load(p) for p in script.parent.glob("*.json")]
    local, = [d for d in data if isinstance(d, dict) and "выпуск" in d]
    packets.append(local)
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(SCHEMA)
        base = schema(db)
        db.executescript(script.read_text(encoding="utf-8-sig"))
        rules = {k: v for k, v in schema(db).items() if k not in base}
    return packets, new, base["fact"], rules


def rebuild(m, table, rules):
    """Выполняется внутри одной транзакции. DROP TABLE удаляет её триггеры и индексы."""
    run = m.db.execute
    run("CREATE TEMP TABLE saved AS SELECT x,p,ctx,v FROM fact")
    run("DROP TABLE fact")
    run(table + " WITHOUT ROWID")
    run("INSERT INTO fact SELECT x,p,ctx,v FROM saved")
    require(not m.rows("SELECT * FROM temp.saved EXCEPT SELECT * FROM fact") and
            not m.rows("SELECT * FROM fact EXCEPT SELECT * FROM temp.saved"), "Изменились факты")
    run("DROP TABLE temp.saved")
    # Представление Б переживает удаление таблицы. Ограничения возвращаем после загрузки.
    remaining = schema(m.db)
    for name, sql in rules.items():
        if name not in remaining:
            run(sql)


def assign_code(m, order):
    day = m.read(order, DAY)
    require(day, f"Нет даты у заказа {order}")
    m.put(order, CODE, day.replace("-", "") + "-" + order)


def add_order(m, order, values):
    """При вводе новых заказов по-прежнему действует заполнение из поставки."""
    add(m, order, ORDERS, values)
    assign_code(m, order)


def find(m, code):
    rows = m.rows(f"SELECT x FROM fact WHERE p='{CODE}' AND ctx='()' AND v=?", code)
    require(len(rows) == 1, f"Заказ с кодом «{code}» не найден")
    return rows[0][0]


def update(m, packets, new, table, rules):
    old = [packet["выпуск"] for packet in packets]
    ref = new["выпуск"]
    target = [new, *packets[1:]]
    compatible(target)
    require(new == successor(packets[0]), "Не поддержан такой переход между выпусками")
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        done = ref in releases(m)
        require(releases(m) == old + ([ref] if done else []), "Другой состав установки")
        for packet in packets:
            check_packet(m, packet)
        before = schema(m.db)
        require(rules.items() <= before.items(), "Изменились SQL-правила заведующего")
        if not done:
            require(before["fact"] == table, "Изменилась таблица фактов")
            require("КодОтправления" not in before, "Имя индекса занято")
            for item in (ref, CODE):
                require(not m.rows("SELECT 1 FROM ref WHERE id=?", item), f"Занято имя «{item}»")
            rebuild(m, table, rules)
            m.register(ref, RELEASES)
            m.put(ref, MODULE, new["модуль"])
            m.put(ref, SUPPLIER, new["поставщик"])
            m.put(ref, NUMBER, len(old) + 1)
            m.put(ref, TEXT, json.dumps(new, ensure_ascii=False, sort_keys=True))
            m.prop(CODE, CODE, "Строки")
            m.assign(ORDERS, CODE)
            m.put(CODE, ORIGIN, ref)
            m.db.execute(INDEX)
            for order in members(m, ORDERS):
                assign_code(m, order)

        expected = {**before, "fact": table + " WITHOUT ROWID", "КодОтправления": INDEX}
        require(schema(m.db) == expected, "При обновлении потеряны объекты схемы")
        require(active(m) == [p["выпуск"] for p in target] and
                json.loads(m.read(ref, TEXT)) == new and m.read(ref, SUPPLIER) == new["поставщик"] and
                m.read(CODE, ORIGIN) == ref and signature(m, CODE) == (ORDERS, "Строки"),
                "Не подтверждён новый выпуск")
        for order in members(m, ORDERS):
            require(find(m, m.read(order, CODE)) == order, "Ошибка поиска по коду")
        require(m.rows("PRAGMA integrity_check") == [("ok",)] and
                not m.rows("PRAGMA foreign_key_check"), "Нарушена целостность базы")
    return not done


def main():
    parser = argparse.ArgumentParser(description="Обновление учебной копии склада и поиск отправлений")
    parser.add_argument("--db", type=Path, default=HOME / UPDATED, help="база для чтения")
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--out", type=Path, help="обновить копию в новом файле")
    actions.add_argument("--find", help="код отправления")
    args = parser.parse_args()
    try:
        if args.out:
            with opened(args.db, readonly=True) as source:
                create(source, args.out)
            with opened(args.out) as m:
                changed = update(m, *reference(HOME))
                print("Копия обновлена." if changed else "Копия уже этой версии.")
        with opened(args.out or args.db, readonly=True) as m:
            print("Действуют", " + ".join(active(m)))
            orders = [find(m, args.find)] if args.find else members(m, ORDERS)
            for order in orders:
                print(order, m.read(order, CODE), m.read(order, POINT))
    except (OSError, ValueError, sqlite3.Error) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
