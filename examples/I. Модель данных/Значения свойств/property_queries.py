"""Запросы к свойствам. SQLite в памяти, 1 июня — 31 июля 2026 года.

python property_queries.py
python analytics_window.py --queries
"""

from contextlib import closing
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
import json
import sqlite3

import _value_paths
from analytics import Delivery, day_iso
from positions import Ledger, FIRST as OPEN_STOCK
from team import Team
from totals import LOG, PULSE, debt
from universe import Universe, ANY, NORM, LOT, COPIES, PRODUCTS

FIRST, LAST = "2026-06-01", "2026-07-31"
PARTNERS, PEOPLE, ORGS = "Контрагенты", "Физические лица", "Организации"
RULES, SETTINGS = "Указания", "Без владельца"
OWNER, STORE, BRANCH, METHOD = "Владелец", "Склад", "Филиал", "Способ"
DEBT, STOCK, ACTIVE, CHANGE = "Долг", "Остаток", "Актуальность", "Изменение"
CITY, AGE, HOME, ADDRESS = "Город", "Возраст", "Город проживания", "Адрес доставки"
OK, MISSING, OUTSIDE = "Задано", "Нет данных", "Неприменимо"
OPS = ("=", "<>", "<", "<=", ">", ">=")
EMPTY, FILLED, STATUS = "Нет значения", "Есть значение", "Состояние"


@dataclass(frozen=True)
class Field:
    kind: str
    source: str
    dims: tuple = ()
    additive: bool = False

    @property
    def numeric(self):
        return self.kind in ("руб.", "шт.", "лет", "ед.")


# Связь с владельцем определяет доступность, тип значения и контекст.
# У всех свойств в этом опыте есть «На дату». Изменению нужно ещё начало периода.
CATALOG = {
    PARTNERS: {DEBT: Field("руб.", "balance", additive=True),
               CITY: Field("Город", "partner"),
               CHANGE: Field("руб.", "balance", additive=True)},
    PEOPLE: {AGE: Field("лет", "team"), HOME: Field("Город", "team"),
             ADDRESS: Field("Адрес", "delivery")},
    ORGS: {ADDRESS: Field("Адрес", "delivery")},
    PRODUCTS: {STOCK: Field("шт.", "balance", (STORE,), True),
               NORM: Field("шт.", "rule", (STORE,)),
               LOT: Field("шт.", "rule", (STORE, METHOD)),
               CHANGE: Field("шт.", "balance", (STORE,), True)},
    RULES: {ACTIVE: Field("ед.", "balance", additive=True),
            CHANGE: Field("ед.", "balance", additive=True)},
    SETTINGS: {COPIES: Field("шт.", "rule")},
}
RESOURCES = {PARTNERS: DEBT, PRODUCTS: STOCK, RULES: ACTIVE}


@dataclass(frozen=True)
class Column:
    """Сравнение со значением другого свойства в той же строке."""
    name: str


@dataclass(frozen=True)
class Query:
    category: str
    owner: str | None           # ANY явно перечисляет владельцев. None — без владельца.
    day: str
    fields: tuple[str, ...]
    where: tuple = ()           # Условия (свойство, операция, число / текст / Column).
    context: tuple = ()         # Пары (измерение, значение). Пропущенное измерение раскрывается.
    start: str | None = None    # Обе даты периода включены.
    group_by: tuple | None = None  # () — один итог, None — без группировки.
    row_dims: tuple | None = None  # Измерения строки сверх владельца. () — только владелец.
    common_only: bool | None = None  # True — пересечение допустимых ключей, False — объединение.


@dataclass(frozen=True)
class Part:
    """Строки одного свойства при неполном контексте. Владелец известен из основной строки."""
    columns: tuple
    rows: tuple


@dataclass(frozen=True)
class Report:
    columns: tuple
    rows: tuple
    sql: str
    params: dict
    parts: tuple
    totals: dict

    def one(self):
        if len(self.rows) != 1:
            raise ValueError(f"Ожидалась одна строка, получено {len(self.rows)}")
        return self.rows[0]


