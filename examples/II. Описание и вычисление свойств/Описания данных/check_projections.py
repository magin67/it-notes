"""Проверки свойств, определённых на одной категории несколькими способами."""

import itertools
import sqlite3
import unittest
from contextlib import closing

import _description_paths
import storage
from projections import (CONTEXT, OWNER, PART, ROLE, VALUE, add_order_projections,
                         add_projections, example, layout, order_example, plan,
                         project, projection, record)
from self_description import Model
from storage import add_storage, create_tables


class Participation(unittest.TestCase):
    def setUp(self):
        self.m = example()
        self.addCleanup(self.m.db.close)

    def test_roles_belong_to_attribute_and_projection_together(self):
        m = self.m
        for p, r in (("Проекты сотрудника по роли", OWNER),
                     ("Проекты по роли и сотруднику", CONTEXT),
                     ("Сотрудники проекта по роли", VALUE)):
            self.assertEqual(m.read("Н.Сотрудник", ROLE, p), r)
        self.assertEqual(m.attr("Проекты сотрудника", "С.Тип"), "Проекты")
        self.assertEqual(m.attr("Назначения сотрудника", "С.Тип"), "Проект и роль")
        self.assertEqual(m.read("Н.Роль", PART, "Назначения сотрудника"), "ПР.Роль")
        self.assertEqual(m.rows("SELECT * FROM fact WHERE p IN (SELECT x FROM member WHERE c='Проекции')"), [])
        self.assertEqual(m.rows("PRAGMA foreign_key_check"), [])

    def test_one_pair_changes_both_answers(self):
        m = self.m
        columns = m.rows("PRAGMA table_info(Участия)")
        self.assertEqual({r[1] for r in columns}, {"Сотрудник", "Проект"})
        self.assertTrue(all(r[5] for r in columns))
        self.assertEqual(project(m, "Проекты сотрудника", "С1"), ["П1", "П2"])
        self.assertEqual(project(m, "Сотрудники проекта", "П1"), ["С1", "С2"])
        with self.assertRaises(sqlite3.IntegrityError):
            m.db.execute("INSERT INTO Участия (Сотрудник,Проект) VALUES ('С1','П1')")
        m.db.execute("DELETE FROM Участия WHERE Сотрудник='С1' AND Проект='П1'")
        self.assertEqual(project(m, "Проекты сотрудника", "С1"), ["П2"])
        self.assertEqual(project(m, "Сотрудники проекта", "П1"), ["С2"])

    def test_exit_and_return(self):
        pair = {"Пара.Проект": "П1", "Пара.Сотрудник": "С1"}
        for month, active in [(3, 1), (5, 1), (6, 0), (7, 0), (8, 1), (9, 1)]:
            day = f"2026-{month:02}-01"
            with self.subTest(day=day):
                self.assertEqual(project(self.m, "Актуальность участия", pair, day), [active])
                self.assertEqual(project(self.m, "Проекты на дату", "С1", day),
                                 ["П1", "П2"] if active else ["П2"])
                self.assertEqual(project(self.m, "Сотрудники на дату", "П1", day),
                                 ["С1", "С2"] if active else ["С2"])

    def test_activity_does_not_determine_share(self):
        pair = {"Пара.Сотрудник": "С1", "Пара.Проект": "П1"}
        self.assertEqual(project(self.m, "Доля участия", pair, "2026-05-01"), [60])
        self.assertEqual(project(self.m, "Актуальность участия", pair, "2026-09-01"), [1])
        self.assertEqual(project(self.m, "Доля участия", pair, "2026-09-01"), [])

    def test_three_dual_pairs(self):
        m = self.m
        axes = [["С1", "С2"], ["П1", "П2"], ["Аналитик", "Руководитель"]]
        facts = set(m.rows("SELECT Сотрудник, Проект, Роль FROM Назначения"))
        for forward, reverse, i, j, k in [
            ("Проекты сотрудника по роли", "Сотрудники проекта по роли", 0, 1, 2),
            ("Роли сотрудника по проекту", "Исполнители роли по проекту", 0, 2, 1),
            ("Роли проекта по сотруднику", "Проекты по роли и сотруднику", 1, 2, 0),
        ]:
            for row in itertools.product(*axes):
                with self.subTest(p=forward, row=row):
                    self.assertEqual(row[j] in project(m, forward, row[i], row[k]), row in facts)
                    self.assertEqual(row[i] in project(m, reverse, row[j], row[k]), row in facts)

    def test_multiple_answers_and_free_context(self):
        m = self.m
        p = "Проекты сотрудника по роли"
        self.assertEqual(project(m, p, "С1", "Аналитик"), ["П1", "П2"])
        self.assertEqual(project(m, p, "С2", "Аналитик"), [])
        self.assertEqual(project(m, p, "С1"), [
            ("Аналитик", "П1"), ("Аналитик", "П2"), ("Руководитель", "П2")])
        self.assertEqual(project(m, "Назначения сотрудника", "С1"), [
            {"ПР.Проект": "П1", "ПР.Роль": "Аналитик"},
            {"ПР.Проект": "П2", "ПР.Роль": "Аналитик"},
            {"ПР.Проект": "П2", "ПР.Роль": "Руководитель"}])

    def test_full_context_need_not_determine_the_answer(self):
        m = self.m
        self.assertTrue(plan(m, "Доля участия").single)
        p = "Проекты сотрудника по роли"
        self.assertFalse(plan(m, p).single)
        with self.assertRaisesRegex(ValueError, "Не определён ключ"):
            with m.change():
                m.include(p, "Однозначные проекции")
                plan(m, p)

    def test_two_alternative_keys_for_assignments(self):
        m = self.m
        c = "Назначения без совмещения"
        fields = {"Сотрудник": "Сотрудники", "Проект": "Проекты", "Роль": "Роли"}
        with m.change():
            record(m, c, "Б.", fields, keys=("Проект", "Роль"))
            storage.key(m, c, "По участнику", "Б.Проект", "Б.Сотрудник")
            m.put(c, "Таблица", c, "У1")
            projection(m, "Исполнитель", c, "Б.Проект", "Б.Сотрудник", "Б.Роль")
            projection(m, "Обязанность", c, "Б.Сотрудник", "Б.Роль", "Б.Проект")
        for p in ("Исполнитель", "Обязанность"):
            self.assertTrue(plan(m, p).single)
        # Каталоги созданы в исходном опыте. Строим только новую таблицу.
        tables = {name: name for name in (c, *fields.values())}
        m.db.execute(storage.create_table(c, storage.describe(m, c), tables))
        sql = "INSERT INTO [Назначения без совмещения] (Сотрудник, Проект, Роль) VALUES (?,?,?)"
        m.db.executemany(sql, [("С1", "П1", "Аналитик"), ("С1", "П2", "Аналитик"),
                               ("С2", "П1", "Руководитель")])
        # Каждая строка нарушает только один из двух ключей.
        for row in (("С2", "П2", "Аналитик"), ("С1", "П2", "Руководитель")):
            with self.subTest(row=row), self.assertRaisesRegex(sqlite3.IntegrityError, "UNIQUE"):
                m.db.execute(sql, row)
        self.assertEqual(project(m, "Исполнитель", "П2", "Аналитик"), ["С1"])
        self.assertEqual(project(m, "Обязанность", "С1", "П2"), ["Аналитик"])

    def test_composite_owner_and_another_reading_of_the_same_input(self):
        m = self.m
        pair = {"Пара.Сотрудник": "С1", "Пара.Проект": "П2"}
        roles = project(m, "Роли участника", pair)
        self.assertEqual(roles, ["Аналитик", "Руководитель"])
        self.assertEqual(roles, project(m, "Роли сотрудника по проекту", "С1", "П2"))
        with self.assertRaisesRegex(ValueError, "состав аргумента"):
            project(m, "Роли участника", {"Пара.Сотрудник": "С1"})
        with self.assertRaisesRegex(ValueError, "тип аргумента"):
            project(m, "Роли сотрудника по проекту", "С1", "С2")
        with self.assertRaisesRegex(ValueError, "пустой контекст"):
            project(m, "Роли участника", pair, "П2")

    def test_add_projection_without_altering_tables(self):
        m = self.m
        sql = "SELECT name, sql FROM sqlite_master ORDER BY name"
        before = m.rows(sql)
        with m.change():
            projection(m, "Кто и где", "Назначения", "Н.Роль",
                       {"Н.Проект": "Пара.Проект", "Н.Сотрудник": "Пара.Сотрудник"})
        self.assertEqual(before, m.rows(sql))
        # С1 участвует в П1, С1 руководит проектом, в П1 есть руководитель.
        # Но руководитель П1 — С2. Все три измерения должны быть взяты из одной строки.
        self.assertEqual(project(m, "Кто и где", "Руководитель"), [
            {"Пара.Сотрудник": "С2", "Пара.Проект": "П1"},
            {"Пара.Сотрудник": "С1", "Пара.Проект": "П2"}])

    def test_reject_incomplete_or_foreign_description(self):
        m = self.m
        for owner, value, error in [
            ("Н.Сотрудник", "Н.Проект", "Не указана роль"),
            ("У.Сотрудник", "Н.Проект", "Чужой атрибут"),
            ("Н.Сотрудник", {"Н.Роль": "ПР.Роль", "Н.Проект": "ПР.Роль"}, "Повтор компонента"),
            ("Н.Сотрудник", {"Н.Роль": "ПР.Проект", "Н.Проект": "ПР.Роль"}, "не соответствует"),
        ]:
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, error):
                with m.change():
                    projection(m, "Ошибка", "Назначения", owner, value)
            self.assertFalse(m.fits("Ошибка", "Свойства"))

    def test_a_single_role_per_attribute_and_projection(self):
        with self.assertRaises(sqlite3.IntegrityError):
            with self.m.change():
                self.m.put("Н.Сотрудник", ROLE, VALUE, "Проекты сотрудника по роли")
        with self.assertRaisesRegex(ValueError, "Не указана роль"):
            with self.m.change():
                self.m.db.execute("DELETE FROM fact WHERE p=? AND ctx='Роли участника'", (ROLE,))
                layout(self.m, "Роли участника")


