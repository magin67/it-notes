"""Одна табличная часть для двух видов документов. Все изменения только в памяти."""

from contextlib import closing
from itertools import groupby
from pathlib import Path
import sqlite3

TYPES = {"Целое число": "INTEGER", "Строка": "TEXT"}
BASE = ("Владелец", "НомерСтроки", "Номенклатура", "Количество", "Цена")
NEW_KEY = ("Владелец", "Номенклатура", "Цена")


def quoted(name):
    """Имена колонок заключаем в кавычки. Значения передаём только параметрами."""
    return '"' + name.replace('"', '""') + '"'


def parse_value(kind, value):
    """Пустое поле снимает значение. Ноль и строка «0012» сохраняются."""
    if value is None or value == "":
        return None
    if kind == "Строка" and isinstance(value, str):
        return value
    if kind == "Целое число":
        if isinstance(value, str) and value.removeprefix("-").isdecimal() and len(value) <= 20:
            value = int(value)
        if type(value) is int and -(2**63) <= value < 2**63:
            return value
    raise ValueError(f"Требуется тип «{kind}».")


class MergeConflict(ValueError):
    """Нескольким старым строкам соответствует одна новая, но значения различны."""

    def __init__(self, conflicts):
        self.conflicts = conflicts
        super().__init__("\n".join(conflicts))