def check_date(value):
    if not FIRST <= day_iso(value) <= LAST:
        raise ValueError("В опыте доступны даты с 1 июня по 31 июля 2026 года")
    return value


# Берём тот же набор рядов сразу на две границы. Если начало не запрошено,
# вторая дата отсутствует. Неполный интервал дочитываем после исправленного итога.
CUT = """
    SELECT b.owner, b.store, d.day,
           b.corrected + coalesce((
               SELECT sum(m.amount) FROM movement m
               WHERE m.series=b.id AND m.day>b.day AND m.day<=d.day
           ),0) AS value
    FROM dates d JOIN checkpoints b ON b.day=(
        SELECT max(day) FROM edge WHERE day<=d.day
    ) WHERE b.resource=:resource
"""
DIRECT = """
    SELECT s.owner, s.store, d.day,
           s.opening + coalesce((
               SELECT sum(m.amount) FROM movement m
               WHERE m.series=s.id AND m.day<=d.day
           ),0) AS value
    FROM dates d CROSS JOIN series s WHERE s.resource=:resource
"""
BALANCES = """
    WITH dates(day) AS (SELECT :day UNION ALL SELECT :before WHERE :before IS NOT NULL),
    cuts AS ({cut})
    SELECT owner, store,
           max(CASE WHEN day=:day THEN value END) AS amount,
           max(CASE WHEN day=:day THEN value END) -
           max(CASE WHEN day=:before THEN value END) AS change
    FROM cuts GROUP BY owner, store
"""


class Register:
    """Ряды трёх ресурсов. Входящий остаток плюс движения с начала опыта."""

    def __init__(self, db, rules, method):
        if method not in (LOG, PULSE):
            raise ValueError("Для сверки выберите журнал или амплитуды")
        self.db = db
        self.sql = BALANCES.format(cut=CUT if method == PULSE else DIRECT)
        db.executescript(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))
        with db, closing(debt()) as sample, closing(Ledger()) as ledger:
            for day, amount in sample.db.execute("SELECT day, amount FROM movement"):
                self._add(DEBT, "РиК", "", f"2026-06-{day:02d}", amount)
            self._add(DEBT, "Маяк", "", "2026-06-05", 60)
            self._add(DEBT, "Луч", "", "2026-06-10", 50)
            self._stock(ledger)
            self._activity(rules)
            db.execute("""
                INSERT INTO summary
                SELECT s.id, e.day, s.opening + coalesce((
                    SELECT sum(m.amount) FROM movement m
                    WHERE m.series=s.id AND m.day<=e.day
                ),0) FROM series s CROSS JOIN edge e
            """)

    def _stock(self, ledger):
        # В опыт попадают все допустимые сочетания, в том числе без движений.
        for r in ledger.report(OPEN_STOCK):
            if r["Счёт"] == "Запасы":
                self.db.execute("INSERT INTO series(resource,owner,store,opening) VALUES(?,?,?,?)",
                                (STOCK, r["Товар"], r["Склад"], r["Входящий"]))
        for day, product, store, amount in ledger.db.execute("""
                SELECT д.День, п.Товар, п.Склад, д.Дт-д.Кт
                FROM Движения д JOIN Позиции п ON п.Номер=д.Позиция WHERE п.Счёт='Запасы'
        """):
            self._add(STOCK, product, store, day, amount)

    def _activity(self, rules):
        # У каждого указания свой ряд. Совпадение периода ещё не означает выбора правила.
        for code, start, end in rules.db.execute("""
                SELECT Код, Начало, Конец FROM Сроки
                WHERE Свойство='Норма' AND Действует=1 ORDER BY Код
        """):
            owner = f"Р{code}"
            self.db.execute("INSERT INTO series(resource,owner,store,opening) VALUES(?,?,'',0)",
                            (ACTIVE, owner))
            self._add(ACTIVE, owner, "", start, 1)
            if end:
                self._add(ACTIVE, owner, "", end, -1)

    def _add(self, resource, owner, store, day, amount):
        row = self.db.execute("SELECT id FROM series WHERE resource=? AND owner=? AND store=?",
                              (resource, owner, store)).fetchone()
        if row is None:
            raise ValueError("Нет такого ряда движений")
        self.db.execute("INSERT INTO movement VALUES(?,?,?)", (row[0], day, amount))
        return row[0]

    def _pulse(self, series, edge, amount):
        self.db.execute("""
            INSERT INTO amplitude VALUES(?,?,?)
            ON CONFLICT(series,day) DO UPDATE SET amount=amount+excluded.amount
        """, (series, edge, amount))

    def post(self, resource, owner, day, amount, store=""):
        """Изменяем журнал, последний итог и пару амплитуд в одной транзакции."""
        check_date(day)
        if type(amount) is not int or (resource == STOCK and day < OPEN_STOCK):
            raise ValueError("Проверьте день и целую величину движения")
        with self.db:
            key = self._add(resource, owner, store, day, amount)
            self.db.execute("UPDATE summary SET amount=amount+? WHERE series=? AND day=?",
                            (amount, key, LAST))
            edge = self.db.execute("SELECT min(day) FROM edge WHERE day>=?", (day,)).fetchone()[0]
            if edge != LAST and amount:
                self._pulse(key, edge, amount)
                self._pulse(key, LAST, -amount)

    def settle(self, day):
        """Пересчитать одну границу для всех рядов, не меняя результата запросов."""
        check_date(day)
        with self.db:
            row = self.db.execute("SELECT min(day) FROM edge WHERE day>?", (day,)).fetchone()
            if not row[0] or not self.db.execute("SELECT 1 FROM edge WHERE day=?", (day,)).fetchone():
                raise ValueError("Нужна внутренняя граница хранения итогов")
            shifts = self.db.execute("""
                SELECT series, sum(amount) FROM amplitude WHERE day<=?
                GROUP BY series HAVING sum(amount)<>0
            """, (day,)).fetchall()
            for key, shift in shifts:
                self.db.execute("UPDATE summary SET amount=amount+? WHERE series=? AND day=?",
                                (shift, key, day))
                self._pulse(key, day, -shift)
                self._pulse(key, row[0], shift)


