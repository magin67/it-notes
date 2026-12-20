"""Опыты из первой части «Категорий и свойств». Python 3.10+, стандартная библиотека.

Каждый тест получает пустую БД SQLite в памяти. Даты записаны как ГГГГ-ММ-ДД.
Примеры независимы. У нормы две границы действия, у адреса только начало.
В задаче о команде сравниваются возраст на дату, срок и возраст на старте.
В задаче о контрагентах проверяются оба направления регистра и свойства роли.
В табличных частях добавляем колонки и пробуем сменить детерминант.
"""

import sqlite3
import unittest

from counterparties import Counterparties
from document_lines import DocumentLines, MergeConflict, NEW_KEY, SERVICE, USER
from team import FILTERS, START, Team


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


class Categories(unittest.TestCase):
    """Опыт с возрастом, контекстом и составом команды."""

    def setUp(self):
        self.team = Team()
        self.addCleanup(self.team.close)

    def one(self, person="Ф1", day=START):
        return self.team.report(day, person)[0]

    def test_day_is_input_only(self):
        n = self.team.db.total_changes
        for day, age, group, variants in [
            ("2026-06-29", 13, "Младшая", (0, 0, 0)),
            ("2026-06-30", 13, "Младшая", (1, 1, 1)),
            ("2026-07-01", 14, "Старшая", (0, 0, 1)),
            ("2026-07-02", 14, "Старшая", (0, 0, 1)),
        ]:
            with self.subTest(day=day):
                r = self.one(day=day)
                self.assertEqual((r["years"], r["band"]), (age, group))
                self.assertEqual((r["daily"], r["recorded"], r["fixed"]), variants)
                self.assertEqual((r["listed"], r["until_day"], r["start_years"]), (1, "2026-07-01", 13))
        self.assertEqual(self.team.db.total_changes, n)

    def test_attribute_vs_stored_vs_derived(self):
        for day, local, young in [
            (START, ["Ф1", "Ф2"], ["Ф1", "Ф2", "Ф4"]),
            ("2026-07-01", ["Ф1"], ["Ф2", "Ф4"]),
            ("2026-07-02", ["Ф1"], ["Ф2"]),
        ]:
            self.assertEqual(self.team.members("male", day), (["Ф1", "Ф4"], ["Ф3"]))
            self.assertEqual(self.team.members("in_city", day), (local, ["Ф3"]))
            self.assertEqual(self.team.members("junior", day), (young, ["Ф3"]))
            self.assertEqual(self.team.members("listed", day), (["Ф1", "Ф3", "Ф4"], []))
        self.team.move("Ф2", "2026-07-01", "Ижевск")
        self.assertEqual(self.one("Ф2", "2026-07-02")["in_city"], 1)
        self.team.move("Ф2", "2026-07-03", None)
        self.assertIsNone(self.one("Ф2", "2026-07-03")["in_city"])
        self.assertEqual(self.one("Ф2", "2026-07-02")["in_city"], 1)

    def test_unknown_is_not_no(self):
        r = self.one("Ф3")
        for field in ("years", "band", "junior", "daily", "fixed", "until_day"):
            self.assertIsNone(r[field])
        self.assertEqual((r["listed"], r["recorded"]), (1, 0))
        self.team.edit("Ф3", birth=None, sex=None, listed=False)
        self.assertEqual(self.one("Ф3")["daily"], 0)
        self.team.edit("Ф3", birth="2015-03-20", sex="Мужской", listed=True)
        self.assertEqual(self.one("Ф3")["daily"], 1)
        self.assertEqual(self.one("Ф3")["recorded"], 0)
        self.team.issue_terms()
        self.assertEqual(self.one("Ф3")["recorded"], 1)

    def test_correction_can_restore_eligibility(self):
        day = "2026-07-01"
        self.team.edit("Ф1", birth="2012-07-02", sex="Мужской", listed=True)
        r = self.one(day=day)
        self.assertEqual((r["daily"], r["recorded"], r["fixed"]), (1, 0, 1))
        self.team.issue_terms()
        self.assertEqual(self.one(day=day)["recorded"], 1)
        self.assertEqual(self.one(day="2026-07-02")["recorded"], 0)

    def test_correction_can_invalidate_term(self):
        self.team.edit("Ф1", birth="2012-06-29", sex="Мужской", listed=True)
        r = self.one()
        self.assertEqual((r["daily"], r["recorded"], r["fixed"], r["violation"]), (0, 1, 0, 1))
        self.team.edit("Ф1", birth=None, sex="Мужской", listed=True)
        self.assertIsNone(self.one()["violation"])
        self.assertEqual(self.team.members("violation", START), ([], ["Ф1"]))
        self.team.issue_terms()
        self.assertIsNone(self.one()["until_day"])

    def test_rule_change(self):
        self.team.set_limit(13)
        self.assertEqual(self.team.members("violation", START), (["Ф1", "Ф4"], []))
        self.assertEqual(self.team.members("fixed", START), ([], ["Ф3"]))
        self.team.issue_terms()
        self.assertEqual(self.team.members("recorded", START), ([], []))
        self.team.set_limit(15)
        self.team.issue_terms()
        self.assertEqual(self.one()["until_day"], "2027-07-01")

    def test_point_query_and_enumeration(self):
        for day in (START, "2026-07-01", "2026-07-02"):
            rows = {r["id"]: self.one(r["id"], day) for r in self.team.report(day)}
            for field in FILTERS:
                known, unknown = self.team.members(field, day)
                for person, row in rows.items():
                    expected = None if person in unknown else int(person in known)
                    self.assertEqual(row[field], expected, (day, person, field))

    def test_february_29_and_age_zero(self):
        self.team.edit("Ф1", birth="2016-02-29", sex="Мужской", listed=True)
        self.team.issue_terms()
        self.assertEqual(self.one()["until_day"], "2030-03-01")
        for day, age in [("2016-02-28", None), ("2016-02-29", 0), ("2028-02-28", 11),
                         ("2028-02-29", 12), ("2030-02-28", 13), ("2030-03-01", 14)]:
            r = self.one(day=day)
            self.assertEqual(r["years"], age)
            self.assertEqual(r["junior"], int(age is not None and age < 14))

    def test_errors_leave_the_database_unchanged(self):
        before = self.team.report(START)
        for day in (None, "2026-02-29", "20260630", ""):
            with self.assertRaises(ValueError):
                self.team.report(day)
        for limit in (0, 100, -1, 1.5):
            with self.assertRaises(ValueError):
                self.team.set_limit(limit)
        with self.assertRaises(ValueError):
            self.team.edit("Ф1", birth="2012-02-30", sex=None, listed=False)
        with self.assertRaises(ValueError):
            self.team.report(START, "Ф9")
        with self.assertRaises(ValueError):
            self.team.members("x", START)
        self.assertEqual(self.team.report(START), before)


