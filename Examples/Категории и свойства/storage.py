"""Опыт 20. Ключи, таблицы категорий и два размещения одних и тех же свойств.

python storage.py 8 --sql
python check_storage.py -v

Один срез в памяти. Обязательные атрибуты, целые, строки и ссылки из опыта 19.
У каждой установки своя копия базы для чтения. Синхронизации копий нет.
"""

import argparse
import sqlite3
from contextlib import closing
from dataclasses import dataclass

from self_description import Model, add_orders, add_reports, require, show


def members(m, c):
    return [x for (x,) in m.rows("SELECT x FROM member WHERE c=? ORDER BY x", c)]


def attribute(m, c, a, name, value_type):
    m.register(a, "Атрибуты")
    m.describe(a, c, name, value_type)


def add_storage(m):
    """Расширяем описание записями в имеющихся таблицах опыта 19."""
    with m.change():
        for c in ("Ключи", "Бессылочные категории", "Регистры-хранилища", "Установки"):
            m.category(c)
        attribute(m, "Ключи", "Кл.Категория", "Категория", "Категории")
        for c in ("Целые", "Строки", "Пустой контекст"):
            m.include(c, "Бессылочные категории")
        m.prop("Таблица", "Имя таблицы", "Строки")
        m.assign("Категории", "Таблица", "Установки")
        m.prop("Хранилище", "Хранилище значений", "Регистры-хранилища")
        for c in ("Категории", "Свойства"):
            m.assign(c, "Хранилище", "Установки")


def key(m, c, k, *attributes):
    """Ключ — именованная подкатегория атрибутов. Состав хранится в member."""
    m.category(k)
    m.include(k, "Ключи")
    m.field(k, "Кл.Категория", c)
    for a in attributes:
        m.include(a, k)


@dataclass(frozen=True)
class Column:
    attribute: str
    name: str
    value_type: str


@dataclass(frozen=True)
class Structure:
    referenced: bool
    columns: tuple[Column, ...]
    keys: tuple[tuple[str, ...], ...]


def describe(m, c):
    """В ключах храним ссылки на атрибуты. Порядок для воспроизводимости — по ссылке."""
    require(m.fits(c, "Категории"), f"{c} не является категорией")
    columns = tuple(Column(a, m.attr(a, "А.Имя"), m.attr(a, "А.Тип"))
                    for a in members(m, "Атрибуты") if m.attr(a, "А.Категория") == c)
    own = {col.attribute for col in columns}
    keys = []
    for k in members(m, "Ключи"):
        if m.attr(k, "Кл.Категория") != c:
            continue
        require(m.fits(k, "Категории"), f"Ключ {k} должен задавать набор атрибутов")
        parts = tuple(members(m, k))
        require(parts, f"Пустой ключ {k}")
        require(set(parts) <= own, f"Чужой атрибут в ключе {k} категории {c}")
        for other in keys:
            require(not (set(parts) <= set(other) or set(other) <= set(parts)),
                    f"Совпадающие или вложенные ключи категории {c}")
        keys.append(parts)
    referenced = not m.fits(c, "Бессылочные категории")
    require(referenced or keys, f"Для таблицы бессылочной категории {c} нужен ключ")
    return Structure(referenced, columns, tuple(keys))


def quote(name):
    require(name.strip() and "\0" not in name, "Недопустимое имя в SQLite")
    return '"' + name.replace('"', '""') + '"'


def create_table(c, structure, tables):
    """Одна политика SQLite для каталога со ссылкой и записи без ссылки."""
    clauses = []
    names = {}
    if structure.referenced:
        clauses.append('"Ссылка" TEXT NOT NULL PRIMARY KEY')
    for col in structure.columns:
        name = names[col.attribute] = quote(col.name)
        t = col.value_type
        if t == "Целые":
            spec = f"INTEGER NOT NULL CHECK (typeof({name}) = 'integer')"
        elif t == "Строки":
            spec = f"TEXT NOT NULL CHECK (typeof({name}) = 'text')"
        else:
            require(t in tables, f"Нет таблицы для ссылок на {t} из {c}")
            spec = f'TEXT NOT NULL REFERENCES {quote(tables[t])} ("Ссылка")'
        clauses.append(f"{name} {spec}")
    for i, parts in enumerate(structure.keys):
        constraint = "UNIQUE" if structure.referenced or i else "PRIMARY KEY"
        clauses.append(f"{constraint} ({', '.join(names[a] for a in parts)})")
    # Даже для единственного целочисленного ключа NULL не должен порождать новый номер.
    return f"CREATE TABLE {quote(tables[c])} (\n    " + ",\n    ".join(clauses) + "\n) WITHOUT ROWID"


def create_tables(m, tables):
    """Сначала создаём все таблицы, включая циклические ссылки, затем загружаем каталоги."""
    structures = {c: describe(m, c) for c in tables}
    for c, structure in structures.items():
        for col in structure.columns:
            t = col.value_type
            if t not in ("Целые", "Строки"):
                require(t in structures and structures[t].referenced,
                        f"Для {c}, {col.attribute} нужна ссылочная таблица {t}")
        m.db.execute(create_table(c, structure, tables))
    for c, structure in structures.items():
        if structure.referenced:
            params = ", ".join("?" for _ in range(1 + len(structure.columns)))
            m.db.executemany(f"INSERT INTO {quote(tables[c])} VALUES ({params})", (
                (x, *(m.attr(x, col.attribute) for col in structure.columns))
                for x in members(m, c)
            ))
    return structures
