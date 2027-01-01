"""Опыт 20. Что задаёт ключ, как проверить созданные таблицы и восстановить ответы."""

import sqlite3
import unittest

import _description_paths
from self_description import Model, orders, report
from storage import (add_storage, attribute, create_tables, describe, example, key,
                     members, routes, snapshot)


class Keys(unittest.TestCase):
    def setUp(self):
        self.m = Model()
        self.addCleanup(self.m.db.close)
        self.schema = self.m.rows("SELECT name, sql FROM sqlite_master ORDER BY name")
        add_storage(self.m)

    def cells(self):
        m = self.m
        with m.change():
            m.category("Ячейки")
            m.include("Ячейки", "Бессылочные категории")
            attribute(m, "Ячейки", "Я.П", "Пункт", "Строки")
            attribute(m, "Ячейки", "Я.Н", "Номер", "Целые")
            attribute(m, "Ячейки", "Я.К", "Код", "Строки")

    def test_key_is_a_category_of_attributes(self):
        m = self.m
        self.cells()
        with m.change():
            key(m, "Ячейки", "По номеру", "Я.П", "Я.Н")
        self.assertEqual(m.rows("SELECT name, sql FROM sqlite_master ORDER BY name"), self.schema)
        self.assertTrue(m.fits("По номеру", "Категории"))
        self.assertTrue(m.fits("По номеру", "Ключи"))
        self.assertEqual(m.attr("По номеру", "Кл.Категория"), "Ячейки")
        self.assertTrue(m.fits("Я.Н", "По номеру"))
        self.assertFalse(m.fits("Я.К", "По номеру"))
        self.assertEqual(set(members(m, "Свойства")), {"Таблица", "Хранилище"})

    def test_overlapping_keys_are_independent(self):
        m = self.m
        self.cells()
        with m.change():
            key(m, "Ячейки", "По номеру", "Я.П", "Я.Н")
            key(m, "Ячейки", "По коду", "Я.П", "Я.К")
        self.assertTrue(m.fits("Я.П", "По номеру") and m.fits("Я.П", "По коду"))
        create_tables(m, {"Ячейки": "Ячейки"})
        sql = "INSERT INTO Ячейки (Пункт, Номер, Код) VALUES (?, ?, ?)"
        m.db.executemany(sql, [("П1", 7, "А"), ("П2", 7, "А"), ("П1", 8, "Б")])
        for row in [("П1", 7, "В"), ("П1", 9, "А")]:
            with self.subTest(row=row), self.assertRaises(sqlite3.IntegrityError):
                m.db.execute(sql, row)
        self.assertEqual(m.rows("SELECT count(*) FROM Ячейки"), [(3,)])

    def test_removing_one_membership_changes_numbering(self):
        m = self.m
        self.cells()
        with m.change():
            key(m, "Ячейки", "По номеру", "Я.П", "Я.Н")
        create_tables(m, {"Ячейки": "Местная"})
        with m.change():
            m.db.execute("DELETE FROM extra WHERE x='Я.П' AND c='По номеру'")
        create_tables(m, {"Ячейки": "Сквозная"})
        for table in ("Местная", "Сквозная"):
            m.db.execute(f"INSERT INTO {table} (Пункт, Номер, Код) VALUES ('П1', 7, 'А')")
        m.db.execute("INSERT INTO Местная (Пункт, Номер, Код) VALUES ('П2', 7, 'Б')")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "UNIQUE"):
            m.db.execute("INSERT INTO Сквозная (Пункт, Номер, Код) VALUES ('П2', 7, 'Б')")

    def test_no_key(self):
        self.cells()
        with self.assertRaisesRegex(ValueError, "нужен ключ"):
            describe(self.m, "Ячейки")
        # Ссылочной категории бывает достаточно одной ссылки.
        self.assertEqual(describe(self.m, "Свойства").keys, ())

    def test_circular_references_are_checked_after_loading(self):
        m = self.m
        with m.change():
            m.category("Пункты")
            m.category("Сотрудники")
            attribute(m, "Пункты", "П.З", "Заведующий", "Сотрудники")
            attribute(m, "Сотрудники", "С.П", "Пункт", "Пункты")
            m.register("П1", "Пункты")
            m.register("С1", "Сотрудники")
            m.field("П1", "П.З", "С1")
            m.field("С1", "С.П", "П1")
        create_tables(m, {"Пункты": "Пункты", "Сотрудники": "Сотрудники"})
        self.assertEqual(m.rows("PRAGMA foreign_key_check"), [])
        with self.assertRaisesRegex(sqlite3.IntegrityError, "FOREIGN KEY"):
            m.db.execute("UPDATE Пункты SET Заведующий='П1'")

    def test_missing_catalog_rolls_back_the_whole_set(self):
        m = self.m
        with self.assertRaisesRegex(ValueError, "ссылочная таблица Категории"):
            create_tables(m, {"Установки": "Установки", "Свойства": "Свойства"})
        self.assertEqual(m.rows("SELECT name, sql FROM sqlite_master ORDER BY name"), self.schema)

    def test_empty_foreign_and_redundant_keys(self):
        m = self.m
        self.cells()
        with m.change():
            key(m, "Ячейки", "По номеру", "Я.П", "Я.Н")
        for parts, error in [((), "Пустой"), (("Я.П", "С.Тип"), "Чужой"),
                             (("Я.П", "Я.Н"), "Совпадающие"), (("Я.Н",), "вложенные"),
                             (("Я.П", "Я.К", "Я.Н"), "вложенные")]:
            with self.subTest(parts=parts), self.assertRaisesRegex(ValueError, error):
                with m.change():
                    key(m, "Ячейки", "Второй", *parts)
                    describe(m, "Ячейки")
            self.assertFalse(m.fits("Второй", "Ключи"))

    def test_integer_key_is_not_an_automatic_row_number(self):
        m = self.m
        with m.change():
            m.category("Места")
            m.include("Места", "Бессылочные категории")
            attribute(m, "Места", "М.Н", "Номер", "Целые")
            key(m, "Места", "Место по номеру", "М.Н")
        create_tables(m, {"Места": "Места"})
        m.db.execute("INSERT INTO Места VALUES (0)")
        for value in (None, 0, 1.5, "007", "семь"):
            with self.subTest(value=value), self.assertRaises(sqlite3.IntegrityError):
                m.db.execute("INSERT INTO Места VALUES (?)", (value,))