class Roles(unittest.TestCase):
    def setUp(self):
        self.model = Counterparties()
        self.addCleanup(self.model.close)
        self.db = self.model.db

    def test_round_trip(self):
        count = self.db.total_changes
        for ref, owner, firm in [("К1", "О17", "О1"), ("К2", "О17", "О2"), ("К3", "Ф17", "О1")]:
            self.assertEqual(self.model.lookup(owner, firm), ref)
            self.assertEqual(self.model.key(ref), (owner, firm))
        self.assertIsNone(self.model.lookup("Ф17", "О2"))
        self.assertEqual(self.db.total_changes, count)
        with self.assertRaises(ValueError):
            self.model.key("К4")

    def test_register_once(self):
        ref = self.model.register("Ф17", "О2")
        self.assertEqual(self.model.key(ref), ("Ф17", "О2"))
        self.assertEqual(self.model.register("Ф17", "О2"), ref)
        self.assertEqual(len(self.model.cards()), 4)
        self.assertEqual(self.model.fields(ref)["ФИО"], ("Ф17", "Иванов И. И."))
        self.assertEqual(self.model.fields(ref)["Лимит"], (ref, None))
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_keys_and_references(self):
        for owner, firm in [
            ("О17", "О1"), ("Ф17", "О1"), ("О999", "О1"), ("Ф999", "О1"),
            ("К1", "О1"), ("Ф17", "Ф17"), ("Ф17", "О17"), (None, "О1"), ("О17", None),
        ]:
            with self.subTest(owner=owner, firm=firm), self.assertRaises(sqlite3.IntegrityError):
                self.db.execute("INSERT INTO Контрагенты(Ссылка, Владелец, Фирма) VALUES ('К4', ?, ?)",
                                (owner, firm))
        for sql in [
            "UPDATE Контрагенты SET Фирма='О2' WHERE Ссылка='К3'",
            "DELETE FROM Физлица WHERE Ссылка='Ф17'",
            "DELETE FROM Организации WHERE Ссылка='О17'",
            "INSERT INTO Лимиты VALUES ('О17',99)",
        ]:
            with self.subTest(sql=sql), self.assertRaises(sqlite3.IntegrityError):
                self.db.execute(sql)

    def test_roles_and_owners(self):
        # При фиксированной фирме каждой ссылке соответствует отдельный владелец.
        self.assertEqual(self.model.counts("О1"), (2, 2))
        self.assertEqual(self.model.counts("О2"), (1, 1))
        self.assertEqual(self.model.counts(), (3, 2))
        before = self.model.owners()
        self.model.register("Ф17", "О2")
        self.assertEqual(self.model.counts("О2"), (2, 2))
        self.assertEqual(self.model.counts(), (4, 2))
        self.assertEqual(self.model.owners(), before)

    def test_owner_fields_in_one_firm(self):
        # Оба владельца имеют локальный номер 17, фирма у них одна.
        org = self.model.fields(self.model.lookup("О17", "О1"))
        person = self.model.fields(self.model.lookup("Ф17", "О1"))
        self.assertEqual(org["Наименование"], ("О17", "Вектор"))
        self.assertEqual(org["Сайт"], ("О17", "vector.example"))
        self.assertEqual(org["Отрасль"], ("О17", "Производство"))
        self.assertEqual(person["ФИО"], ("Ф17", "Иванов И. И."))
        self.assertEqual(person["Дата рождения"], ("Ф17", "1980-03-12"))
        self.assertNotIn("Дата рождения", org)
        self.assertNotIn("Отрасль", person)
        self.assertNotIn("Сайт", person)

    def test_shared_attributes_and_local_state(self):
        self.model.edit_owner("О17", "Вектор Плюс", "Торговля", "plus.example")
        self.model.edit_role("К1", None, 0)
        for ref, limit in [("К1", 0), ("К2", 250)]:
            data = self.model.fields(ref)
            self.assertEqual(data["Отрасль"], ("О17", "Торговля"))
            self.assertEqual(data["Сайт"], ("О17", "plus.example"))
            self.assertEqual(data["Представление"], ("О17", "Вектор Плюс"))
            self.assertEqual(data["Лимит"], (ref, limit))
        self.model.edit_role("К1", None, None)
        self.assertEqual(self.model.fields("К1")["Лимит"], ("К1", None))

    def test_explicit_presentation_even_if_equal(self):
        self.model.edit_role("К2", "Вектор", 250)
        self.model.edit_owner("О17", "Новое имя", "Торговля")
        self.assertEqual(self.model.fields("К2")["Представление"], ("К2", "Вектор"))
        self.assertEqual(self.model.fields("К2")["Наименование"], ("О17", "Новое имя"))
        self.model.edit_role("К2", None, 250)
        self.assertEqual(self.model.fields("К2")["Представление"], ("О17", "Новое имя"))
        self.model.edit_role("К3", "Покупатель 17", 30)
        self.assertEqual(self.model.fields("К3")["Представление"], ("К3", "Покупатель 17"))

    def test_role_fields(self):
        field = "Код фирмы на портале"
        card = "Номер карты лояльности"
        self.assertEqual(self.model.specific("К1"), {field: "А-15"})
        self.assertEqual(self.model.specific("К2"), {field: None})
        self.assertEqual(self.model.specific("К3"), {card: "0037"})
        self.model.edit_role("К2", None, 250, {field: "Б-12"})
        self.assertEqual(self.model.fields("К2")[field], ("К2", "Б-12"))
        self.assertEqual(self.model.fields("К1")[field], ("К1", "А-15"))
        for ref, bad in [("К3", field), ("К1", card)]:
            with self.assertRaises(sqlite3.IntegrityError):
                self.db.execute("INSERT INTO ЗначенияРоли VALUES (?, ?, '001')", (ref, bad))
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE ЗначенияРоли SET Контрагент='К1' WHERE Контрагент='К3'")

    def test_card_edit_is_atomic(self):
        before = self.model.fields("К1")
        with self.assertRaises(sqlite3.IntegrityError):
            self.model.save_card("К1", name="Новое имя", detail="Другая отрасль", site="new.example",
                                 presentation="Изменено", limit=1, specific={"Номер карты лояльности": "0045"})
        self.assertEqual(self.model.fields("К1"), before)
        self.assertEqual(self.model.fields("К2")["Представление"], ("О17", "Вектор"))