def state(field):
    return "Состояние · " + field


def quoted(name):
    # Названия проверены по каталогу. Значения всегда отдельно в параметрах.
    return '"' + name.replace('"', '""') + '"'


def common_dimensions(layouts, context):
    """Только свободные измерения, по которым определено каждое свойство."""
    return tuple(k for k in layouts[0] if context.get(k, ANY) == ANY
                 and all(k in layout for layout in layouts[1:])) if layouts else ()


def check_query(q, dimensions):
    if q.category not in CATALOG or not q.fields or len(set(q.fields)) != len(q.fields):
        raise ValueError("Укажите владельца и неповторяющиеся свойства")
    if (q.owner is None) != (q.category == SETTINGS) or q.owner == "":
        raise ValueError("Владелец не указан. Для всех владельцев выберите *")
    check_date(q.day)
    spec = CATALOG[q.category]
    needed = list(q.fields)
    for field, op, rhs in q.where:
        needed.append(field)
        if isinstance(rhs, Column):
            needed.append(rhs.name)
    needed = tuple(dict.fromkeys(needed + list(q.group_by or ())))
    context = dict(q.context)
    if len(context) != len(q.context):
        raise ValueError("Одно измерение контекста указано дважды")
    if any(f not in spec and f not in (OWNER, STORE, BRANCH, METHOD) for f in needed):
        raise ValueError("Есть свойство, неприменимое к этому владельцу")
    requested = tuple(f for f in needed if f in spec)
    if any(f not in spec for f in q.fields):
        raise ValueError("В списке результата укажите свойства")
    if CHANGE in requested:
        if q.start is None or check_date(q.start) > q.day:
            raise ValueError("Укажите начало периода не позже его конца")
    elif q.start is not None:
        raise ValueError("Начало периода применяется только к изменению")
    if STOCK in requested or (q.category == PRODUCTS and CHANGE in requested):
        if (q.start or q.day) < OPEN_STOCK:
            raise ValueError("Запасы в этом опыте известны с 20 июня")
    layouts = [dimensions(q.category, field, q.day) for field in requested]
    keys = tuple(dict.fromkeys(k for layout in layouts for k in layout))
    if any(not isinstance(value, str) or not value for value in context.values()):
        raise ValueError("Укажите значение измерения или *")
    if set(context) - set(keys) or any(f not in requested + (OWNER,) + keys for f in needed):
        raise ValueError("В контексте этого обращения нет такого измерения")
    common = common_dimensions(layouts, context)
    row_dims = common if q.row_dims is None else q.row_dims
    if len(set(row_dims)) != len(row_dims) or set(row_dims) - set(common):
        raise ValueError("В строке допустимы только общие незаданные измерения")
    fixed = tuple(k for k in keys if context.get(k, ANY) != ANY)
    parts = {}
    for field, layout in zip(requested, layouts):
        extra = tuple(k for k in layout if k not in row_dims and k not in fixed)
        if extra:
            parts[field] = extra
    for field, op, rhs in q.where:
        if field not in spec:
            raise ValueError("Условия на владельца и аналитику задаются в контексте")
        if field in parts and field not in q.fields:
            raise ValueError(f"Добавьте «{field}» в результат или уточните «{parts[field][0]}»")
        if isinstance(rhs, Column) and (field in parts or rhs.name in parts):
            part = field if field in parts else rhs.name
            raise ValueError(f"Для сравнения двух полей уточните «{parts[part][0]}»")
        if op in (EMPTY, FILLED):
            if rhs is not None:
                raise ValueError("Для проверки заполнения не нужно значение")
        elif op == STATUS:
            if not isinstance(rhs, str):
                raise ValueError("Нужно название состояния")
        elif op not in OPS:
            raise ValueError("Неизвестная операция сравнения")
        elif isinstance(rhs, Column):
            if rhs.name not in spec or spec[field].kind != spec[rhs.name].kind:
                raise ValueError("Для сравнения нужны свойства одного типа значения")
        elif not (type(rhs) is int if spec[field].numeric else isinstance(rhs, str)):
            raise ValueError(f"Проверьте тип значения поля «{field}»")
    if q.group_by is not None:
        if parts:
            raise ValueError("Перед группировкой разверните или исключите табличные части")
        if len(set(q.group_by)) != len(q.group_by) or set(q.fields) & set(q.group_by):
            raise ValueError("Проверьте поля группировки")
        if set(q.group_by) - {OWNER, CITY, *keys}:
            raise ValueError("Группировать можно по владельцу, городу и измерениям")
        if any(not spec[f].additive for f in q.fields):
            raise ValueError("Суммировать можно только накопительные ресурсы")
    return requested, (OWNER, *row_dims), fixed, parts


