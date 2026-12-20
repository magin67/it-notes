"""Одна табличная часть для двух видов документов. Все изменения только в памяти."""

from contextlib import closing
from itertools import groupby
from pathlib import Path
import sqlite3

TYPES = {"Целое число": "INTEGER", "Строка": "TEXT"}
BASE = ("Владелец", "НомерСтроки", "Номенклатура", "Количество", "Цена")
NEW_KEY = ("Владелец", "Номенклатура", "Цена")
SERVICE, USER = "Служебный", "Пользовательский"
PLACE = "Грузовое место"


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
        for field in self.fields().values():
            self._protect(field["Код"])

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

    def bindings(self, property_name="Товары"):
        return dict(self.db.execute("""
            SELECT Владелец, УровеньСостава FROM ВладельцыСвойств
            WHERE Свойство = ? ORDER BY Владелец
        """, (property_name,)))

    def set_level(self, owner_type, level, property_name="Товары"):
        """Меняем назначение свойства целому виду документов, включая будущие документы."""
        if level not in (SERVICE, USER):
            raise ValueError("Неизвестный уровень состава.")
        with self.db:
            result = self.db.execute("""
                UPDATE ВладельцыСвойств SET УровеньСостава = ?
                WHERE Владелец = ? AND Свойство = ?
            """, (level, owner_type, property_name))
            if result.rowcount != 1:
                raise ValueError("Виду документа не назначено это свойство.")

    def fields(self, owner=None, property_name="Товары"):
        """Все необязательные поля или доступные данному документу. Метка однозначна в обоих составах."""
        allowed = None
        if owner is not None:
            allowed = {r[0] for r in self.db.execute(
                "SELECT Код FROM ДоступныеПоля WHERE Ссылка = ? AND Свойство = ?", (owner, property_name))}
        fields = {}
        for r in self.db.execute("""
                SELECT с.* FROM Составы с JOIN Атрибуты а USING (Код) ORDER BY а.rowid"""):
            label = r["Имя"].casefold()
            fields.setdefault(label, []).append(r)
        result = {}
        for group in fields.values():
            for r in group:
                name = r["Имя"] if len(group) == 1 else f"{r['Имя']} [{r['Источник'][0]}]"
                if allowed is None or r["Код"] in allowed:
                    result[name] = r
        return result

    def attributes(self):
        """Имена и типы пользовательских дополнений, включая временно исключённые."""
        return {r["Имя"]: r["Тип"] for r in self.fields().values() if r["Источник"] == USER}

    def set_active(self, name, active):
        """Исключение относится ко всему пользовательскому составу этого типа значения."""
        field = self.fields().get(name)
        if field is None:
            raise ValueError("Изменять можно только необязательные атрибуты.")
        with self.db:
            if active:
                self.db.execute("DELETE FROM Исключения WHERE Код = ?", (field["Код"],))
            else:
                self.db.execute("INSERT OR IGNORE INTO Исключения (Код) VALUES (?)", (field["Код"],))

    def _protect(self, code):
        """Защита при прямой вставке и изменении. Не трогаем старые скрытые значения."""
        col = quoted(code)
        literal = self.db.execute("SELECT quote(?)", (code,)).fetchone()[0]
        for op, event, guard in (
            ("add", "INSERT", f"NEW.{col} IS NOT NULL"),
            ("edit", f"UPDATE OF {col}", "1"),
        ):
            self.db.execute(f"""
                CREATE TRIGGER {quoted(op + '_' + code)} BEFORE {event} ON Товары
                WHEN {guard} AND NOT EXISTS (
                    SELECT 1 FROM ДоступныеПоля WHERE Ссылка = NEW.Владелец AND Свойство = 'Товары' AND Код = {literal}
                )
                BEGIN
                    SELECT RAISE(ABORT, 'Атрибут не входит в назначенный состав');
                END
            """)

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
            code = "П_" + name
            self.db.execute("INSERT INTO Атрибуты (Код, Имя, Источник, Тип) VALUES (?, ?, ?, ?)",
                            (code, name, USER, kind))
            self._add_column("Товары", code, kind)
            self._protect(code)
        return next(key for key, r in self.fields().items() if r["Код"] == code)

    def rows(self, owner, number=None):
        """В версии 1 пропущенный номер означает все строки данного владельца."""
        columns = list(BASE)
        if self.version == 2:
            columns.remove("НомерСтроки")
            if number is not None:
                raise ValueError("После свёртки номер строки больше не входит в регистр.")
        columns.append("Количество * Цена AS Сумма")
        for label, field in self.fields(owner).items():
            columns.append(f"{quoted(field['Код'])} AS {quoted(label)}")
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
            allowed = self.fields(key[0])
            for name, value in extra.items():
                if name not in allowed:
                    raise ValueError(f"Атрибут «{name}» не входит в состав для {key[0]}.")
                field = allowed[name]
                changes[field["Код"]] = parse_value(field["Тип"], value)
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
        field = self.fields("Н1").get(PLACE)
        if self.version != 1 or field is None or field["Тип"] != "Целое число":
            raise ValueError("В версии 1 для Н1 нужен доступный атрибут «Грузовое место» типа «Целое число».")
        with self.db:
            cur = self.db.execute("""
                UPDATE Товары SET "П_Грузовое место" = CASE НомерСтроки WHEN 1 THEN 12 ELSE 15 END
                WHERE Владелец = 'Н1' AND НомерСтроки IN (1, 2) AND "П_Грузовое место" IS NULL
            """)
            if cur.rowcount != 2:
                raise ValueError("Для примера нужны две пустые ячейки «Грузовое место» в первых строках Н1.")

    def _plan(self):
        """Группы и все коллизии по обоим документам, включая пары «пусто, заполнено»."""
        if self.version != 1:
            raise ValueError("Переход к версии 2 уже выполнен.")
        fields = self.fields()
        attrs = {f["Код"]: label for label, f in fields.items()}
        actual = tuple(r["name"] for r in self.db.execute("PRAGMA table_info(Товары)"))
        if set(actual) != {*BASE, *attrs}:
            raise ValueError("Колонки регистра расходятся с описанием. Перенос остановлен.")
        rows = self.db.execute("SELECT * FROM Товары ORDER BY Владелец, Номенклатура, Цена, НомерСтроки")
        result, conflicts = [], []
        for key, group in groupby(rows, lambda r: tuple(r[k] for k in NEW_KEY)):
            items = list(group)
            for name in attrs:
                if len({r[name] for r in items}) > 1:
                    cells = ", ".join(f"№ {r['НомерСтроки']} — {r[name]!r}" if r[name] is not None
                                      else f"№ {r['НомерСтроки']} — пусто" for r in items)
                    conflicts.append(f"{key[0]} · {key[1]} по {key[2]} руб. · «{attrs[name]}» ({cells})")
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
            attrs = {f["Код"]: f["Тип"] for f in self.fields().values()}
            for name, kind in attrs.items():
                self._add_column("Свод", name, kind)
            columns = ", ".join(quoted(n) for n in (*NEW_KEY, "Количество", *attrs))
            marks = ", ".join("?" for _ in range(4 + len(attrs)))
            self.db.executemany(f"INSERT INTO Свод ({columns}) VALUES ({marks})", rows)
            self.db.execute("DROP TABLE Товары")
            self.db.execute("ALTER TABLE Свод RENAME TO Товары")
            # Копируем в том числе неактуальные данные. Запрет новых записей включаем после переноса.
            for code in attrs:
                self._protect(code)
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
        field = model.add_attribute(PLACE, "Целое число")
        model.fill_example()
        for doc, kind in model.documents().items():
            print(f"\n{kind} → Товары · {model.bindings()[kind]} состав")
            show(model, doc)
        print("\nВозвращаем в пользовательский состав примечание и исключаем грузовое место")
        model.set_active("Примечание", True)
        model.set_active(field, False)
        model.edit(("Н1", 3), quantity=5)
        show(model, "Н1")
        try:
            model.upgrade()
        except MergeConflict as e:
            print("\nПеренос остановлен.", e)
        print("Версия", model.version, "· Вернём поле и исправим второе место на 12.")
        model.set_active(field, True)
        model.edit(("Н1", 2), extra={field: 12})
        model.upgrade()
        print("Новый детерминант —", ", ".join(model.key()))
        for doc in model.documents():
            show(model, doc)
