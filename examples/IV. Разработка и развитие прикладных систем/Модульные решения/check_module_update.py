"""Опыт 65. Запуск — python check_module_update.py -v."""

from collections import Counter
from contextlib import closing
from dataclasses import replace
from itertools import combinations
import sqlite3
import unittest

import _module_paths
import camp_lunch as camp
import kitchen_orders as k
import module_delivery as d
import module_update as u
from lunch import ANNA, BORIS, VERA, KITCHEN, TODAY, TOMORROW, cancel, register
from projections import project
from self_description import Model
from shared_people import FOOD, PERSONS, LODGING, TABLE_NO, EDITIONS, owners
from storage import attribute, members, quote


def tables(m):
    return {name: set(m.rows("SELECT * FROM " + quote(name)))
            for name, in m.rows("SELECT name FROM sqlite_schema WHERE type='table'")}


def snapshot(m):
    return set(m.rows("SELECT * FROM sqlite_schema")), tables(m)


class Update(unittest.TestCase):
    def setUp(self):
        context = d.catalog()
        self.source = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)

    def test_existing_data_and_client_forms(self):
        for name in d.EXAMPLES:
            with self.subTest(name=name), u.client(self.source, name) as m:
                before = tables(m)
                old = u.versions(m)
                initial = owners(m, u.FIRST)
                meals = k.demand(m, TODAY)
                issued = m.read(BORIS, u.COPY, TODAY)
                local = m.read(u.FORM, u.EXTRA)
                self.assertEqual(issued, u.local_ticket(m, BORIS, TODAY))
                if name == d.CHILDREN:
                    with self.assertRaises(u.Conflict) as error:
                        u.update(m)
                    edition = u.update(m, keep=error.exception.choice, author="Разработчик лагеря")
                    self.assertEqual(m.read(edition, u.DECISION), "Оставить «Стол отряда»")
                    self.assertEqual(m.attr(edition, u.AUTHOR), "Разработчик лагеря")
                else:
                    edition = u.update(m)
                self.assertEqual(u.versions(m, u.FIRST), old)
                self.assertEqual(owners(m, u.FIRST), initial)
                self.assertEqual(u.methods(m, edition), u.methods(m, u.FIRST))
                self.assertEqual(m.read(edition, u.PREVIOUS), u.FIRST)
                self.assertEqual(u.versions(m), {r.module: r.ref for r in u.RELEASES if r.module in old})
                self.assertNotIn(local, owners(m, edition))
                self.assertEqual(m.read(TABLE_NO, u.CAPTION, "П1"), "Номер стола")
                self.assertEqual(m.read(TABLE_NO, u.CAPTION, "П2"), u.NEW_LABEL)
                # Все прежние строки по прежним именам. Единственная правка — подпись.
                for table, rows in before.items():
                    remaining = set(m.rows("SELECT * FROM " + quote(table)))
                    if table == "field":
                        rows.discard((TABLE_NO, "С.Имя", "Номер стола"))
                    self.assertLessEqual(rows, remaining, table)
                self.assertEqual(k.demand(m, TODAY), meals)
                self.assertEqual(k.to_review(m), [])
                self.assertEqual(m.read(BORIS, u.COPY, TODAY), issued)
                self.assertEqual(u.local_ticket(m, BORIS, TODAY), issued.replace("Номер стола", u.NEW_LABEL))
                state = snapshot(m)
                self.assertEqual(u.update(m), edition)
                self.assertEqual(snapshot(m), state)

                # Оба бланка работают и с данными, которых при обновлении ещё не было.
                with m.change():
                    m.put(BORIS, TABLE_NO, 8, TOMORROW)
                    m.put(BORIS, local, "Новый", TOMORROW)
                    m.put(BORIS, u.SHORT, "Б.")
                self.assertIn("8 · " + u.CUSTOM[name][0] + " Новый", u.local_ticket(m, BORIS, TOMORROW))
                self.assertTrue(u.standard_ticket(m, BORIS, TOMORROW).startswith("Б. · "))
                self.assertEqual(m.read(BORIS, u.COPY, TODAY), issued)

    def test_all_36_version_combinations(self):
        counts = Counter()
        for name in d.EXAMPLES:
            with u.client(self.source, name) as original:
                old = u.versions(original)
                available = [r for r in u.RELEASES if r.module in old]
                for size in range(len(available) + 1):
                    for group in combinations(available, size):
                        m = Model()
                        with self.subTest(name=name, group=group), closing(m.db):
                            original.db.backup(m.db)
                            expected = old | {r.module: r.ref for r in group}
                            if expected[FOOD] == "П2" and expected[PERSONS] == "Л1":
                                with self.assertRaisesRegex(ValueError, "нужно свойство.*Л2"):
                                    u.update(m, group)
                                self.assertEqual(snapshot(m), snapshot(original))
                                counts["несовместимы"] += 1
                                continue
                            if name == d.CHILDREN and expected[FOOD] == "П2":
                                with self.assertRaises(u.Conflict) as error:
                                    u.update(m, group)
                                self.assertEqual(snapshot(m), snapshot(original))
                                u.update(m, group, keep=error.exception.choice)
                                counts["решение клиента"] += 1
                            else:
                                u.update(m, group)
                                counts["без конфликта"] += 1
                            self.assertEqual(u.versions(m), expected)
                            self.assertEqual(k.demand(m, TODAY), k.demand(original, TODAY))
        self.assertEqual(counts, {"несовместимы": 9, "без конфликта": 25, "решение клиента": 2})

    def test_independent_releases_and_branch(self):
        with u.client(self.source, d.SPA) as m:
            history = [u.FIRST]
            for r in (u.HOTEL2, u.MED2, u.PEOPLE2, u.FOOD2):
                old = u.versions(m)
                new = u.update(m, [r])
                self.assertEqual(u.versions(m), old | {r.module: r.ref})
                self.assertEqual(m.read(new, u.PREVIOUS), history[-1])
                self.assertEqual(m.read(r.ref, u.PREDECESSOR), r.parent)
                history.append(new)
            self.assertEqual(members(m, EDITIONS), history)
            state = snapshot(m)
            # Другой выпуск П3 происходит от П1. В базе уже П2.
            with self.assertRaisesRegex(ValueError, "П3.*П1.*П2"):
                u.update(m, [replace(u.FOOD2, ref="П3")])
            self.assertEqual(snapshot(m), state)
            active = m.read(BORIS, k.ACTIVE, TODAY)
            with m.change():
                m.put(active, u.COMMENT, "Согласовано")
                m.put(BORIS, u.ROOM, "15", TODAY)
            self.assertEqual(m.read(active, u.COMMENT), "Согласовано")
            self.assertEqual(m.read(BORIS, u.ROOM, TODAY), "15")
            k.prescribe(m, BORIS, TODAY, k.A)
            self.assertEqual(len(k.to_review(m)), 1)

    def test_earlier_resolution_cannot_overwrite_a_new_edit(self):
        with u.client(self.source, d.CHILDREN) as m:
            with self.assertRaises(u.Conflict) as error:
                u.update(m)
            with m.change():
                u.set_caption(m, "Стол группы")
            with self.assertRaises(u.Conflict) as changed:
                u.update(m, keep=error.exception.choice)
            self.assertNotEqual(changed.exception.choice, error.exception.choice)
            self.assertEqual(u.current(m), u.FIRST)
            u.update(m, keep=changed.exception.choice)
            with m.change():
                m.put(camp.S1, u.MEETING, "У ворот")
            self.assertEqual(m.read(camp.S1, u.MEETING), "У ворот")
            self.assertIn("Стол группы 7", u.local_ticket(m, BORIS, TODAY))

    def test_three_way_comparison(self):
        self.assertEqual(u.merge("А", "А", "Б"), "Б")
        self.assertEqual(u.merge("А", "Б", "А"), "Б")
        self.assertEqual(u.merge("А", "Б", "Б"), "Б")
        self.assertIsNone(u.merge("А", "Б", "В"))

    def test_old_and_new_registration(self):
        with u.client(self.source, d.CAFE) as m:
            u.update(m, reversed(u.RELEASES))
            self.assertEqual(project(m, u.CHANNEL, BORIS, TODAY), ["Не указан"])
            register(m, KITCHEN, TOMORROW, BORIS)
            self.assertEqual(project(m, u.CHANNEL, BORIS, TOMORROW), ["Не указан"])
            with m.db:
                m.db.execute('INSERT INTO "Регистрация заявок" VALUES (?, ?, ?)',
                             (TOMORROW, ANNA, "Касса"))
            self.assertEqual(project(m, KITCHEN.prop, TOMORROW), [ANNA, BORIS])
            with self.assertRaises(sqlite3.IntegrityError):
                register(m, KITCHEN, TOMORROW, ANNA)
            with m.db:
                m.db.execute('UPDATE "Заявки" SET Человек=? WHERE День=? AND Человек=?',
                             (VERA, TOMORROW, ANNA))
            self.assertEqual(project(m, u.CHANNEL, VERA, TOMORROW), ["Касса"])
            cancel(m, KITCHEN, TOMORROW, VERA)
            self.assertEqual(project(m, u.CHANNEL, VERA, TOMORROW), [])
            self.assertEqual(project(m, KITCHEN.prop, TOMORROW), [BORIS])

    def test_naive_third_column_breaks_the_old_projection(self):
        with u.client(self.source, d.CAFE) as m:
            before = snapshot(m)
            with self.assertRaisesRegex(ValueError, "Не указана роль.*Источник"), m.change():
                m.db.execute("BEGIN IMMEDIATE")
                attribute(m, "Заявки", "Заявки.Источник", "Источник", "Строки")
                m.db.execute("""ALTER TABLE "Заявки" ADD COLUMN "Источник" DEFAULT 'Не указан'""")
                self.assertEqual(m.rows('SELECT count(*) FROM "Заявки"'), [(2,)])
                k.demand(m, TODAY)
            self.assertEqual(snapshot(m), before)

    def test_abort_after_schema_and_history_change(self):
        with u.client(self.source, d.HOUSE) as m:
            # Ошибка в самом конце записи состава, когда таблица уже перестроена.
            m.db.execute("""CREATE TRIGGER stop_update BEFORE INSERT ON other_facts
                WHEN NEW.p = 'Как выбираем обед'
                BEGIN SELECT RAISE(ABORT, 'Прервали запись'); END""")
            old = snapshot(m)
            with self.assertRaisesRegex(sqlite3.IntegrityError, "Прервали запись"):
                u.update(m)
            self.assertEqual(snapshot(m), old)
            self.assertEqual(k.to_review(m), [])
            m.db.execute("DROP TRIGGER stop_update")
            u.update(m)
            self.assertEqual(u.versions(m)[LODGING], "Г2")

    def test_local_sql_view_is_not_silently_rewritten(self):
        with u.client(self.source, d.CAFE) as m:
            m.db.execute('CREATE VIEW "Копия заявок" AS SELECT * FROM "Заявки"')
            old = snapshot(m)
            with self.assertRaisesRegex(ValueError, "чужое описание"):
                u.update(m)
            self.assertEqual(snapshot(m), old)

    def test_local_identifier_is_not_taken_by_supplier(self):
        with u.client(self.source, d.CAFE) as m:
            with m.change():
                m.prop(u.SHORT, "Подпись", "Строки")
                m.assign(u.PEOPLE, u.SHORT)
                m.put(BORIS, u.SHORT, "Личное")
            old = snapshot(m)
            with self.assertRaisesRegex(ValueError, "уже занята"):
                u.update(m)
            self.assertEqual(snapshot(m), old)


if __name__ == "__main__":
    unittest.main()