class Lines(unittest.TestCase):
    def setUp(self):
        self.model = DocumentLines()
        self.addCleanup(self.model.close)
        self.db = self.model.db
        self.place = "Грузовое место"

    def snapshot(self):
        return {doc: [dict(r) for r in self.model.rows(doc)] for doc in self.model.documents()}

    def extend(self):
        self.model.add_attribute(self.place, "Целое число")
        self.model.fill_example()

    def test_one_property_two_owners(self):
        assignments = self.db.execute("""
            SELECT Владелец, Свойство, ТипЗначения FROM ВладельцыСвойств
            JOIN Свойства ON Имя = Свойство ORDER BY Владелец
        """)
        self.assertEqual([tuple(r) for r in assignments], [
            ("Накладные", "Товары", "Товарная позиция"),
            ("Счета-фактуры", "Товары", "Товарная позиция"),
        ])
        self.assertEqual(len(self.model.rows("Н1")), 3)
        self.assertEqual(len(self.model.rows("СФ1")), 2)
        self.assertEqual(self.model.rows("Н1", 2)[0]["Сумма"], 200)
        self.assertEqual(self.model.rows("СФ1", 2)[0]["Сумма"], 120)
        self.assertEqual(self.model.rows("Н1", 7), [])
        with self.assertRaises(sqlite3.IntegrityError):
            self.model.add_line("Н99", "Шкаф", 1, 200)

    def test_physical_extension_and_projection(self):
        before = self.snapshot()
        self.extend()
        self.assertEqual(self.model.key(), ("Владелец", "НомерСтроки"))
        column = self.db.execute("PRAGMA table_info(Товары)").fetchall()[-1]
        self.assertEqual(tuple(column)[1:], ("П_" + self.place, "INTEGER", 0, None, 0))
        for doc, original in before.items():
            rows = self.model.rows(doc)
            self.assertEqual([{k: r[k] for k in original[0]} for r in rows], original)
        self.model.edit(("Н1", 1), quantity=5)
        self.assertEqual(self.model.rows("Н1", 1)[0]["Сумма"], 500)
        self.assertEqual(self.model.rows("Н1", 1)[0][self.place], 12)
        self.assertNotIn(self.place, self.model.rows("СФ1", 1)[0].keys())
        self.model.add_line("Н1", "Шкаф", 1, 200)
        self.assertIsNone(self.model.rows("Н1", 4)[0][self.place])

    def test_two_projections_of_one_storage(self):
        self.extend()
        self.assertEqual(self.model.bindings(), {"Накладные": USER, "Счета-фактуры": SERVICE})
        self.assertNotIn("Примечание", self.model.rows("Н1")[0].keys())
        self.assertEqual(self.model.rows("СФ1")[0]["Примечание"], "По накладной Н1")
        with self.assertRaises(ValueError):
            self.model.edit(("СФ1", 1), quantity=8, extra={self.place: 9})
        self.assertEqual(self.model.rows("СФ1")[0]["Количество"], 4)
        self.model.set_level("Счета-фактуры", USER)
        self.assertIsNone(self.model.rows("СФ1")[0][self.place])
        self.model.edit(("СФ1", 1), extra={self.place: 9})
        self.model.set_level("Счета-фактуры", SERVICE)
        self.model.edit(("СФ1", 1), quantity=6)
        self.model.set_level("Счета-фактуры", USER)
        self.assertEqual(self.model.rows("СФ1")[0][self.place], 9)
        self.assertEqual(self.model.rows("Н1")[0][self.place], 12)

    def test_level_depends_on_both_owner_and_property(self):
        self.extend()
        other = "Возвратная тара"
        with self.db:
            self.db.execute("INSERT INTO Свойства VALUES (?, 'Товарная позиция')", (other,))
            self.db.execute("INSERT INTO ВладельцыСвойств VALUES ('Накладные', ?, ?)", (other, SERVICE))
        self.assertIn(self.place, self.model.fields("Н1"))
        self.assertNotIn(self.place, self.model.fields("Н1", other))
        self.model.set_level("Накладные", SERVICE)
        self.model.set_level("Накладные", USER, other)
        self.assertIn(self.place, self.model.fields("Н1", other))
        self.assertNotIn(self.place, self.model.fields("Н1"))
        self.assertEqual(self.model.bindings(other), {"Накладные": USER})
        with self.assertRaises(sqlite3.IntegrityError), self.db:
            self.db.execute("""UPDATE Товары SET "П_Грузовое место"=1 WHERE Владелец='Н1'""")
        with self.assertRaises(ValueError):
            self.model.set_level("Счета-фактуры", USER, other)

    def test_level_belongs_to_the_owner_category(self):
        self.extend()
        with self.db:
            self.db.execute("INSERT INTO Документы VALUES ('Н2', 'Накладные')")
        self.model.add_line("Н2", "Стол", 1, 100)
        self.model.set_level("Накладные", SERVICE)
        for doc in ("Н1", "Н2"):
            self.assertNotIn(self.place, self.model.rows(doc)[0].keys())
            self.assertIn("Примечание", self.model.rows(doc)[0].keys())
        self.model.set_level("Накладные", USER)
        self.assertEqual(self.model.rows("Н1")[0][self.place], 12)
        self.assertIsNone(self.model.rows("Н2")[0][self.place])
        self.assertNotIn(self.place, self.model.rows("СФ1")[0].keys())
        with self.assertRaises(ValueError):
            self.model.set_level("Н1", SERVICE)
        with self.assertRaises(ValueError):
            self.model.set_level("Накладные", "Полный")

    def test_exclusion_is_reversible_and_shared(self):
        self.extend()
        self.model.set_active("Примечание", True)
        self.assertEqual(self.model.rows("Н1")[0]["Примечание"], "До обеда")
        self.model.edit(("Н1", 1), extra={"Примечание": "Первая"})
        self.model.set_active("Примечание", False)
        self.assertNotIn("Примечание", self.model.rows("Н1")[0].keys())
        self.assertIn("Примечание", self.model.rows("СФ1")[0].keys())
        self.model.set_level("Счета-фактуры", USER)
        self.model.set_active(self.place, False)
        for doc in self.model.documents():
            self.assertNotIn(self.place, self.model.rows(doc)[0].keys())
        self.model.set_active("Примечание", True)
        self.assertEqual(self.model.rows("Н1")[0]["Примечание"], "Первая")
        self.assertEqual(self.model.rows("СФ1")[0]["Примечание"], "По накладной Н1")
        for field in ("Количество", "Сумма", "Владелец", "НомерСтроки", "Цена"):
            with self.assertRaises(ValueError):
                self.model.set_active(field, False)

    def test_hidden_values_still_block_merge(self):
        self.extend()
        self.model.set_active(self.place, False)
        self.model.edit(("Н1", 1), quantity=3)
        with self.assertRaisesRegex(MergeConflict, "№ 1 — 12, № 2 — 15"):
            self.model.upgrade()
        self.assertEqual(self.model.version, 1)
        self.assertNotIn(self.place, self.model.rows("Н1")[0].keys())
        self.model.set_active(self.place, True)
        self.model.edit(("Н1", 2), extra={self.place: 12})
        self.model.set_active(self.place, False)
        self.model.upgrade()
        self.assertNotIn(self.place, self.model.rows("Н1")[0].keys())
        self.model.set_active(self.place, True)
        self.model.set_active("Примечание", True)
        row = self.model.rows("Н1")[0]
        self.assertEqual((row[self.place], row["Примечание"], row["Количество"]), (12, "До обеда", 5))
        self.assertEqual(self.model.bindings()["Счета-фактуры"], SERVICE)

    def test_db_rejects_inactive_writes(self):
        self.model.add_attribute(self.place, "Целое число")
        for version in (1, 2):
            for sql in [
                """UPDATE Товары SET "П_Грузовое место"=1 WHERE Владелец='СФ1'""",
                "UPDATE Товары SET С_Примечание=NULL WHERE Владелец='Н1'",
            ]:
                with self.subTest(version=version, sql=sql), self.assertRaises(sqlite3.IntegrityError), self.db:
                    self.db.execute(sql)
            if version == 1:
                with self.assertRaises(sqlite3.IntegrityError), self.db:
                    self.db.execute("""INSERT INTO Товары
                        (Владелец, НомерСтроки, Номенклатура, Количество, Цена, "П_Грузовое место")
                        VALUES ('СФ1', 3, 'Стул', 1, 30, 7)""")
                self.model.upgrade()

    def test_same_title_different_columns(self):
        user_note = self.model.add_attribute("Примечание", "Строка")
        self.assertEqual(user_note, "Примечание [П]")
        self.model.set_active("Примечание [С]", True)
        for n in (1, 2):
            self.model.edit(("Н1", n), extra={user_note: "Из расширения"})
        self.model.upgrade()
        row = self.model.rows("Н1")[0]
        self.assertEqual((row["Примечание [С]"], row[user_note]), ("До обеда", "Из расширения"))
        self.assertNotIn(user_note, self.model.rows("СФ1")[0].keys())
        self.model.set_active("Примечание [С]", False)
        self.assertIn(user_note, self.model.rows("Н1")[0].keys())

    def test_only_optional_non_key_fields(self):
        self.extend()
        for name in ("", "Владелец", "цЕнА", "Номер строки", "Сумма", "Грузовое  место", 'a"b', "№"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.model.add_attribute(name, "Строка")
        with self.assertRaises(ValueError):
            self.model.add_attribute("Серия", "Строка PRIMARY KEY")
        with self.assertRaises(ValueError):
            self.model.edit(("Н1", 1), extra={"НомерСтроки": 2})
        with self.db:
            self.db.execute("UPDATE ТипыЗначений SET РасширениеРазрешено = 0")
        with self.assertRaises(ValueError):
            self.model.add_attribute("Серия", "Строка")
        self.assertEqual(self.model.attributes(), {self.place: "Целое число"})

    def test_atomic_column_creation(self):
        # Имитируем ошибку изменения таблицы уже после записи описания.
        self.db.execute("ALTER TABLE Товары ADD COLUMN П_Серия TEXT")
        with self.assertRaises(sqlite3.OperationalError):
            self.model.add_attribute("Серия", "Строка")
        self.assertEqual(self.model.attributes(), {})
        with self.assertRaisesRegex(ValueError, "расходятся"):
            self.model.upgrade()
        self.assertEqual(self.model.version, 1)

    def test_invalid_values_and_repeat_example(self):
        self.extend()
        before = self.snapshot()
        for bad in (1.2, "АБ", True, 2**64):
            with self.subTest(value=bad), self.assertRaises(ValueError):
                self.model.edit(("Н1", 1), quantity=6, extra={self.place: bad})
        with self.assertRaises(ValueError):
            self.model.fill_example()
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("""UPDATE Товары SET "П_Грузовое место" = 'текст'""")
        self.assertEqual(self.snapshot(), before)

    def test_conflict_blocks_every_document(self):
        self.extend()
        self.model.add_attribute("Комментарий", "Строка")
        self.model.edit(("Н1", 1), extra={"Комментарий": "Только эта строка"})
        self.model.set_level("Счета-фактуры", USER)
        self.model.add_line("СФ1", "Стол", 1, 100)
        self.model.set_active("Примечание", True)
        self.model.edit(("СФ1", 3), extra={"Примечание": "По накладной Н1"})
        self.model.edit(("СФ1", 3), extra={self.place: 0})
        before = self.snapshot()
        with self.assertRaises(MergeConflict) as error:
            self.model.upgrade()
        self.assertEqual(len(error.exception.conflicts), 3)
        self.assertIn("№ 1 — 12, № 2 — 15", str(error.exception))
        self.assertIn("СФ1", str(error.exception))
        self.assertIn("№ 1 — пусто, № 3 — 0", str(error.exception))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.model.version, 1)

    def test_merge_and_further_edits(self):
        self.extend()
        self.model.add_attribute("Партия", "Строка")
        for i in (1, 2):
            self.model.edit(("Н1", i), extra={self.place: 12, "Партия": "0012"})
        self.model.set_level("Счета-фактуры", USER)
        self.model.edit(("СФ1", 1), extra={self.place: 0})
        self.model.upgrade()
        self.assertEqual(self.model.key(), NEW_KEY)
        self.assertEqual(self.model.version, 2)
        self.assertEqual(len(self.model.rows("Н1")), 2)
        row = self.model.rows("Н1")[0]
        self.assertEqual((row["Сумма"], row[self.place], row["Партия"]), (400, 12, "0012"))
        self.assertEqual(self.model.rows("СФ1")[0][self.place], 0)
        self.model.set_level("Накладные", SERVICE)
        self.assertNotIn(self.place, self.model.rows("Н1")[0].keys())
        self.model.set_level("Накладные", USER)
        self.model.add_attribute("Автор", "Строка")
        self.model.edit(("Н1", "Стол", 100), quantity=1, extra={"Автор": "Иванов"})
        self.assertEqual(self.model.rows("Н1")[0][self.place], 12)
        self.assertEqual(self.model.rows("Н1")[0]["Автор"], "Иванов")
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])
        with self.assertRaises(sqlite3.IntegrityError):
            self.model.add_line("Н1", "Стол", 1, 100)
        with self.assertRaises(ValueError):
            self.model.rows("Н1", number=1)

    def test_zero_and_absence(self):
        self.model.add_attribute(self.place, "Целое число")
        self.model.edit(("Н1", 2), extra={self.place: 0})
        with self.assertRaises(MergeConflict):
            self.model.upgrade()
        self.model.edit(("Н1", 2), extra={self.place: ""})
        self.model.upgrade()
        self.assertIsNone(self.model.rows("Н1")[0][self.place])

    def test_new_price_keeps_both_positions(self):
        self.model.add_line("Н1", "Стол", 2, 90)
        self.model.upgrade()
        self.assertEqual([(r["Цена"], r["Количество"]) for r in self.model.rows("Н1")
                          if r["Номенклатура"] == "Стол"], [(90, 2), (100, 4)])

    def test_rollback_of_table_rebuild(self):
        self.model.edit(("Н1", 1), quantity=1_000_000)
        before = self.snapshot()
        with self.assertRaises(sqlite3.IntegrityError):
            self.model.upgrade()
        self.assertEqual(self.model.version, 1)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.db.execute("PRAGMA table_info(Свод)").fetchall(), [])
        self.model.edit(("Н1", 1), quantity=1)
        self.model.upgrade()
        self.assertEqual(self.model.version, 2)


if __name__ == "__main__":
    unittest.main()