def names(columns):
    return ", ".join(map(quoted, columns))


def unpack(row, parts):
    """JSON нужен только для передачи нескольких строк из SQLite в одно поле."""
    if not parts:
        return row
    result = dict(row)
    for field, dims in parts.items():
        columns = (*dims, field)
        keys = (*columns, state(field))
        rows = tuple(dict(zip(keys, entry, strict=True)) for entry in json.loads(row[field]))
        result[field] = Part(columns, rows)
    return result


def detail_totals(q, rows, parts):
    """В итог входят применимые значения верхнего уровня по одному на ключ."""
    totals = {}
    if q.group_by is None:
        for f in q.fields:
            if f not in parts and CATALOG[q.category][f].additive:
                values = [r[f] for r in rows if r[state(f)] != OUTSIDE]
                totals[f] = sum(values) if values and None not in values else None
    return totals


class QueryBook:
    """Независимый учебный набор. Один вызов источника на весь срез."""

    def __init__(self, method=PULSE):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.team = Team()
        self.delivery = Delivery()
        self.rules = Universe()
        with self.delivery.db:
            self.delivery.db.executemany("INSERT INTO Владельцы VALUES (?,?)",
                                         [(p, PEOPLE) for p in ("Ф3", "Ф4")])
        self.register = Register(self.db, self.rules, method)

    def close(self):
        for source in (self.team, self.delivery, self.rules, self.db):
            source.close()

    def dimensions(self, category, field, day):
        spec = CATALOG[category][field]
        if spec.source == "delivery":
            # То же датированное назначение, по которому получает адрес опыт 9.
            row = self.delivery.db.execute("""
                SELECT Состав FROM Назначения WHERE Категория=? AND Свойство='С3'
                AND Начало<=? ORDER BY Начало DESC LIMIT 1
            """, (category, day)).fetchone()
            if row is None:
                raise ValueError("У этого владельца пока нет свойства «Адрес доставки»")
            return (BRANCH,) if row[0] == "Филиал, Дата" else ()
        return spec.dims

    def owners(self, category):
        if category in (PEOPLE, ORGS):
            return [k for k, v in self.delivery.labels("Владельцы").items() if v == category]
        if category == SETTINGS:
            return [SETTINGS]
        if category == PRODUCTS:
            return [r[0] for r in self.rules.db.execute(
                "SELECT DISTINCT Владелец FROM Назначения WHERE Владелец<>'' ORDER BY Владелец")]
        return [r[0] for r in self.db.execute(
            "SELECT DISTINCT owner FROM series WHERE resource=? ORDER BY owner", (RESOURCES[category],))]

    def options(self, key, day):
        if key == STORE:
            return self.rules.stores(day)
        if key == METHOD:
            return self.rules.methods()
        if key == BRANCH:
            return [r[0] for r in self.delivery.db.execute(
                "SELECT DISTINCT Филиал FROM Филиалы ORDER BY Филиал")]
        raise ValueError("Неизвестное измерение")

    def _slice(self, q, source, fields):
        """Другие опыты имеют собственные базы. Они выдают готовый срез по всем
        допустимым ключам, включая ключи с неизвестным значением.
        """
        if source == "team":
            for r in self.team.report(q.day):
                values = {AGE: r["years"], HOME: r["city"]}
                yield (r["id"],), tuple(values[f] for f in fields), None
        elif source == "delivery":
            categories = self.delivery.labels("Владельцы")
            for r in self.delivery.report(q.day):
                owner = r["Владелец"]
                if categories[owner] == q.category:
                    key = (owner, r["Филиал"]) if r["Филиал"] else (owner,)
                    yield key, (r["Адрес"],), None
        else:
            prop = fields[0]
            who = None if prop == COPIES else ANY
            for r in self.rules.report(q.day, who, prop):
                key = (r.owner,) + tuple(x for x in (r.warehouse, r.method) if x is not None)
                yield key, (r.value,), (r.status,)

    def _relation(self, q, source, fields, keys, alias, params):
        if source == "balance":
            resource = RESOURCES[q.category]
            params["resource"] = resource
            params["day"] = q.day
            params["before"] = ((date.fromisoformat(q.start) - timedelta(days=1)).isoformat()
                                if q.start else None)
            names = ["owner", "store"] if STORE in keys else ["owner"]
            names.extend("amount" if f == resource else "change" for f in fields)
            names.extend("'Задано'" for _ in fields)
            return "SELECT " + ", ".join(names) + " FROM (" + self.register.sql + ")"
        if source == "partner":
            return "SELECT name, city, 'Задано' FROM partner"

        # Только для небольших срезов из соседних примеров. В запрос передаются
        # значения, не выражения SQL. Действия над результатом выполняет SQLite.
        records, seen = [], set()
        for key, values, statuses in self._slice(q, source, fields):
            if key in seen or len(key) != len(keys):
                raise ValueError("Источник нарушил однозначность полного ключа")
            seen.add(key)
            statuses = statuses or tuple(MISSING if v is None else OK for v in values)
            marks = []
            for v in (*key, *values, *statuses):
                name = f"{alias}_{len(params)}"
                params[name] = v
                marks.append(":" + name)
            records.append("(" + ", ".join(marks) + ")")
        if not records:
            return "SELECT " + ", ".join(["NULL"] * (len(keys) + 2 * len(fields))) + " WHERE 0"
        return "VALUES " + ", ".join(records)

    def _slice_sql(self, q, requested, keys, fixed, parts, filters):
        """Сначала получаем не более одной строки на ключ от каждого источника.
        Иначе две независимые табличные части дадут произведение строк.
        """
        sources = {}
        for f in requested:
            source = CATALOG[q.category][f].source
            layout = self.dimensions(q.category, f, q.day)
            sources.setdefault((source, layout), []).append(f)

        ctes, params = [], {k: v for k, v in q.context if k in fixed}
        if q.owner != ANY:
            params["owner"] = q.owner
        columns = ["k." + quoted(k) for k in keys]
        columns.extend(f":{k} AS {quoted(k)}" for k in fixed)
        domains, joins = [], []
        for i, ((source, layout), fields) in enumerate(sources.items()):
            raw, alias = f"s{i}", f"r{i}"
            cols = (OWNER, *layout, *fields, *map(state, fields))
            body = self._relation(q, source, fields, (OWNER, *layout), raw, params)
            ctes.append(f"{raw}({names(cols)}) AS ({body})")

            scope = [f"{quoted(k)} = :{k}" for k in fixed if k in layout]
            if q.owner != ANY:
                scope.append('"Владелец" IS :owner')
            selected = f"SELECT * FROM {raw}"
            if scope:
                selected += " WHERE " + " AND ".join(scope)
            # У всех полей источника одинаковый состав аналитики.
            extra = parts.get(fields[0])
            if extra:
                selected += " ORDER BY " + names(keys + extra)
                # FILTER сохраняет ключ группы даже при пустой табличной части.
                # Два поля одного источника могут иметь разные отборы.
                arrays = []
                for f in fields:
                    items = names((*extra, f, state(f)))
                    selection = f"json_group_array(json_array({items}))"
                    if f in filters:
                        selection += f" FILTER (WHERE {filters[f]})"
                    arrays.append(f"{selection} AS {quoted(f)}")
                selected = (f"SELECT {names(keys)}, {', '.join(arrays)} FROM ({selected}) "
                            f"GROUP BY {names(keys)}")
            ctes.append(f"{alias} AS ({selected})")
            domains.append(f"SELECT {names(keys)} FROM {alias}")
            match = " AND ".join(f"k.{quoted(k)} IS {alias}.{quoted(k)}" for k in keys)
            joins.append(f"LEFT JOIN {alias} ON {match}")
            for f in fields:
                value = f"{alias}.{quoted(f)}"
                if extra:
                    columns.append(f"coalesce({value}, '[]') AS {quoted(f)}")
                else:
                    status = quoted(state(f))
                    columns.extend((value, f"coalesce({alias}.{status}, '{OUTSIDE}') AS {status}"))

        # Прежние плоские запросы по умолчанию используют общую область.
        common_only = q.common_only if q.common_only is not None else not parts
        combine = " INTERSECT " if common_only else " UNION "
        ctes.append("domain AS (" + combine.join(domains) + ")")
        body = f"SELECT {', '.join(columns)} FROM domain k " + " ".join(joins)
        ctes.append(f"{quoted(q.category)} AS ({body})")
        return ctes, params

    def query(self, q):
        requested, keys, fixed, parts = check_query(q, self.dimensions)
        where, nested, values = [], {}, {}
        for i, (field, op, rhs) in enumerate(q.where):
            conditions = nested.setdefault(field, []) if field in parts else where
            if op == STATUS:
                values[f"p{i}"] = rhs
                conditions.append(quoted(state(field)) + f" = :p{i}")
                continue
            if op in (EMPTY, FILLED):
                expr = "IS NULL" if op == EMPTY else "IS NOT NULL"
                if op == EMPTY:
                    conditions.append(quoted(state(field)) + f" NOT IN ('Коллизия', '{OUTSIDE}')")
            elif isinstance(rhs, Column):
                expr = op + " " + quoted(rhs.name)
            else:
                values[f"p{i}"] = rhs
                expr = op + f" :p{i}"
            conditions.append(quoted(field) + " " + expr)

        filters = {field: " AND ".join(terms) for field, terms in nested.items()}
        ctes, params = self._slice_sql(q, requested, keys, fixed, parts, filters)
        params.update(values)
        if q.group_by is None:
            cols = keys + fixed + q.fields
            selection = [quoted(c) for c in cols]
            selection.extend(quoted(state(f)) for f in q.fields if f not in parts)
            order = keys
        else:
            cols = q.group_by + q.fields + ("Строк",)
            selection = [quoted(c) for c in q.group_by]
            for f in q.fields:
                name = quoted(f)
                # Не выдаём частичную сумму за полный ответ.
                applicable = f"count(CASE WHEN {quoted(state(f))} <> '{OUTSIDE}' THEN 1 END)"
                selection.append(f"CASE WHEN count({name})={applicable} THEN sum({name}) END AS {name}")
            selection.append('count(*) AS "Строк"')
            order = q.group_by
        sql = "SELECT " + ", ".join(selection) + "\nFROM " + quoted(q.category)
        if where:
            sql += "\nWHERE " + " AND ".join(where)
        sort = ", ".join(map(quoted, order))
        if q.group_by:
            sql += "\nGROUP BY " + sort
        if sort:
            sql += "\nORDER BY " + sort

        statement = "WITH " + ",\n".join(ctes) + "\n" + sql
        rows = tuple(unpack(row, parts) for row in self.db.execute(statement, params))
        # В окне показываем внешний SELECT и применённые внутри среза отборы.
        for field, condition in filters.items():
            sql += f"\n-- Табличная часть «{field}» · FILTER (WHERE {condition})"
        return Report(cols, rows, sql, values, tuple(parts), detail_totals(q, rows, parts))


