"""Опыт 20. Ключи, таблицы категорий и два размещения одних и тех же свойств.

python storage.py 8 --sql
python check_storage.py -v

Один срез в памяти. Обязательные атрибуты, целые, строки и ссылки из опыта 19.
У каждой установки своя копия базы для чтения. Синхронизации копий нет.
"""

import argparse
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
    if not referenced:
        require(keys, f"Для таблицы бессылочной категории {c} нужен ключ")
        require(not members(m, c), f"В бессылочную категорию {c} включены ссылки")
    return Structure(referenced, columns, tuple(keys))


def quote(name):
    require(name.strip() and "\0" not in name, "Недопустимое имя в SQLite")
    return '"' + name.replace('"', '""') + '"'


def create_table(c, structure, tables):
    """Одна политика SQLite для каталога со ссылкой и записи без ссылки."""
    clauses = []
    names = {}
    columns = structure.columns
    if structure.referenced:
        clauses.append('"Ссылка" TEXT NOT NULL PRIMARY KEY')
    else:
        # При нескольких естественных ключах выбираем первый по ссылке на ключ.
        columns = sorted(columns, key=lambda col: col.attribute not in structure.keys[0])
    for col in columns:
        name = names[col.attribute] = quote(col.name)
        t = col.value_type
        if t in ("Целые", "Строки"):
            # Как у field.v в опыте 19, сохраняем тип входного значения.
            # При объявлении INTEGER SQLite сначала преобразовала бы '007' в 7.
            kind = "integer" if t == "Целые" else "text"
            spec = f"NOT NULL CHECK (typeof({name}) = '{kind}')"
        else:
            spec = f'TEXT NOT NULL REFERENCES {quote(tables[t])} ("Ссылка")'
        clauses.append(f"{name} {spec}")
    for i, parts in enumerate(structure.keys):
        constraint = "UNIQUE" if structure.referenced or i else "PRIMARY KEY"
        clauses.append(f"{constraint} ({', '.join(names[a] for a in parts)})")
    # Даже для единственного целочисленного ключа NULL не должен порождать новый номер.
    return f"CREATE TABLE {quote(tables[c])} (\n    " + ",\n    ".join(clauses) + "\n) WITHOUT ROWID"


def create_tables(m, tables):
    """Создание и начальное заполнение всех таблиц — одна транзакция."""
    require(not m.db.in_transaction, "Сначала завершите изменение описаний")
    structures = {c: describe(m, c) for c in tables}
    with m.db:
        m.db.execute("BEGIN")
        # Каталоги могут ссылаться друг на друга. Проверим ссылки при фиксации.
        m.db.execute("PRAGMA defer_foreign_keys = ON")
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


# Ниже — соглашение о переносе ответов из fact. По одному ключу нельзя узнать,
# какой из двух ссылочных атрибутов обозначает владельца, а какой — контекст.
# Используем устойчивые ссылки вида Х1.Владелец. Заголовки колонок можно менять.
PARTS = {"Владелец": "x", "Свойство": "p", "Контекст": "ctx", "Значение": "v"}


def routes(m, installation):
    result = {}
    for p in members(m, "Свойства"):
        h = m.read(p, "Хранилище", installation)
        if h is None:
            h = m.read(m.attr(p, "С.Тип"), "Хранилище", installation)
        if h is not None:
            result.setdefault(h, []).append(p)
    return result


def transfer(m, h, props, structure, table):
    """Переносим ответы и строим обратную проекцию на (x, p, ctx, v)."""
    ids = {f"{h}.{name}": part for name, part in PARTS.items()}
    require(not structure.referenced and all(col.attribute in ids for col in structure.columns),
            f"Неизвестный формат регистра {h}")
    fields = {ids[col.attribute]: col for col in structure.columns}
    require({"x", "v"} <= fields.keys(), f"В {h} нужны владелец и значение")
    determinant = {col.attribute for part, col in fields.items() if part != "v"}
    require(any(set(k) == determinant for k in structure.keys), f"Ключ {h} не определяет ответ")
    require("p" in fields or len(props) == 1, f"В {h} нельзя различить свойства")
    if "p" in fields:
        require(fields["p"].value_type == "Свойства", f"Неверный тип свойства в {h}")
    ctx_type = fields["ctx"].value_type if "ctx" in fields else "Пустой контекст"
    for p in props:
        require(m.attr(p, "С.Тип") == fields["v"].value_type, f"Неверный тип ответа {p} в {h}")
        for (t,) in m.rows("SELECT DISTINCT ctx_type FROM assignment WHERE p=?", p):
            require(t == ctx_type, f"Не совпадает контекст {p} и {h}")

    names = {part: quote(col.name) for part, col in fields.items()}
    insert = (f"INSERT INTO {quote(table)} ({', '.join(names.values())}) "
              f"SELECT {', '.join(names)} FROM остальные WHERE p=?")
    for p in props:
        m.db.execute(insert, (p,))
        m.db.execute("DELETE FROM остальные WHERE p=?", (p,))
    if "p" not in names:
        names["p"] = m.rows("SELECT quote(?)", props[0])[0][0]
    names.setdefault("ctx", "'()'")
    return f"SELECT {', '.join(names[part] for part in PARTS.values())} FROM {quote(table)}"


