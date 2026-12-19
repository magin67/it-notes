"""Опыты из первой части «Категорий и свойств». Python 3.10+, стандартная библиотека.

Каждый тест получает пустую БД SQLite в памяти. Даты записаны как ГГГГ-ММ-ДД.
Примеры независимы. У нормы две границы действия, у адреса только начало.
"""

import sqlite3
import unittest


class Example(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA foreign_keys = ON")


class Stock(Example):
    """Точное условие по складу имеет приоритет. ANY зарезервировано для правила."""

    def setUp(self):
        super().setUp()
        self.db.executescript("""
            CREATE TABLE rule (
                id TEXT PRIMARY KEY NOT NULL,
                product TEXT NOT NULL,
                warehouse TEXT NOT NULL,
                since TEXT NOT NULL,
                until TEXT,
                qty INTEGER NOT NULL CHECK (qty >= 0),
                CHECK (until IS NULL OR since < until)
            );
            INSERT INTO rule VALUES
                ('Р1', 'Т1', 'ANY',         '2026-06-01', '2026-07-01', 10),
                ('Р2', 'Т1', 'Северный',    '2026-06-01', '2026-07-15', 50),
                ('Р3', 'Т1', 'Выставочный', '2026-06-01', NULL,          0),
                ('Р4', 'Т1', 'ANY',         '2026-07-01', NULL,         12);
        """)

    def norm(self, product, warehouse, day):
        """Возвращает и число, и источник. None означает отсутствие нормы."""
        if not warehouse or warehouse == "ANY":
            raise ValueError("Нужен конкретный склад")
        rows = self.db.execute("""
            SELECT warehouse, qty, id FROM rule
            WHERE product = ? AND warehouse IN (?, 'ANY')
              AND since <= ? AND (until IS NULL OR ? < until)
        """, (product, warehouse, day, day))
        by_condition = {}
        for condition, qty, source in rows:
            if condition in by_condition:
                raise ValueError("Пересечение сроков для одного условия")
            by_condition[condition] = (qty, source)
        return by_condition.get(warehouse, by_condition.get("ANY"))

    def test_change_and_expiry(self):
        days = ["2026-06-30", "2026-07-01", "2026-07-15"]
        expected = {
            "Новый": [(10, "Р1"), (12, "Р4"), (12, "Р4")],
            "Северный": [(50, "Р2"), (50, "Р2"), (12, "Р4")],
            "Выставочный": [(0, "Р3"), (0, "Р3"), (0, "Р3")],
        }
        for warehouse, results in expected.items():
            self.assertEqual([self.norm("Т1", warehouse, d) for d in days], results)
        self.assertIsNone(self.norm("Т2", "Новый", days[0]))
        with self.assertRaises(ValueError):
            self.norm("Т1", None, days[0])

    def test_invisible_rule(self):
        def old_report():
            return [self.norm("Т1", w, "2026-06-19") for w in ("Северный", "Выставочный")]

        before = old_report()
        self.assertEqual(self.norm("Т1", "Новый", "2026-06-20"), (10, "Р1"))
        self.db.execute("DELETE FROM rule WHERE id = 'Р1'")
        self.assertEqual(old_report(), before)
        self.assertIsNone(self.norm("Т1", "Новый", "2026-06-20"))

    def test_explicit_ten(self):
        self.db.execute("INSERT INTO rule VALUES ('Р5','Т1','Новый','2026-06-20',NULL,10)")
        self.assertEqual(self.norm("Т1", "Новый", "2026-07-01"), (10, "Р5"))

    def test_ambiguous(self):
        self.db.execute("INSERT INTO rule VALUES ('Р5','Т1','ANY','2026-06-20',NULL,9)")
        with self.assertRaises(ValueError):
            self.norm("Т1", "Новый", "2026-06-20")


class Addresses(Example):
    """У владельца одна категория. Все свойства в этом опыте возвращают адрес."""

    def setUp(self):
        super().setUp()
        self.db.executescript("""
            CREATE TABLE address (
                id TEXT PRIMARY KEY NOT NULL,
                city TEXT NOT NULL,
                street TEXT NOT NULL,
                house INTEGER NOT NULL,
                UNIQUE (city, street, house)
            );
            CREATE TABLE owner (
                id TEXT PRIMARY KEY NOT NULL,
                category TEXT NOT NULL,
                UNIQUE (id, category)
            );
            CREATE TABLE address_property (
                id TEXT PRIMARY KEY NOT NULL,
                name TEXT NOT NULL
            );
            CREATE TABLE allowed (
                category TEXT NOT NULL,
                prop TEXT NOT NULL REFERENCES address_property(id),
                PRIMARY KEY (category, prop)
            );
            -- Оба внешних ключа используют одну и ту же категорию.
            CREATE TABLE assignment (
                owner_id TEXT NOT NULL,
                category TEXT NOT NULL,
                prop TEXT NOT NULL,
                since TEXT NOT NULL,
                address_id TEXT NOT NULL REFERENCES address(id),
                PRIMARY KEY (owner_id, prop, since),
                FOREIGN KEY (owner_id, category) REFERENCES owner(id, category),
                FOREIGN KEY (category, prop) REFERENCES allowed(category, prop)
            );
            INSERT INTO address VALUES
                ('А1', 'Лесной', 'Садовая', 7), ('А2', 'Лесной', 'Речная', 4),
                ('А3', 'Заречье', 'Садовая', 7), ('А4', 'Лесной', 'Садовая', 4);
            INSERT INTO owner VALUES
                ('Ф1', 'Физические лица'), ('Ф2', 'Физические лица'), ('О1', 'Организации');
            INSERT INTO address_property VALUES
                ('С1', 'Адрес проживания'), ('С2', 'Адрес регистрации');
            INSERT INTO allowed VALUES
                ('Физические лица', 'С1'), ('Физические лица', 'С2'), ('Организации', 'С2');
            INSERT INTO assignment VALUES
                ('Ф1', 'Физические лица', 'С1', '2026-06-01', 'А1'),
                ('Ф1', 'Физические лица', 'С1', '2026-07-01', 'А2'),
                ('Ф1', 'Физические лица', 'С2', '2026-06-01', 'А1'),
                ('О1', 'Организации',     'С2', '2026-06-01', 'А3');
        """)

    def add_delivery(self):
        self.db.executescript("""
            INSERT INTO address_property VALUES ('С3', 'Адрес доставки');
            INSERT INTO allowed VALUES ('Физические лица', 'С3'), ('Организации', 'С3');
            INSERT INTO assignment VALUES
                ('Ф1', 'Физические лица', 'С3', '2026-06-01', 'А4'),
                ('О1', 'Организации',     'С3', '2026-06-01', 'А3');
        """)

    def report(self, prop, day):
        """Ключи словаря — все допустимые владельцы. None — адрес пока не задан."""
        return dict(self.db.execute("""
            SELECT o.id, (
                SELECT a.address_id FROM assignment AS a
                WHERE a.owner_id = o.id AND a.prop = p.prop AND a.since <= ?
                ORDER BY a.since DESC LIMIT 1
            )
            FROM owner AS o JOIN allowed AS p ON p.category = o.category
            WHERE p.prop = ?
        """, (day, prop)))

    def test_new_property_same_schema(self):
        schema = "SELECT name, sql FROM sqlite_master WHERE type='table' ORDER BY name"
        before = self.db.execute(schema).fetchall()
        self.add_delivery()
        self.assertEqual(self.db.execute(schema).fetchall(), before)
        self.assertEqual(self.report("С3", "2026-07-01"), {"Ф1": "А4", "Ф2": None, "О1": "А3"})
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_move(self):
        self.add_delivery()
        for day, expected in [("2026-06-30", "А1"), ("2026-07-01", "А2")]:
            self.assertEqual(self.report("С1", day), {"Ф1": expected, "Ф2": None})
            self.assertEqual(self.report("С2", day)["Ф1"], "А1")
            self.assertEqual(self.report("С3", day)["Ф1"], "А4")

    def test_missing_addresses(self):
        self.add_delivery()
        for prop in ("С1", "С2", "С3"):
            report = self.report(prop, "2026-07-01")
            self.assertEqual({k for k, v in report.items() if v is None}, {"Ф2"})
        self.assertNotIn("О1", self.report("С1", "2026-07-01"))
        self.assertIsNone(self.report("С1", "2026-05-31")["Ф1"])

    def test_same_values_different_owners(self):
        # Сравниваем два состояния одной базы. Меняется только матрица применимости.
        self.add_delivery()
        self.db.execute("DELETE FROM assignment WHERE owner_id='Ф1' AND prop='С3'")
        read_all = "SELECT * FROM assignment ORDER BY owner_id, prop, since"
        before = self.db.execute(read_all).fetchall()
        self.assertEqual(self.report("С3", "2026-07-01"), {"Ф1": None, "Ф2": None, "О1": "А3"})
        self.db.execute("DELETE FROM allowed WHERE category='Физические лица' AND prop='С3'")
        self.assertEqual(self.db.execute(read_all).fetchall(), before)
        self.assertEqual(self.report("С3", "2026-07-01"), {"О1": "А3"})

    def test_key(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("INSERT INTO address VALUES ('А5', 'Лесной', 'Садовая', 7)")
        # При исключении любого атрибута из ключа в примере остаётся три разных пары.
        rows = self.db.execute("SELECT city, street, house FROM address").fetchall()
        self.assertEqual(len(set(rows)), 4)
        for i in range(3):
            self.assertEqual(len({r[:i] + r[i+1:] for r in rows}), 3)

    def test_structure_and_reference(self):
        self.add_delivery()
        expanded = self.db.execute("""
            SELECT a.owner_id, b.city, b.street, b.house FROM assignment AS a
            JOIN address AS b ON b.id = a.address_id WHERE a.prop = 'С3' ORDER BY a.owner_id
        """).fetchall()
        self.assertEqual(expanded, [("О1", "Заречье", "Садовая", 7), ("Ф1", "Лесной", "Садовая", 4)])
        lookup = "SELECT id FROM address WHERE city=? AND street=? AND house=?"
        for owner, *parts in expanded:
            rows = self.db.execute(lookup, parts).fetchall()
            self.assertEqual(rows, [(self.report("С3", "2026-06-01")[owner],)])

    def test_invalid_assignments(self):
        for row in [
            ("О1", "Организации", "С1", "2026-06-01", "А1"),    # Неприменимое свойство
            ("О1", "Физические лица", "С1", "2026-06-01", "А1"),  # Чужая категория
            ("Ф2", "Физические лица", "С1", "2026-06-01", "Т1"),  # Нет такого адреса
            ("Ф1", "Физические лица", "С1", "2026-07-01", "А3"),  # Занятое начало
        ]:
            with self.subTest(row=row), self.assertRaises(sqlite3.IntegrityError):
                self.db.execute("INSERT INTO assignment VALUES (?, ?, ?, ?, ?)", row)


if __name__ == "__main__":
    unittest.main()