class Placement(unittest.TestCase):
    def setUp(self):
        self.m = example(8)
        self.addCleanup(self.m.db.close)

    def build(self, installation):
        result = snapshot(self.m, installation)
        self.addCleanup(result.db.close)
        self.assertEqual(result.rows("PRAGMA foreign_key_check"), [])
        self.assertEqual(result.rows("PRAGMA integrity_check"), [("ok",)])
        return result

    def test_reference_and_natural_key(self):
        m = self.m
        create_tables(m, {c: c for c in ("Фирмы", "Владельцы", "Контрагенты")})
        self.assertEqual(m.rows("SELECT Владелец, Фирма FROM Контрагенты WHERE Ссылка='К1'"),
                         [("О17", "О1")])
        self.assertEqual(m.rows("SELECT Ссылка FROM Контрагенты WHERE Владелец='О17' AND Фирма='О1'"),
                         [("К1",)])
        sql = "INSERT INTO Контрагенты (Ссылка, Владелец, Фирма) VALUES (?, ?, ?)"
        for row, reason in [(("К9", "О17", "О1"), "UNIQUE"), (("К1", "Ф17", "О2"), "UNIQUE"),
                            (("К4", "Ф17", "О17"), "FOREIGN KEY")]:
            with self.subTest(row=row), self.assertRaisesRegex(sqlite3.IntegrityError, reason):
                m.db.execute(sql, row)
        m.db.execute(sql, ("К4", "Ф17", "О2"))

    def test_tables_for_the_descriptions_themselves(self):
        s = self.build("У1")
        self.assertEqual(s.rows("SELECT Категория, [Тип значения] FROM Атрибуты WHERE Ссылка='А.Тип'"),
                         [("Атрибуты", "Категории")])
        self.assertEqual(s.rows("SELECT count(*) FROM Атрибуты WHERE Наименование='Наименование'"), [(3,)])
        self.assertEqual(s.rows("SELECT [Код получения] FROM Заказы WHERE Ссылка='З1'"), [("007",)])
        self.assertEqual(s.rows("SELECT [Тип значения] FROM Свойства WHERE Ссылка='Количество'"),
                         [("Целые",)])

    def test_storage_by_type_and_override(self):
        self.assertEqual(routes(self.m, "У1"), {"Х1": ["Дом", "Количество"], "Х3": ["Роль"]})
        self.assertEqual(routes(self.m, "У2"), {"Х1": ["Дом"], "Х2": ["Количество"], "Х3": ["Роль"]})
        first, second = self.build("У1"), self.build("У2")
        sql = "SELECT Свойство, Значение FROM [Целые по заказам] WHERE Владелец='З2' ORDER BY Свойство"
        self.assertEqual(first.rows(sql), [("Дом", 7), ("Количество", 8)])
        self.assertEqual(second.rows(sql), [("Дом", 7)])
        self.assertEqual(second.rows("SELECT * FROM [Количество по заказам] ORDER BY Владелец"),
                         [("З1", 7), ("З2", 8)])
        for s in (first, second):
            self.assertEqual(s.rows("SELECT * FROM остальные WHERE p IN ('Дом','Количество','Роль')"), [])
            self.assertEqual(s.rows("SELECT type FROM sqlite_master WHERE name='fact'"), [("view",)])
            self.assertEqual(s.rows("SELECT count(*) FROM [Роли свойств]"), [(3,)])
            self.assertEqual(s.read("Количество", "Роль", "Доставка"), "Сумма")
            self.assertEqual(s.read("Количество", "Роль", "Комплектация"), "Группа")
            self.assertIsNone(s.read("Дом", "Роль", "Комплектация"))
        self.assertEqual(self.m.rows("SELECT type FROM sqlite_master WHERE name='fact'"), [("table",)])

    def test_another_integer_property_uses_existing_layout(self):
        m = self.m
        first = self.build("У2")
        with m.change():
            m.prop("Этаж", "Этаж доставки", "Целые")
            m.assign("Заказы", "Этаж")
            m.put("З1", "Этаж", 5)
        second = self.build("У2")
        sql = "SELECT name,sql FROM sqlite_master ORDER BY name"
        self.assertEqual(first.rows(sql), second.rows(sql))
        self.assertEqual(second.rows("SELECT Владелец,Значение FROM [Целые по заказам] WHERE Свойство='Этаж'"),
                         [("З1", 5)])
        self.assertEqual(second.read("З1", "Этаж"), 5)
        self.assertIsNone(second.read("З2", "Этаж"))

    def test_one_answer_per_determinant(self):
        m = self.m
        create_tables(m, {c: c for c in ("Заказы", "Свойства", "Категории", "Х1", "Х2")})
        m.db.execute("INSERT INTO Х1 (Владелец, Свойство, Значение) VALUES ('З1', 'Дом', 7)")
        m.db.execute("INSERT INTO Х1 (Владелец, Свойство, Значение) VALUES ('З1', 'Количество', 7)")
        m.db.execute("INSERT INTO Х2 (Владелец, Значение) VALUES ('З1', 7)")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "UNIQUE"):
            m.db.execute("INSERT INTO Х1 (Владелец, Свойство, Значение) VALUES ('З1', 'Дом', 8)")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "UNIQUE"):
            m.db.execute("INSERT INTO Х2 (Владелец, Значение) VALUES ('З1', 8)")

    def test_reports_and_all_answers_survive_both_placements(self):
        m = self.m
        for y in (0, 7, 8):
            with m.change():
                m.db.execute("UPDATE fact SET v=? WHERE x='З2' AND p='Количество'", (y,))
            for u in ("У1", "У2"):
                with self.subTest(second=y, installation=u):
                    s = self.build(u)
                    sql = "SELECT x,p,ctx,v,typeof(v) FROM fact ORDER BY x,p,ctx"
                    self.assertEqual(s.rows(sql), m.rows(sql))
                    self.assertEqual(report(s, "Доставка", orders(s)), {7: {"Заказов": 2, "Количество": 7 + y}})
                    self.assertEqual(report(s, "Комплектация", orders(s)), report(m, "Комплектация", orders(m)))

    def test_changed_captions_and_table_name(self):
        m = self.m
        with m.change():
            m.db.execute("""UPDATE field SET v='Штук "к выдаче"' WHERE x='Х2.Значение' AND a='А.Имя'""")
            m.db.execute("""UPDATE fact SET v='SELECT "количество"' WHERE x='Х2' AND p='Таблица'""")
        s = self.build("У2")
        self.assertEqual(s.read("З2", "Количество"), 8)
        self.assertEqual(s.rows('SELECT [Штук "к выдаче"] FROM [SELECT "количество"] WHERE Владелец=?', "З2"),
                         [(8,)])

    def test_conflicting_stored_values_leave_source_intact(self):
        m = self.m
        with m.change():
            m.db.execute("UPDATE field SET v='007' WHERE x='З2' AND a='З.Код'")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "UNIQUE"):
            self.build("У1")
        self.assertEqual(m.rows("SELECT name FROM sqlite_master WHERE name='Заказы'"), [])
        self.assertEqual(m.read("З2", "Количество"), 8)

    def test_two_properties_cannot_lose_their_identifier(self):
        with self.m.change():
            self.m.put("Дом", "Хранилище", "Х2", "У2")
        with self.assertRaisesRegex(ValueError, "нельзя различить свойства"):
            self.build("У2")

    def test_context_is_checked_even_without_answers(self):
        m = self.m
        with m.change():
            m.db.execute("DELETE FROM fact WHERE p='Количество'")
            m.db.execute("UPDATE assignment SET ctx_type='Отчёты' WHERE p='Количество'")
        with self.assertRaisesRegex(ValueError, "контекст Количество"):
            self.build("У2")

    def test_wrong_value_type_in_register(self):
        with self.m.change():
            self.m.db.execute("UPDATE field SET v='Строки' WHERE x='Х2.Значение' AND a='А.Тип'")
        with self.assertRaisesRegex(ValueError, "тип ответа Количество"):
            self.build("У2")

    def test_key_including_answer_cannot_guarantee_one_value(self):
        with self.m.change():
            self.m.include("Х2.Значение", "Ключ Х2")
        with self.assertRaisesRegex(ValueError, "Ключ Х2 не определяет ответ"):
            self.build("У2")


if __name__ == "__main__":
    unittest.main()
