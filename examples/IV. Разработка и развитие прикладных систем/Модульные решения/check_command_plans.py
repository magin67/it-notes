"""Опыт 61. Запуск — python check_command_plans.py -v."""

import sqlite3
import unittest
from dataclasses import replace
from itertools import combinations

import command_plans as c
from lunch import BORIS, TODAY, TOMORROW
from shared_people import FULL_NAME, TABLE_NO, V3
from split_name import (FAMILY, ISSUED, KIM, STATUS, V4, VERIFIED,
                        import_name, revision, set_parts, ticket, upgrade)


TODAY_ARGS = {c.PERSON: BORIS, c.DAY: TODAY}
NEXT_ARGS = {c.PERSON: BORIS, c.DAY: TOMORROW}
NAME = "Белов Борис Иванович"
OLD = NAME + " — стол 7"


def descriptions(m):
    """Сравниваем исходные строки, включая номера входов и ссылку на бланк."""
    return m.rows("""SELECT x, p, ctx, v FROM fact WHERE x IN
                   (SELECT x FROM member WHERE c IN (?, ?, ?)) ORDER BY x, p, ctx""",
                  c.COMMANDS, c.NODES, c.VARS)


def names(m):
    return m.rows("SELECT * FROM name_log ORDER BY rev")


class CommandPlans(unittest.TestCase):
    def setUp(self):
        fixture = c.boarding_house()
        self.m = fixture.__enter__()
        self.addCleanup(fixture.__exit__, None, None, None)
        self.g = c.graph(self.m)

    def test_four_affected_and_two_independent(self):
        paths = c.affected(self.g)
        read, write = (c.READ, FULL_NAME), (c.WRITE, FULL_NAME)
        self.assertEqual(set(paths), {(c.PRINT, read), (c.ISSUE, read),
                                      (c.ENVELOPE, read), (c.LOAD, write)})
        self.assertEqual(paths[c.ISSUE, read], ("Взять поле бланка", "Надпись", "Составить талон",
                                                 "Текст талона", "Сохранить талон", "Выдано"))
        self.assertEqual(c.affected(self.g, {write}), {(c.LOAD, write): ("Принять анкету", "Принято")})
        for cmd in self.g.goals:
            old, new = (c.plan(self.g, cmd, v) for v in (V3, V4))
            self.assertEqual(new.source, old.source)
            self.assertEqual(old.steps != new.steps, cmd not in (c.COPY, c.TABLE))
            self.assertFalse(any(n.prop == FULL_NAME for n in new.steps))

    def test_forward_search_agrees_with_commands_for_all_128_cases(self):
        # Контроль в обратном направлении. Начинаем с результатов команд Р3.
        accesses = [(c.READ, p) for p in (FULL_NAME, TABLE_NO, ISSUED, c.CODE)]
        accesses += [(c.WRITE, FULL_NAME), (c.WRITE, ISSUED)]
        for field in (FULL_NAME, c.CODE):
            c.select_field(self.m, field)
            g = c.graph(self.m)
            used = {cmd: {(s.kind, s.prop) for s in c.plan(g, cmd, V3).steps if s.prop}
                    for cmd in g.goals}
            for size in range(len(accesses) + 1):
                for changes in combinations(accesses, size):
                    expected = {(cmd, key) for cmd in used for key in used[cmd].intersection(changes)}
                    paths = c.affected(g, changes)
                    self.assertEqual(set(paths), expected, (field, changes))
                    for (cmd, key), path in paths.items():
                        self.assertEqual(path[-1], g.goals[cmd])

    def test_preflight_and_data_and_descriptions(self):
        m = self.m
        original = descriptions(m)
        before = list(m.db.iterdump())
        plans = {cmd: c.plan(self.g, cmd, V4) for cmd in self.g.goals}
        self.assertEqual(list(m.db.iterdump()), before)
        self.assertEqual(c.run(m, c.plan(self.g, c.PRINT, V3), TODAY_ARGS), OLD)
        with self.assertRaisesRegex(ValueError, "другой редакции"):
            c.run(m, plans[c.PRINT], TODAY_ARGS)
        upgrade(m, VERIFIED)
        self.assertEqual(c.run(m, plans[c.PRINT], TODAY_ARGS), OLD)
        self.assertEqual(c.run(m, plans[c.ENVELOPE], {c.PERSON: BORIS}), NAME)
        self.assertEqual(c.run(m, plans[c.TABLE], NEXT_ARGS), 3)
        set_parts(m, BORIS, revision(m, BORIS), "Беляев", "Борис", "Иванович")
        self.assertEqual(c.run(m, plans[c.PRINT], TODAY_ARGS), ticket(m, BORIS, TODAY))
        issued = c.run(m, plans[c.ISSUE], NEXT_ARGS)
        self.assertEqual(issued, "Беляев Борис Иванович — стол 3")
        self.assertEqual(c.run(m, plans[c.COPY], NEXT_ARGS), issued)
        self.assertEqual(c.run(m, plans[c.COPY], TODAY_ARGS), OLD)
        self.assertEqual(descriptions(m), original)
        self.assertEqual(c.graph(m), self.g)
        self.assertEqual(c.plan(c.graph(m), c.ISSUE, V4), plans[c.ISSUE])

    def test_missing_permission_to_write_is_not_inferred_from_read(self):
        before = list(self.m.db.iterdump())
        methods = {(c.READ, FULL_NAME): c.read_name}
        c.plan(self.g, c.ISSUE, V4, methods)
        with self.assertRaisesRegex(ValueError, "Загрузить анкету.*Запись.*ФИО"):
            c.plan(self.g, c.LOAD, V4, methods)
        with self.assertRaisesRegex(ValueError, "Чтение.*ФИО"):
            c.plan(self.g, c.PRINT, V4, {})
        self.assertEqual(list(self.m.db.iterdump()), before)

    def test_legacy_import_and_new_plan_produce_identical_history(self):
        m = self.m
        original = descriptions(m)
        load = c.plan(self.g, c.LOAD, V4)
        self.assertEqual([s.kind for s in load.steps], [c.LAST, c.PRESENT, c.ACCEPT])
        with c.boarding_house() as other:
            for db in (m, other):
                upgrade(db, VERIFIED)
            mark = revision(m, BORIS)
            initial = len(names(m))
            for text in (NAME, "Белов Б. И.", "Белов Б. И.", "", NAME):
                self.assertEqual(c.run(m, load, {c.PERSON: BORIS, c.LINE: text}), text)
                import_name(other, BORIS, text)
                self.assertEqual(names(m), names(other))
                self.assertEqual(ticket(m, BORIS, TODAY), ticket(other, BORIS, TODAY))
                if revision(m, BORIS) == mark:
                    self.assertEqual(m.read(BORIS, STATUS), "Подтверждено")
                else:
                    self.assertIsNone(m.read(BORIS, FAMILY))
                    self.assertEqual(m.read(BORIS, STATUS), "Уточнить")
        self.assertEqual(len(names(m)) - initial, 3)  # Два повтора строк не дали новых записей.
        self.assertEqual(descriptions(m), original)

    def test_import_in_r3_and_missing_or_unconfirmed_values_in_r4(self):
        m = self.m
        c.run(m, c.plan(self.g, c.LOAD, V3), {c.PERSON: BORIS, c.LINE: "Белов Б."})
        self.assertEqual(m.read(BORIS, FULL_NAME), "Белов Б.")
        with m.change():
            m.db.execute("DELETE FROM fact WHERE x=? AND p=?", (BORIS, FULL_NAME))
        upgrade(m, VERIFIED)
        envelope = c.plan(self.g, c.ENVELOPE, V4)
        self.assertIsNone(c.run(m, envelope, {c.PERSON: BORIS}))
        self.assertEqual(c.run(m, envelope, {c.PERSON: KIM}), "Ким Анна Мария")
        set_parts(m, KIM, revision(m, KIM), "Ким", "Анна Мария", None)
        self.assertEqual(c.run(m, envelope, {c.PERSON: KIM}), "Ким Анна Мария")
        c.run(m, c.plan(self.g, c.LOAD, V4), {c.PERSON: BORIS, c.LINE: "Белов Б."})
        self.assertEqual(c.run(m, envelope, {c.PERSON: BORIS}), "Белов Б.")

    def test_valid_plan_cannot_issue_a_ticket_without_table_number(self):
        m = self.m
        issue = c.plan(self.g, c.ISSUE, V4)
        upgrade(m, VERIFIED)
        with self.assertRaisesRegex(ValueError, "номер стола"):
            c.run(m, issue, {c.PERSON: KIM, c.DAY: TODAY})
        self.assertIsNone(m.read(KIM, ISSUED, TODAY))
        with m.change():
            m.put(KIM, TABLE_NO, 8, TODAY)
        self.assertEqual(c.run(m, issue, {c.PERSON: KIM, c.DAY: TODAY}), "Ким Анна Мария — стол 8")

    def test_new_field_reduces_impact_and_invalidates_only_users_of_setting(self):
        m = self.m
        original = descriptions(m)
        self.assertIsNone(m.read("Взять поле бланка", c.PROP))
        old = {cmd: c.plan(self.g, cmd, V4) for cmd in self.g.goals}
        c.select_field(m, c.CODE)
        other = c.graph(m)
        self.assertEqual({cmd for cmd, _ in c.affected(other)}, {c.ENVELOPE, c.LOAD})
        self.assertEqual(descriptions(m), original)
        upgrade(m, VERIFIED)
        with self.assertRaisesRegex(ValueError, "настройка"):
            c.run(m, old[c.ISSUE], NEXT_ARGS)
        self.assertIsNone(m.read(BORIS, ISSUED, TOMORROW))
        self.assertEqual(c.run(m, old[c.ENVELOPE], {c.PERSON: BORIS}), NAME)
        self.assertEqual(c.run(m, old[c.COPY], TODAY_ARGS), OLD)
        self.assertEqual(c.run(m, c.plan(other, c.PRINT, V4), TODAY_ARGS), "Б-17 — стол 7")
        c.select_field(m, TABLE_NO)
        with self.assertRaisesRegex(ValueError, "типы или контекст"):
            c.graph(m)

    def test_new_client_command_and_different_change_without_changing_search(self):
        with self.m.change():
            c.describe_command(self.m, "Показать надпись", "Надпись")
        g = c.graph(self.m)
        self.assertIn(("Показать надпись", (c.READ, FULL_NAME)), c.affected(g))
        self.assertEqual({cmd for cmd, _ in c.affected(g, {(c.READ, TABLE_NO)})},
                         {c.TABLE, c.PRINT, c.ISSUE})
        self.assertEqual({cmd for cmd, _ in c.affected(g, {(c.WRITE, ISSUED)})}, {c.ISSUE})
        self.assertEqual({cmd for cmd, _ in c.affected(g, {(c.READ, ISSUED)})}, {c.COPY})
        upgrade(self.m, VERIFIED)
        self.assertEqual(c.run(self.m, c.plan(g, "Показать надпись", V4), {c.PERSON: BORIS}), NAME)

    def test_wrong_edition_or_arguments_and_duplicate_issue_leave_no_trace(self):
        m = self.m
        old = c.plan(self.g, c.LOAD, V3)
        upgrade(m, VERIFIED)
        before = list(m.db.iterdump())
        with self.assertRaisesRegex(ValueError, "другой редакции"):
            c.run(m, old, {c.PERSON: BORIS, c.LINE: "Старая программа"})
        with self.assertRaisesRegex(ValueError, "аргумент"):
            c.run(m, c.plan(self.g, c.LOAD, V4), {c.PERSON: TODAY, c.LINE: "Не человек"})
        with self.assertRaises(sqlite3.IntegrityError):
            c.run(m, c.plan(self.g, c.ISSUE, V4), TODAY_ARGS)
        self.assertEqual(list(m.db.iterdump()), before)

    def test_no_cycles_no_two_producers_and_no_missing_step(self):
        steps = c.plan(self.g, c.PRINT, V4).steps
        last = steps[-1]
        with self.assertRaisesRegex(ValueError, "Цикл"):
            c.ordered((*steps[:-1], replace(last, inputs=(last.output, "Стол"))), last.output)
        with self.assertRaisesRegex(ValueError, "Повторный выход"):
            c.ordered((*steps, last), last.output)
        with self.assertRaisesRegex(ValueError, "Нет способа"):
            c.ordered(steps[1:], last.output)
        self.assertEqual(c.ordered(reversed(steps), last.output), steps)

    def test_unknown_operation_blocks_preparation(self):
        with self.m.change():
            self.m.db.execute("UPDATE fact SET v=? WHERE x=? AND p=?",
                              ("Произвольный SQL", "Взять поле бланка", c.KIND))
        with self.assertRaisesRegex(ValueError, "Неизвестная операция"):
            c.graph(self.m)


if __name__ == "__main__":
    unittest.main()
