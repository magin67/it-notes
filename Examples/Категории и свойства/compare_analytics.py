"""Проверка состава аналитики. Python 3.10+, стандартная библиотека.

При запуске создаёт только учебную базу SQLite в памяти. Сравниваем три
варианта SQL. Измеряем пакетное чтение с проверкой
заполнения полей. План счетов и данные синтетические.
"""
from __future__ import annotations

import itertools
import random
import sqlite3
import statistics
import sys
import time

FIELDS = ("bank", "party", "invoice", "warehouse", "product")
# 0 — поле неприменимо, 1 — обязательно, 2 — необязательно.
# Модель условий для опыта, без нормативных требований к реальным счетам.
SHAPES = {
    1: (1, 0, 0, 0, 0),
    2: (0, 1, 2, 0, 0),
    3: (0, 0, 0, 1, 1),
}
N = 120_000
RUNS = 11
COLUMNS = ", ".join(FIELDS)
BASE = "SELECT d.id FROM detail AS d"
LINK = " LEFT JOIN account AS a ON a.code=d.account"
SHAPE = " LEFT JOIN shape AS s ON s.id=a.shape"


def check(ok, message):
    if not ok:
        raise AssertionError(message)


def make_db(count):
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys=ON")
    rules = ", ".join(f"{f} INTEGER NOT NULL CHECK({f} IN (0,1,2))" for f in FIELDS)
    db.execute(f"CREATE TABLE shape(id INTEGER PRIMARY KEY, {rules})")
    db.execute("CREATE TABLE account(code INTEGER PRIMARY KEY, shape INTEGER NOT NULL REFERENCES shape(id))")
    db.execute(f"CREATE TABLE detail(id INTEGER PRIMARY KEY, account INTEGER NOT NULL, {COLUMNS})")
    db.executemany("INSERT INTO shape VALUES(?,?,?,?,?,?)", ((k, *v) for k, v in SHAPES.items()))
    keys = [51, 62, 10] + list(range(1001, 1001 + count - 3))
    accounts = {code: 1 + i % 3 for i, code in enumerate(keys)}
    db.executemany("INSERT INTO account VALUES(?,?)", accounts.items())

    def samples():
        # Одни и те же варианты заполнения в обоих опытах. Меняются коды счетов.
        rnd = random.Random(901)
        # Все подмножества пяти измерений, включая неизвестный счёт.
        for code in (51, 62, 10, -1):
            for vals in itertools.product((None, 42), repeat=len(FIELDS)):
                yield code, *vals
        for i in range(N - 4 * (2 ** len(FIELDS))):
            a = keys[rnd.randrange(300) % count]
            v = [i + 1 if kind == 1 or (kind == 2 and i % 2) else None
                 for kind in SHAPES[accounts[a]]]
            if i % 29 == 0:
                j = (i // 29) % len(FIELDS)
                v[j] = None if v[j] is not None else i + 1
            yield a, *v

    db.executemany(f"INSERT INTO detail(account,{COLUMNS}) VALUES(?,?,?,?,?,?)", samples())
    db.commit()
    return db, accounts


def generic_query():
    # Общий запрос читает условия в каждой строке после двух соединений.
    conditions = ["s.id IS NULL"]
    for field in FIELDS:
        conditions.append(f"(s.{field}=1 AND d.{field} IS NULL)")
        conditions.append(f"(s.{field}=0 AND d.{field} IS NOT NULL)")
    return BASE + LINK + SHAPE + " WHERE " + " OR ".join(conditions)


def specialize(db, by_shape):
    # Имена полей фиксированы. Из таблиц в текст разрешены лишь коды-целые.
    if by_shape:
        source = f"SELECT id,{COLUMNS} FROM shape ORDER BY id"
        sql = BASE + LINK + " WHERE CASE a.shape"
    else:
        source = f"SELECT a.code,{COLUMNS} FROM account a JOIN shape s ON s.id=a.shape ORDER BY a.code"
        sql = BASE + " WHERE CASE d.account"
    for key, *modes in db.execute(source):
        terms = []
        for field, mode in zip(FIELDS, modes):
            if mode == 1:
                terms.append(f"d.{field} IS NULL")
            elif mode == 0:
                terms.append(f"d.{field} IS NOT NULL")
        sql += f" WHEN {int(key)} THEN (" + (" OR ".join(terms) or "0") + ")"
    return sql + " ELSE 1 END"


def oracle(db, accounts, shapes):
    # Независимая проверка на множествах имён.
    allowed = {k: {f for f, v in zip(FIELDS, r) if v != 0} for k, r in shapes.items()}
    needed = {k: {f for f, v in zip(FIELDS, r) if v == 1} for k, r in shapes.items()}
    errors = set()
    for rid, acc, *values in db.execute("SELECT * FROM detail"):
        s = accounts.get(acc)
        present = {f for f, v in zip(FIELDS, values) if v is not None}
        if s is None or not needed[s] <= present <= allowed[s]:
            errors.add(rid)
    return errors


def invalid(db, sql):
    return {r[0] for r in db.execute(sql)}


def compare_queries(count):
    db, accounts = make_db(count)
    expected = oracle(db, accounts, SHAPES)
    queries = [generic_query(), specialize(db, False), specialize(db, True)]
    labels = ["Общая проверка", "Условие на счёт", "Условие на состав"]
    for label, q in zip(labels, queries):
        check(invalid(db, q) == expected, label)
    # Возвращаем одно число, чтобы не измерять передачу самого списка в Python.
    timed = [f"SELECT COUNT(*) FROM ({q})" for q in queries]
    for q in timed:
        check(db.execute(q).fetchone()[0] == len(expected), "Прогрев")
    ts = [[] for _ in queries]
    order = list(range(3))
    random.Random(21).shuffle(order)
    for i in range(RUNS):
        for j in order[i % 3:] + order[:i % 3]:
            start = time.perf_counter_ns()
            n = db.execute(timed[j]).fetchone()[0]
            elapsed = time.perf_counter_ns() - start
            check(n == len(expected), "Число ошибок")
            ts[j].append(elapsed / 1e6)
    print(f"\nСчетов {count}, составов {len(SHAPES)}, строк {N}, отклонено {len(expected)}")
    for label, t in zip(labels, ts):
        print(f"{label:23} медиана {statistics.median(t):7.2f} мс, минимум {min(t):7.2f}, максимум {max(t):7.2f}")
    # Переназначение одного счёта. В третьем варианте ссылка на состав читается во время запроса.
    db.execute("UPDATE account SET shape=2 WHERE code=51")
    reassigned = oracle(db, {**accounts, 51: 2}, SHAPES)
    check(invalid(db, queries[0]) == reassigned, "Общий запрос после переназначения")
    check(invalid(db, queries[1]) != reassigned, "Ожидалось устаревание кода на счёт")
    check(invalid(db, queries[2]) == reassigned, "Назначение должно читаться по ссылке")
    check(invalid(db, specialize(db, False)) == reassigned, "Обновление кода на счёт")
    db.rollback()
    # Меняется сам состав. Здесь уже устарели обе специализации.
    db.execute("UPDATE shape SET invoice=1 WHERE id=2")
    revised = oracle(db, accounts, {**SHAPES, 2: (0, 1, 1, 0, 0)})
    check(invalid(db, queries[0]) == revised, "Общий запрос после изменения состава")
    for j in (1, 2):
        check(invalid(db, queries[j]) != revised, "Ожидалось устаревание кода")
        check(invalid(db, specialize(db, j == 2)) == revised, "Пересборка")
    print("Смена назначения, смена состава и пересборка проверены.")
    db.close()


if __name__ == "__main__":
    print(f"Python {sys.version.split()[0]}, SQLite {sqlite3.sqlite_version}, повторов {RUNS}")
    for count in (3, 300):
        compare_queries(count)