class Orders(unittest.TestCase):
    def source(self, installation="У1"):
        m = storage.example(8)
        self.addCleanup(m.db.close)
        add_order_projections(m, installation)
        return m

    def test_same_roles_different_subsets(self):
        m = self.source()
        house, quantity = plan(m, "Дом"), plan(m, "Количество")
        self.assertEqual(house.groups, quantity.groups)
        self.assertEqual(house.fixed, {"Свойство": "Дом"})
        self.assertEqual(quantity.fixed, {"Свойство": "Количество"})
        for p in ("Дом", "Количество"):
            self.assertTrue(plan(m, p).single)
            self.assertIsNone(m.read("Х1.Свойство", ROLE, p))
            self.assertEqual(m.read(plan(m, p).source, "Х1.Свойство"), p)

    def test_agrees_with_previous_read_in_both_installations(self):
        for u, second in itertools.product(("У1", "У2"), (0, 7, 8)):
            with self.subTest(u=u, second=second):
                m = order_example(u, second)
                with closing(m.db):
                    for x, n in (("З1", 7), ("З2", second)):
                        for p, expected in (("Дом", 7), ("Количество", n)):
                            self.assertEqual(m.read(x, p), expected)
                            self.assertEqual(project(m, p, x, installation=u), [expected])
                    q = plan(m, "Количество")
                    self.assertEqual(q.base, "Х1" if u == "У1" else "Х2")
                    self.assertEqual(q.fixed, {"Свойство": "Количество"} if u == "У1" else {})
                    self.assertIsNone(m.read("Х1.Дома", "Таблица", u))

    def test_swapped_conditions_change_only_the_projection(self):
        m = order_example("У1", swap=True)
        with closing(m.db):
            for x, original in (("З1", [7, 7]), ("З2", [7, 8])):
                props = ("Дом", "Количество")
                self.assertEqual([m.read(x, p) for p in props], original)
                self.assertEqual([project(m, p, x)[0] for p in props], original[::-1])

    def test_one_description_for_attribute_and_property(self):
        m = self.source()
        a = "Х1.Свойство"
        self.assertTrue(m.fits(a, "Атрибуты") and m.fits(a, "Свойства"))
        self.assertEqual(m.attr(a, "С.Тип"), "Свойства")
        self.assertEqual(m.rows("SELECT a FROM field WHERE x=? AND a IN ('С.Тип','С.Имя')", a), [])
        with self.assertRaisesRegex(ValueError, "Повторное описание"):
            with m.change():
                m.field(a, "С.Тип", "Целые")
        with m.change():
            m.db.execute("UPDATE field SET v='Показатель' WHERE x=? AND a='А.Имя'", (a,))
            m.db.execute("UPDATE field SET v='Штук' WHERE x='Количество' AND a='С.Имя'")
            m.prop("Этаж", "Этаж", "Целые")
            m.assign("Заказы", "Этаж")
            m.put("З2", "Этаж", 3)
        s = storage.snapshot(m, "У1")
        with closing(s.db):
            self.assertEqual(s.attr(a, "С.Имя"), "Показатель")
            self.assertEqual(plan(s, "Количество").fixed, {"Показатель": "Количество"})
            self.assertEqual(project(s, "Количество", "З2"), [8])
            self.assertEqual(project(s, "Дом", "З2"), [7])

    def test_missing_inapplicable_and_overlapping_assignments(self):
        m = self.source()
        with m.change():
            for x, code in (("З3", "010"), ("З4", "011")):
                m.register(x, "Заказы")
                m.field(x, "З.Код", code)
                m.put(x, "Дом", 9)
            m.include("З3", "Срочные")
        s = storage.snapshot(m, "У1")
        with closing(s.db):
            self.assertEqual(project(s, "Количество", "З1"), [7])
            self.assertEqual(project(s, "Количество", "З3"), [])
            self.assertEqual(project(s, "Дом", "З4"), [9])
            with self.assertRaisesRegex(ValueError, "неприменимо"):
                project(s, "Количество", "З4")

    def test_incomplete_or_incompatible_selection(self):
        m = self.source()
        with self.assertRaisesRegex(ValueError, "не соответствует типу"):
            with m.change():
                m.db.execute("UPDATE fact SET v='З2' WHERE x='Х1.Дома' AND p='Х1.Свойство'")
        with self.assertRaisesRegex(ValueError, "Не указана роль"):
            with m.change():
                m.db.execute("DELETE FROM fact WHERE x='Х1.Дома' AND p='Х1.Свойство'")
                plan(m, "Дом")
        with self.assertRaisesRegex(ValueError, "Чужой атрибут отбора"):
            with m.change():
                m.db.execute("UPDATE field SET v='Х2' WHERE x='Х1.Дома' AND a='ПК.Родитель'")
                plan(m, "Дом")
        with self.assertRaisesRegex(ValueError, "Условие и роль"):
            with m.change():
                m.put("Х1.Свойство", ROLE, CONTEXT, "Дом")
                plan(m, "Дом")