def snapshot(source, installation):
    """Меняем размещение только на отдельной копии. Старые read и report читают fact."""
    require(not source.db.in_transaction, "Сначала завершите изменение описаний")
    require(source.fits(installation, "Установки"), f"Неизвестная установка {installation}")
    source.validate()
    result = Model()
    try:
        source.db.backup(result.db)
        tables = {c: name for c in members(source, "Категории")
                  if (name := source.read(c, "Таблица", installation)) is not None}
        plan = routes(source, installation)
        structures = create_tables(result, tables)
        with result.db:
            result.db.execute("BEGIN")
            result.db.execute("ALTER TABLE fact RENAME TO остальные")
            queries = ["SELECT x, p, ctx, v FROM остальные"]
            for h, props in plan.items():
                require(h in tables, f"Не указана таблица {h} для {installation}")
                queries.append(transfer(result, h, props, structures[h], tables[h]))
            result.db.execute("CREATE VIEW fact AS\n" + "\nUNION ALL\n".join(queries))
            result.validate()
            sql = "SELECT x, p, ctx, v FROM fact ORDER BY x, p, ctx"
            require(result.rows(sql) == source.rows(sql), "Перенос изменил ответы")
        result.db.execute("PRAGMA query_only = ON")
        return result
    except Exception:
        result.db.close()
        raise


def add_counterparties(m):
    """Ссылочный детерминант из седьмой заметки. Владельцем может быть и физлицо."""
    with m.change():
        for c in ("Организации", "Физлица", "Владельцы", "Фирмы", "Контрагенты"):
            m.category(c)
        for x in ("О1", "О2", "О17"):
            m.register(x, "Организации")
        m.register("Ф17", "Физлица")
        for x in ("О1", "О2"):
            m.include(x, "Фирмы")
        for x in ("О17", "Ф17"):
            m.include(x, "Владельцы")
        attribute(m, "Контрагенты", "Кт.Владелец", "Владелец", "Владельцы")
        attribute(m, "Контрагенты", "Кт.Фирма", "Фирма", "Фирмы")
        key(m, "Контрагенты", "Контрагент фирмы", "Кт.Владелец", "Кт.Фирма")
        for x, owner, firm in (("К1", "О17", "О1"), ("К2", "О17", "О2"), ("К3", "Ф17", "О1")):
            m.register(x, "Контрагенты")
            m.field(x, "Кт.Владелец", owner)
            m.field(x, "Кт.Фирма", firm)


def register_storage(m, h, fields, parts):
    m.category(h)
    m.include(h, "Бессылочные категории")
    m.include(h, "Регистры-хранилища")
    for name, t in fields.items():
        attribute(m, h, f"{h}.{name}", name, t)
    key(m, h, f"Ключ {h}", *(f"{h}.{name}" for name in parts))


def example(second=7):
    m = Model()
    add_orders(m, second)
    add_reports(m)
    add_storage(m)
    add_counterparties(m)
    with m.change():
        # Для этого опыта требуем уникальность имени атрибута в пределах категории.
        key(m, "Атрибуты", "Атрибут по имени", "А.Категория", "А.Имя")
        attribute(m, "Заказы", "З.Код", "Код получения", "Строки")
        m.field("З1", "З.Код", "007")
        m.field("З2", "З.Код", "009")
        key(m, "Заказы", "Заказ по коду", "З.Код")
        register_storage(m, "Х1", {"Владелец": "Заказы", "Свойство": "Свойства",
                                    "Значение": "Целые"}, ("Владелец", "Свойство"))
        register_storage(m, "Х2", {"Владелец": "Заказы", "Значение": "Целые"}, ("Владелец",))
        register_storage(m, "Х3", {"Владелец": "Свойства", "Контекст": "Отчёты",
                                    "Значение": "Роли в отчёте"}, ("Владелец", "Контекст"))
        for u in ("У1", "У2"):
            m.register(u, "Установки")
            for c in ("Категории", "Атрибуты", "Свойства", "Заказы", "Отчёты",
                      "Роли в отчёте", "Владельцы", "Фирмы", "Контрагенты"):
                m.put(c, "Таблица", c, u)
            m.put("Х1", "Таблица", "Целые по заказам", u)
            m.put("Х3", "Таблица", "Роли свойств", u)
            m.put("Целые", "Хранилище", "Х1", u)
            m.put("Роль", "Хранилище", "Х3", u)
        m.put("Х2", "Таблица", "Количество по заказам", "У2")
        m.put("Количество", "Хранилище", "Х2", "У2")
    return m


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Опыт 20. Две установки по одному описанию.")
    parser.add_argument("second", nargs="?", type=int, default=7, help="количество в З2")
    parser.add_argument("--sql", action="store_true", help="показать созданные таблицы и представление")
    args = parser.parse_args()
    if args.second < 0:
        parser.error("Для опыта задайте неотрицательное количество")
    model = example(args.second)
    with closing(model.db):
        for k in members(model, "Ключи"):
            print(f"{model.attr(k, 'Кл.Категория')} — {k} ({', '.join(members(model, k))})")
        for u in members(model, "Установки"):
            print(f"\n{u}")
            copy = snapshot(model, u)
            with closing(copy.db):
                for c in members(model, "Категории"):
                    table = model.read(c, "Таблица", u)
                    if table is None:
                        continue
                    if args.sql:
                        print(copy.rows("SELECT sql FROM sqlite_master WHERE name=?", table)[0][0] + ";")
                    if model.fits(c, "Регистры-хранилища"):
                        rows = copy.db.execute(f"SELECT * FROM {quote(table)}")
                        print(f"\n{c}. {table}")
                        print("  " + " | ".join(col[0] for col in rows.description))
                        for row in rows:
                            print("  " + " | ".join(map(str, row)))
                if args.sql:
                    print(copy.rows("SELECT sql FROM sqlite_master WHERE name='fact'")[0][0] + ";")
                for form in ("Доставка", "Комплектация"):
                    show(copy, form)