def render(row, field):
    if isinstance(row[field], Part):
        part = row[field]
        return " · ".join(" / ".join(render(r, c) for c in part.columns)
                          for r in part.rows) or "—"
    if row[field] is not None:
        return str(row[field])
    if field == OWNER:
        return "Без владельца"
    status = row[state(field)] if state(field) in row.keys() else MISSING
    return "—" if status == OUTSIDE else status


if __name__ == "__main__":
    with closing(QueryBook()) as book:
        debtors = Query(PARTNERS, ANY, "2026-06-10", (DEBT,), where=((DEBT, ">", 50),))
        for phase in ("До оплаты", "После оплаты", "После пересчёта"):
            if phase == "После оплаты":
                book.register.post(DEBT, "РиК", "2026-06-07", -30)
            elif phase == "После пересчёта":
                book.register.settle("2026-06-10")
            result = book.query(debtors)
            print(phase, [(r[OWNER], r[DEBT]) for r in result.rows])
        for query in (
            Query(PEOPLE, ANY, "2026-07-01", (AGE, HOME, ADDRESS)),
            Query(ORGS, ANY, "2026-07-01", (ADDRESS,)),
            Query(PRODUCTS, ANY, "2026-07-01", (STOCK, NORM),
                  where=((STOCK, "<", Column(NORM)),)),
            Query(PRODUCTS, "Т1", "2026-07-01", (STOCK, LOT), row_dims=(STORE,)),
            Query(RULES, ANY, "2026-07-01", (ACTIVE,), where=((ACTIVE, "=", 1),)),
        ):
            result = book.query(query)
            print(query.category, "·", *result.columns)
            for row in result.rows:
                print(*(render(row, f) for f in result.columns))
            for field, total in result.totals.items():
                print("Итого", field, total if total is not None else "—")
