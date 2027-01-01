"""Опыт 67. Запуск — python check_squads.py -v."""

import json
import sqlite3
import unittest

import _module_paths
from check_module_update import snapshot
import camp_lunch as camp
import kitchen_orders as k
import module_delivery as d
import module_update as u
import squads as q
from lunch import BORIS, PEOPLE, TODAY, TOMORROW
from shared_people import FOOD, FULL_NAME, PERSONS, TABLE_NO, owners
from storage import members


JULY, AUGUST = "2026-07-10 09:00", "2026-08-01 09:00"
LATER = "2026-08-12 10:00"


def base_update(m):
    try:
        u.update(m)
    except u.Conflict as err:
        u.update(m, keep=err.choice)


class Squads(unittest.TestCase):
    def test_configuration_and_client_values(self):
        with q.camps() as (a, b):
            prop = a.read(u.FORM, u.EXTRA)
            old = a.read(BORIS, u.COPY, TODAY)
            self.assertNotIn(prop, owners(a, u.FIRST))
            first = q.publish(a, q.V1, JULY)
            packet = json.loads(first)
            self.assertEqual({row[0] for row in packet["items"]},
                             {u.FORMS, u.FORM, q.COLUMNS, u.EXTRA, prop})
            self.assertEqual({(x, module) for x, module, *_ in packet["needs"]},
                             {(PEOPLE, PERSONS), (FULL_NAME, PERSONS), (TABLE_NO, FOOD)})
            self.assertIn([u.EXTRA, "()", prop], packet["settings"])
            for value in ("Сокол", "Борис", "Ф2", "Стол отряда", u.COPY, "ЗК1"):
                self.assertNotIn(value, first)
            self.assertEqual(owners(a, u.current(a))[prop], q.SQUADS)
            self.assertNotIn(prop, owners(a, u.FIRST))
            self.assertEqual(q.ticket(a, BORIS, TODAY), old)
            self.assertEqual(u.local_ticket(a, BORIS, TODAY), old)

            self.assertEqual(BORIS, q.LENA)
            self.assertEqual(b.read(q.LENA, FULL_NAME), "Лена")
            q.install(b, first, JULY)
            self.assertEqual(members(b, PEOPLE), [q.LENA])
            self.assertEqual(b.read(u.FORM, u.EXTRA), prop)
            self.assertIsNone(b.read(q.LENA, prop, TODAY))
            self.assertFalse(b.fits(u.COPY, "Свойства"))
            self.assertEqual(q.ticket(b, q.LENA, TODAY), "Лена · Номер стола 4")
            q.customize(b)
            self.assertEqual(q.ticket(b, q.LENA, TODAY), "Лена · Номер стола 4 · Отряд Маяк")
            self.assertEqual(a.read(BORIS, prop, TODAY), "Сокол")
            self.assertEqual(b.read(q.LENA, prop, TODAY), "Маяк")
            self.assertEqual(q.roster(b, "Маяк", TOMORROW), [])

    def test_release_does_not_depend_on_business_data(self):
        with q.camps() as (a, b):
            first = q.publish(a, q.V1, JULY)
            with a.change():
                a.put(BORIS, a.read(u.FORM, u.EXTRA), "Лес", TOMORROW)
                a.register("Ещё один бланк", u.FORMS)
                a.put("Ещё один бланк", u.EXTRA, FULL_NAME)
            self.assertEqual(q.collect(a, q.V1, None), first)
            q.install(b, first, JULY)
            self.assertEqual(members(b, u.FORMS), [u.FORM])

    def test_opposite_update_orders_and_downstream_extension(self):
        with q.camps() as (a, b):
            initial = [k.demand(m, TODAY) for m in (a, b)]
            first = q.publish(a, q.V1, JULY)
            q.install(b, first, JULY)
            q.customize(b)
            second = q.publish(a, q.V2, AUGUST)
            self.assertEqual(a.read(q.V1, q.CONTENT), first)
            self.assertEqual(a.read(q.V2, u.PREDECESSOR), q.V1)
            self.assertEqual(u.versions(a)[FOOD], "П1")
            self.assertEqual(u.versions(a)[q.SQUADS], q.V2)
            self.assertNotIn("Номер в отряде", q.ticket(a, BORIS, TODAY))
            with a.change():
                a.put(BORIS, q.NUMBER, 12, TODAY)
            base_update(a)
            base_update(b)
            self.assertEqual(u.versions(b)[FOOD], "П2")
            self.assertEqual(u.versions(b)[q.SQUADS], q.V1)
            self.assertEqual(q.roster(b, "Маяк", TODAY), [q.LENA])
            q.install(b, second, LATER)
            self.assertIsNone(b.read(q.LENA, q.NUMBER, TODAY))
            with b.change():
                b.put(q.LENA, q.NUMBER, 3, TODAY)
            self.assertEqual(u.versions(a), u.versions(b))
            self.assertEqual(u.versions(b), {PERSONS: "Л2", FOOD: "П2", d.CAMP: "ДЛ2", q.SQUADS: "О2"})
            for m in (a, b):
                self.assertEqual(q.collect(m, q.V2, q.V1), second)
                self.assertEqual(m.rows("PRAGMA foreign_key_check"), [])
            self.assertEqual([k.demand(m, TODAY) for m in (a, b)], initial)
            self.assertEqual(a.read(BORIS, u.COPY, TODAY), "Борис · Стол отряда 7 · Отряд Сокол")
            self.assertEqual(q.ticket(a, BORIS, TODAY),
                             "Борис · Стол отряда 7 · Отряд Сокол · Номер в отряде 12")
            self.assertEqual(q.ticket(b, q.LENA, TODAY),
                             "Лена · Обеденный стол 4 · Отряд Маяк · Номер в отряде 3")
            self.assertEqual(q.roster(b, "Маяк", TODAY), [q.LENA])
            self.assertNotIn(q.FILTER, owners(b, u.current(b)))

    def test_install_after_publisher_closed_without_camp(self):
        with q.camps() as (a, _):
            text = q.publish(a, q.V1, JULY)
        with d.catalog() as s, d.build(s, d.request(s, d.CAFE, d.EXAMPLES[d.CAFE])) as (plan, m):
            u.remember(m, s, plan)
            q.install(m, text, JULY)
            self.assertFalse(m.fits(camp.SHIFTS, "Категории"))
            self.assertEqual(members(m, PEOPLE), [])
            d.sample(m)
            with m.change():
                m.put(BORIS, TABLE_NO, 10, TODAY)
                m.put(BORIS, m.read(u.FORM, u.EXTRA), "Сосны", TODAY)
            self.assertEqual(q.ticket(m, BORIS, TODAY), "Борис · Номер стола 10 · Отряд Сосны")

    def test_same_label_different_id(self):
        with q.camps() as (a, b):
            with b.change():
                b.prop("Озеро.Отряд", "Отряд", "Строки")
                b.assign(PEOPLE, "Озеро.Отряд")
                b.put(q.LENA, "Озеро.Отряд", "Местная группа")
            q.install(b, q.publish(a, q.V1, JULY), JULY)
            self.assertEqual(b.read(q.LENA, "Озеро.Отряд"), "Местная группа")
            self.assertIsNone(b.read(q.LENA, b.read(u.FORM, u.EXTRA), TODAY))

    def test_same_id_stops_installation(self):
        with q.camps() as (a, b):
            text = q.publish(a, q.V1, JULY)
            with b.change():
                b.prop(a.read(u.FORM, u.EXTRA), "Чужой смысл", "Целые")
            before = snapshot(b)
            with self.assertRaisesRegex(ValueError, "уже занята"):
                q.install(b, text, JULY)
            self.assertEqual(snapshot(b), before)

    def test_provenance_and_replay(self):
        with q.camps() as (a, b):
            first = q.publish(a, q.V1, JULY)
            second = q.publish(a, q.V2, AUGUST)
            with self.assertRaisesRegex(ValueError, "исходная версия"):
                q.install(b, second, LATER)
            q.install(b, first, JULY)
            state = snapshot(b)
            q.install(b, first, JULY)
            self.assertEqual(snapshot(b), state)
            q.install(b, second, AUGUST)
            with self.assertRaisesRegex(ValueError, "исходная версия"):
                q.install(b, first, LATER)

    def test_direct_local_change_is_reported(self):
        with q.camps() as (a, b):
            q.install(b, q.publish(a, q.V1, JULY), JULY)
            second = q.publish(a, q.V2, AUGUST)
            with b.change():
                b.db.execute("UPDATE field SET v='Команда' WHERE x=? AND a='С.Имя'",
                             (b.read(u.FORM, u.EXTRA),))
            state = snapshot(b)
            with self.assertRaisesRegex(ValueError, "Изменено поставленное"):
                q.install(b, second, AUGUST)
            self.assertEqual(snapshot(b), state)

    def test_mismatched_input(self):
        with q.camps() as (a, b):
            text = q.publish(a, q.V1, JULY)
            with b.change():
                b.db.execute("UPDATE field SET v='Строки' WHERE x=? AND a='С.Тип'", (TABLE_NO,))
                b.db.execute("UPDATE fact SET v='4' WHERE x=? AND p=?", (q.LENA, TABLE_NO))
            with self.assertRaisesRegex(ValueError, "тип результата"):
                q.install(b, text, JULY)

    def test_failure_while_saving_release(self):
        with q.camps() as (a, b):
            text = q.publish(a, q.V1, JULY)
            b.db.execute("""CREATE TRIGGER fail_release BEFORE INSERT ON other_facts
                WHEN NEW.p = 'Текст выпуска'
                BEGIN SELECT RAISE(ABORT, 'Прервана установка'); END""")
            state = snapshot(b)
            with self.assertRaisesRegex(sqlite3.IntegrityError, "Прервана установка"):
                q.install(b, text, JULY)
            self.assertEqual(snapshot(b), state)


if __name__ == "__main__":
    unittest.main()