class DocumentLines:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        script = Path(__file__).with_name("document_lines.sql")
        self.db.executescript(script.read_text(encoding="utf-8-sig"))

    def close(self):
        self.db.close()

    @property
    def version(self):
        return self.db.execute("PRAGMA user_version").fetchone()[0]

    def key(self):
        info = self.db.execute("PRAGMA table_info(Товары)")
        return tuple(r["name"] for r in sorted(info, key=lambda x: x["pk"]) if r["pk"])

    def documents(self):
        return dict(self.db.execute("SELECT Ссылка, Вид FROM Документы ORDER BY Ссылка"))

    def attributes(self):
        return dict(self.db.execute("SELECT Имя, Тип FROM Расширения ORDER BY rowid"))

    def _add_column(self, table, name, kind):
        # Имя таблицы задаёт программа, тип выбирается из закрытого списка.
        col = quoted(name)
        datatype = TYPES[kind]
        self.db.execute(f"""ALTER TABLE {table} ADD COLUMN {col} {datatype}
            CHECK ({col} IS NULL OR typeof({col}) = '{datatype.lower()}')""")

    def add_attribute(self, name, kind):
        name = " ".join(name.split())
        if not (1 <= len(name) <= 40 and name[0].isalpha()
                and all(c.isalnum() or c in " _-" for c in name)):
            raise ValueError("Начните имя с буквы. Допустимы буквы, цифры, пробел, дефис и подчёркивание, до 40 знаков.")
        if kind not in TYPES:
            raise ValueError("Выберите тип из списка.")
        reserved = (*BASE, "Номер строки", "Сумма", "Свойство", "rowid", "oid", *self.attributes())
        if name.casefold() in {s.casefold() for s in reserved}:
            raise ValueError(f"Имя «{name}» уже занято.")
        if not self.db.execute("""
                SELECT 1 FROM Свойства с JOIN ТипыЗначений т ON т.Категория = с.ТипЗначения
                WHERE с.Имя = 'Товары' AND т.РасширениеРазрешено = 1""").fetchone():
            raise ValueError("Расширение состава атрибутов запрещено.")
        with self.db:
            self.db.execute("INSERT INTO Расширения (Имя, Тип) VALUES (?, ?)", (name, kind))
            self._add_column("Товары", name, kind)
        return name

    def rows(self, owner, number=None, *, service=False):
        """В версии 1 пропущенный номер означает все строки данного владельца."""
        columns = list(BASE)
        if self.version == 2:
            columns.remove("НомерСтроки")
            if number is not None:
                raise ValueError("После свёртки номер строки больше не входит в регистр.")
        columns.append("Количество * Цена AS Сумма")
        if not service:
            columns.extend(quoted(n) for n in self.attributes())
        sql = f"SELECT {', '.join(columns)} FROM Товары WHERE Владелец = ?"
        params = [owner]
        if number is not None:
            sql += " AND НомерСтроки = ?"
            params.append(number)
        sql += " ORDER BY " + ", ".join(self.key())
        return self.db.execute(sql, params).fetchall()

    def add_line(self, owner, product, quantity, price):
        """Служебная запись не перечисляет расширений. Их начальное значение — NULL."""
        with self.db:
            if self.version == 1:
                self.db.execute("""
                    INSERT INTO Товары (Владелец, Номенклатура, Количество, Цена, НомерСтроки)
                    SELECT ?, ?, ?, ?, coalesce(max(НомерСтроки), 0) + 1
                    FROM Товары WHERE Владелец = ?
                """, (owner, product, quantity, price, owner))
            else:
                self.db.execute("""
                    INSERT INTO Товары (Владелец, Номенклатура, Количество, Цена)
                    VALUES (?, ?, ?, ?)
                """, (owner, product, quantity, price))

    def edit(self, key, *, quantity=None, extra=None):
        """Служебный код передаёт только количество. Остальные поля остаются в записи."""
        changes = {}
        if quantity is not None:
            if type(quantity) is not int or not 1 <= quantity <= 1_000_000:
                raise ValueError("Количество должно быть целым числом от 1 до 1 000 000.")
            changes["Количество"] = quantity
        if extra:
            types = self.attributes()
            for field, value in extra.items():
                if field not in types:
                    raise ValueError(f"Неизвестный пользовательский атрибут «{field}».")
                changes[field] = parse_value(types[field], value)
        if not changes:
            return
        fields = ", ".join(quoted(n) + " = ?" for n in changes)
        where = " AND ".join(n + " = ?" for n in self.key())
        with self.db:
            cur = self.db.execute(f"UPDATE Товары SET {fields} WHERE {where}", (*changes.values(), *key))
            if cur.rowcount != 1:
                raise ValueError("Позиция не найдена.")

    def fill_example(self):
        """Заполняем только две пустые ячейки исходной накладной, либо ни одной."""
        if self.version != 1 or self.attributes().get("Грузовое место") != "Целое число":
            raise ValueError("Добавьте атрибут «Грузовое место» типа «Целое число» в версии 1.")
        with self.db:
            cur = self.db.execute("""
                UPDATE Товары SET "Грузовое место" = CASE НомерСтроки WHEN 1 THEN 12 ELSE 15 END
                WHERE Владелец = 'Н1' AND НомерСтроки IN (1, 2) AND "Грузовое место" IS NULL
            """)
            if cur.rowcount != 2:
                raise ValueError("Для примера нужны две пустые ячейки «Грузовое место» в первых строках Н1.")

    def _plan(self):
        """Группы и все коллизии по обоим документам, включая пары «пусто, заполнено»."""
        if self.version != 1:
            raise ValueError("Переход к версии 2 уже выполнен.")
        attrs = self.attributes()
        actual = tuple(r["name"] for r in self.db.execute("PRAGMA table_info(Товары)"))
        if actual != (*BASE, *attrs):
            raise ValueError("Колонки регистра расходятся с описанием. Перенос остановлен.")
        rows = self.db.execute("SELECT * FROM Товары ORDER BY Владелец, Номенклатура, Цена, НомерСтроки")
        result, conflicts = [], []
        for key, group in groupby(rows, lambda r: tuple(r[k] for k in NEW_KEY)):
            items = list(group)
            for name in attrs:
                if len({r[name] for r in items}) > 1:
                    cells = ", ".join(f"№ {r['НомерСтроки']} — {r[name]!r}" if r[name] is not None
                                      else f"№ {r['НомерСтроки']} — пусто" for r in items)
                    conflicts.append(f"{key[0]} · {key[1]} по {key[2]} руб. · «{name}» ({cells})")
            result.append((*key, sum(r["Количество"] for r in items), *(items[0][n] for n in attrs)))
        if conflicts:
            raise MergeConflict(conflicts)
        return result

    def upgrade(self):
        """Пример одной смены детерминанта. Проверка и замена таблицы в одной транзакции."""
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            rows = self._plan()
            self.db.execute("""
                CREATE TABLE Свод (
                    Владелец TEXT NOT NULL REFERENCES Документы(Ссылка),
                    Номенклатура TEXT NOT NULL CHECK (trim(Номенклатура) <> ''),
                    Цена INTEGER NOT NULL CHECK (typeof(Цена) = 'integer' AND Цена BETWEEN 0 AND 1000000000),
                    Количество INTEGER NOT NULL CHECK (typeof(Количество) = 'integer' AND Количество BETWEEN 1 AND 1000000),
                    PRIMARY KEY (Владелец, Номенклатура, Цена)
                ) WITHOUT ROWID
            """)
            attrs = self.attributes()
            for name, kind in attrs.items():
                self._add_column("Свод", name, kind)
            columns = ", ".join(quoted(n) for n in (*NEW_KEY, "Количество", *attrs))
            marks = ", ".join("?" for _ in range(4 + len(attrs)))
            self.db.executemany(f"INSERT INTO Свод ({columns}) VALUES ({marks})", rows)
            self.db.execute("DROP TABLE Товары")
            self.db.execute("ALTER TABLE Свод RENAME TO Товары")
            self.db.execute("PRAGMA user_version = 2")


def show(model, owner, **options):
    rows = model.rows(owner, **options)
    if rows:
        print(" | ".join(rows[0].keys()))
    for r in rows:
        print(" | ".join(str(v) if v is not None else "—" for v in r))


if __name__ == "__main__":
    with closing(DocumentLines()) as model:
        print("Свойство «Товары». Одна строка и вся табличная часть")
        show(model, "Н1", number=2)
        show(model, "Н1")
        field = model.add_attribute("Грузовое место", "Целое число")
        model.fill_example()
        model.edit(("Н1", 3), quantity=5)
        print("\nСлужебная проекция после исправления количества стульев")
        show(model, "Н1", service=True)
        print("\nПолные записи обоих документов")
        for doc in model.documents():
            show(model, doc)
        try:
            model.upgrade()
        except MergeConflict as e:
            print("\nПеренос остановлен.", e)
        print("Версия", model.version, "· Исправим второе место на 12 и повторим перенос.")
        model.edit(("Н1", 2), extra={field: 12})
        model.upgrade()
        print("Новый детерминант —", ", ".join(model.key()))
        for doc in model.documents():
            show(model, doc)