class CompositeContext(unittest.TestCase):
    def test_two_attributes_with_same_type_and_one_free(self):
        m = Model()
        self.addCleanup(m.db.close)
        add_storage(m)
        add_projections(m)
        with m.change():
            m.register("У1", "Установки")
            record(m, "Интервалы", "И.", {"Начало": "Целые", "Конец": "Целые"})
            record(m, "Сроки", "Ср.", {"Сотрудник": "Строки", "Проект": "Строки",
                                       "С": "Целые", "По": "Целые"})
            m.put("Сроки", "Таблица", "Сроки участия", "У1")
            projection(m, "Проекты по сроку", "Сроки", "Ср.Сотрудник", "Ср.Проект",
                       {"Ср.С": "И.Начало", "Ср.По": "И.Конец"})
        create_tables(m, {"Сроки": "Сроки участия"})
        m.db.executemany("INSERT INTO [Сроки участия] (Сотрудник,Проект,С,По) VALUES (?,?,?,?)",
                         [("С1", "П1", 1, 7), ("С1", "П2", 1, 9)])
        p = "Проекты по сроку"
        self.assertEqual(project(m, p, "С1", {"И.Начало": 1, "И.Конец": 7}), ["П1"])
        self.assertEqual(project(m, p, "С1", {"И.Конец": 7, "И.Начало": 1}), ["П1"])
        self.assertEqual(project(m, p, "С1", {"И.Начало": 7, "И.Конец": 1}), [])
        self.assertEqual(project(m, p, "С1", {"И.Начало": 1}),
                         [({"И.Конец": 7}, "П1"), ({"И.Конец": 9}, "П2")])


if __name__ == "__main__":
    unittest.main()
