"""Опыт 60. Запуск — python check_split_name.py -v."""

import sqlite3
import unittest

from lunch import (ANNA, BORIS, VERA, TODAY, TOMORROW, NAME, PEOPLE, BY_REQUEST,
                   INCLUDED, recipients)
from shared_people import (V3, AUTHOR, MOMENT, PREVIOUS, PERSONS, FULL_NAME, TABLE_NO,
                           attach_hotel, cafe, extract, new_person, owners)
from split_name import (V4, KIM, VERIFIED, FAMILY, GIVEN, PATRONYMIC, PARTS, STATUS, METHOD,
                        PRINT_FIELD, ISSUED, TICKET, by_family, client, ticket, import_name, revision,
                        set_parts, upgrade)


def parts(m, person):
    return tuple(m.read(person, p) for p in PARTS)


def history(m, person):
    return m.rows("SELECT raw, family, given_name, patronymic FROM name_log WHERE x=? ORDER BY rev",
                  person)


class SplitName(unittest.TestCase):
    def test_original_installation_from_58_and_lineage(self):
        with cafe() as m:
            extract(m)
            attach_hotel(m)
            old = owners(m, V3)
            upgrade(m, {})
            self.assertEqual(owners(m, V3), old)
            self.assertEqual(owners(m, V4), old | dict.fromkeys((*PARTS, STATUS), PERSONS))
            self.assertEqual(m.read(V4, PREVIOUS), V3)
            self.assertEqual(m.attr(V4, AUTHOR), "Разработчик В")
            self.assertGreater(m.attr(V4, MOMENT), m.attr(V3, MOMENT))
            self.assertEqual(m.read(FULL_NAME, METHOD, V3), "Введённая строка")
            self.assertEqual(m.read(FULL_NAME, METHOD, V4), "Из частей либо введённая строка")
            self.assertEqual(m.read(BORIS, STATUS), "Уточнить")
            self.assertEqual(m.read(BORIS, FULL_NAME), "Белов Борис Иванович")

    def test_preserve_people_facts_and_local_additions(self):
        with client() as m:
            with m.change():
                m.prop("Наше поле", "Фамилия", "Строки")
                m.assign(PEOPLE, "Наше поле")
                m.put(BORIS, "Наше поле", "Белов (группа 2)")
            physical = ['"Физические лица"', '"Заявки"', '"Проживания"']
            before = {t: set(m.rows(f"SELECT * FROM {t}"))
                      for t in [*physical, "ref", "field", "assignment", "extra", "fact"]}
            upgrade(m, VERIFIED)
            for t, rows in before.items():
                now = set(m.rows(f"SELECT * FROM {t}"))
                self.assertTrue(rows <= now, t)
                if t in physical:
                    self.assertEqual(now, rows)
            self.assertEqual(m.read(TICKET, PRINT_FIELD), FULL_NAME)
            self.assertEqual(m.read(BORIS, "Наше поле"), "Белов (группа 2)")
            self.assertNotIn(ISSUED, owners(m, V4))
            self.assertEqual(m.read(BORIS, TABLE_NO, TOMORROW), 3)
            self.assertEqual(recipients(m, TODAY, INCLUDED), [ANNA, BORIS, VERA])
            self.assertEqual(recipients(m, TODAY, BY_REQUEST), [BORIS, VERA])
            self.assertEqual(recipients(m, TOMORROW, BY_REQUEST), [BORIS])
            self.assertEqual(m.rows("PRAGMA integrity_check"), [("ok",)])
            self.assertEqual(m.rows("PRAGMA foreign_key_check"), [])
            for person, verified in VERIFIED.items():
                self.assertEqual(parts(m, person), verified)
                self.assertEqual(m.read(person, STATUS), "Подтверждено")
                self.assertEqual(history(m, person), [(" ".join(verified), None, None, None),
                                                       (None, *verified)])

    def test_same_ticket_program_new_surname_and_old_print(self):
        with client() as m:
            old = "Белов Борис Иванович — стол 7"
            self.assertEqual(ticket(m, BORIS, TODAY), old)
            upgrade(m, VERIFIED)
            self.assertEqual(ticket(m, BORIS, TODAY), old)
            set_parts(m, BORIS, revision(m, BORIS), "Беляев", "Борис", "Иванович")
            self.assertEqual(ticket(m, BORIS, TODAY), "Беляев Борис Иванович — стол 7")
            self.assertEqual(m.read(BORIS, ISSUED, TODAY), old)
            self.assertEqual(recipients(m, TODAY, INCLUDED), [ANNA, BORIS, VERA])
            with m.change():
                m.put(BORIS, ISSUED, ticket(m, BORIS, TOMORROW), TOMORROW)
            self.assertEqual(m.read(BORIS, ISSUED, TOMORROW), "Беляев Борис Иванович — стол 3")

    def test_ambiguous_text_no_patronymic_and_short_name(self):
        with client() as m:
            upgrade(m, VERIFIED)
            self.assertEqual(m.read(KIM, STATUS), "Уточнить")
            self.assertEqual(parts(m, KIM), (None, None, None))
            set_parts(m, KIM, revision(m, KIM), "Ким", "Анна Мария", None)
            self.assertEqual(parts(m, KIM), ("Ким", "Анна Мария", None))
            self.assertEqual(m.attr(KIM, NAME), "Аня")
            self.assertEqual(m.read(KIM, FULL_NAME), "Ким Анна Мария")
            self.assertEqual(m.read(KIM, STATUS), "Подтверждено")

    def test_list_by_surname_accounts_for_every_person(self):
        with client() as m:
            upgrade(m, VERIFIED)
            self.assertEqual(by_family(m), ([("Белов", BORIS), ("Лукина", ANNA),
                                              ("Орлова", VERA)], [KIM]))
            set_parts(m, KIM, revision(m, KIM), "Ким", "Анна Мария", None)
            import_name(m, BORIS, "Белов Б. И.")
            self.assertEqual(by_family(m), ([("Ким", KIM), ("Лукина", ANNA),
                                              ("Орлова", VERA)], [BORIS]))

    def test_data_changed_after_verification(self):
        with client() as m:
            text = "  Белова  Б. И. "
            import_name(m, BORIS, text)
            upgrade(m, VERIFIED)
            self.assertEqual(m.read(BORIS, FULL_NAME), text)
            self.assertEqual(history(m, BORIS), [(text, None, None, None)])
            self.assertEqual(m.read(BORIS, STATUS), "Уточнить")

    def test_import_identical_line_then_new_line_and_stale_card(self):
        with client() as m:
            upgrade(m, VERIFIED)
            seen = revision(m, BORIS)
            initial = m.read(BORIS, FULL_NAME)
            import_name(m, BORIS, initial)
            self.assertEqual(revision(m, BORIS), seen)
            self.assertEqual(parts(m, BORIS), VERIFIED[BORIS])
            import_name(m, BORIS, "Белов Б. И.")
            self.assertEqual(ticket(m, BORIS, TODAY), "Белов Б. И. — стол 7")
            self.assertEqual(parts(m, BORIS), (None, None, None))
            self.assertEqual(m.read(BORIS, STATUS), "Уточнить")
            self.assertEqual(history(m, BORIS)[-2], (None, *VERIFIED[BORIS]))
            import_name(m, BORIS, initial)  # Текст снова тот же. Запись уже другая.
            with self.assertRaisesRegex(ValueError, "уже изменились"):
                set_parts(m, BORIS, seen, *VERIFIED[BORIS])
            self.assertEqual(m.read(BORIS, STATUS), "Уточнить")
            set_parts(m, BORIS, revision(m, BORIS), *VERIFIED[BORIS])
            self.assertEqual(m.read(BORIS, STATUS), "Подтверждено")

    def test_missing_empty_and_new_name(self):
        with client() as m:
            import_name(m, VERA, "")
            with m.change():
                m.db.execute("DELETE FROM fact WHERE x=? AND p=?", (ANNA, FULL_NAME))
            upgrade(m, VERIFIED)
            self.assertEqual(m.read(VERA, FULL_NAME), "")
            self.assertEqual(m.read(VERA, STATUS), "Уточнить")
            self.assertIsNone(m.read(ANNA, FULL_NAME))
            self.assertIsNone(m.read(ANNA, STATUS))
            import_name(m, ANNA, "Лукина А. П.")
            self.assertEqual(m.read(ANNA, STATUS), "Уточнить")
            new_person(m, "Ф5", "Лев", "Фролов Лев")
            self.assertEqual(m.read("Ф5", FULL_NAME), "Фролов Лев")
            self.assertIsNone(m.read("Ф5", PATRONYMIC))
            self.assertEqual(m.read("Ф5", STATUS), "Уточнить")

    def test_partial_edit_duplicate_and_wrong_context_are_rejected(self):
        with client() as m:
            upgrade(m, VERIFIED)
            before = history(m, BORIS)
            for action in (
                lambda: m.put(BORIS, FULL_NAME, "Повтор"),
                lambda: m.put(ANNA, FULL_NAME, "Вне контекста", TODAY),
                lambda: m.put(KIM, GIVEN, "Анна"),
                lambda: m.db.execute("UPDATE fact SET v='А' WHERE p=?", (FAMILY,)),
                lambda: m.db.execute("DELETE FROM fact WHERE p=?", (FULL_NAME,)),
                lambda: m.db.execute("DELETE FROM name_log"),
                lambda: m.db.execute("UPDATE name_log SET raw='А'"),
            ):
                with self.assertRaises(sqlite3.IntegrityError), m.change():
                    action()
            with self.assertRaises(sqlite3.IntegrityError):
                set_parts(m, BORIS, revision(m, BORIS), "Белов", " ", None)
            self.assertEqual(history(m, BORIS), before)
            self.assertEqual(parts(m, BORIS), VERIFIED[BORIS])

    def test_incompatible_source_and_repeated_upgrade(self):
        with client() as m:
            with m.change():
                m.assign("Дни", FULL_NAME)
            before = list(m.db.iterdump())
            with self.assertRaisesRegex(ValueError, "исходное описание"):
                upgrade(m, VERIFIED)
            self.assertEqual(list(m.db.iterdump()), before)
        with client() as m:
            upgrade(m, VERIFIED)
            before = list(m.db.iterdump())
            with self.assertRaisesRegex(ValueError, "редакция Р3"):
                upgrade(m, VERIFIED)
            self.assertEqual(list(m.db.iterdump()), before)

    def test_dependent_sql_view_stops_upgrade(self):
        with client() as m:
            m.db.execute("CREATE VIEW local_names AS SELECT x, v FROM fact WHERE p='ФИО'")
            before = list(m.db.iterdump())
            with self.assertRaisesRegex(ValueError, "зависимость"):
                upgrade(m, VERIFIED)
            self.assertEqual(list(m.db.iterdump()), before)
            self.assertEqual(m.rows("SELECT v FROM local_names WHERE x=?", BORIS),
                             [("Белов Борис Иванович",)])

    def test_late_failure_rolls_back_schema_data_and_metadata_then_retry(self):
        with client() as m:
            m.db.execute("""CREATE TRIGGER interrupt_upgrade BEFORE INSERT ON ref
                            WHEN NEW.id='Р4' BEGIN SELECT RAISE(ABORT, 'Сбой перед записью Р4'); END""")
            before = list(m.db.iterdump())
            with self.assertRaisesRegex(sqlite3.IntegrityError, "Сбой перед записью Р4"):
                upgrade(m, VERIFIED)
            self.assertFalse(m.db.in_transaction)
            self.assertEqual(list(m.db.iterdump()), before)
            self.assertEqual(m.rows("SELECT type FROM sqlite_schema WHERE name='fact'"), [("table",)])
            self.assertEqual(ticket(m, BORIS, TODAY), "Белов Борис Иванович — стол 7")
            m.db.execute("DROP TRIGGER interrupt_upgrade")
            upgrade(m, VERIFIED)
            self.assertEqual(parts(m, BORIS), VERIFIED[BORIS])
            self.assertEqual(m.read(V4, PREVIOUS), V3)


if __name__ == "__main__":
    unittest.main()
