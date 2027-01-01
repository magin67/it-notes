"""Опыт 66. Запуск — python check_medicine_history.py -v."""

import sqlite3
import unittest
from unittest.mock import patch

import _module_paths
from check_module_update import snapshot
import kitchen_orders as k
import medicine_history as h
import module_delivery as d
import module_update as u
from lunch import BORIS, VERA, INCLUDED
from shared_people import owners
from storage import members


class MedicineHistory(unittest.TestCase):
    def setUp(self):
        context = h.base()
        self.source, self.m = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)

    def enable(self, moment=h.CONNECT):
        return h.switch(self.source, self.m, d.PRESCRIBED, moment)

    def disable(self):
        return h.switch(self.source, self.m, d.REGULAR, h.DISCONNECT, exclude=[k.MEDICINE])

    def test_four_days_and_five_installations(self):
        m = self.m
        old = u.current(m)
        original = u.versions(m)
        ticket = u.local_ticket(m, BORIS, h.D1)
        self.assertFalse(m.fits(k.ORDERS, "Категории"))
        first = self.enable()
        self.assertEqual(u.versions(m), original | {k.MEDICINE: "М2"})
        one = k.prescribe(m, BORIS, h.D2, k.B)
        future = k.prescribe(m, BORIS, h.D4, k.B)
        day2 = h.serve(m, h.D2)
        saved = h.history(m, day2, BORIS)
        self.assertEqual(saved, h.Answer(h.D2, first, d.DIET, "М2", k.SECOND, one, k.B))

        before = snapshot(m)
        with self.assertRaisesRegex(ValueError, "НЗ2 на Д4"):
            self.disable()
        self.assertEqual(snapshot(m), before)
        h.withdraw(m, future, "Отозвал врач")
        off = self.disable()
        self.assertEqual(u.versions(m), original)
        self.assertEqual(owners(m, off), owners(m, old))
        self.assertNotIn(k.ORDERS, owners(m, off))
        self.assertEqual(owners(m, first)[k.ORDERS], k.MEDICINE)
        self.assertTrue(m.fits(k.ORDERS, "Категории"))
        self.assertIsNone(m.read(INCLUDED, k.CHOICE))
        self.assertEqual(k.demand(m, h.D2)[0][BORIS], k.FIRST)
        self.assertEqual(h.open_reviews(m), [])
        with patch.object(k, "select_menu", side_effect=AssertionError("Пересчёт")):
            self.assertEqual(h.history(m, day2, BORIS), saved)
        day3 = h.serve(m, h.D3)
        self.assertEqual(h.history(m, day3, BORIS),
                         h.Answer(h.D3, off, d.USUAL, None, k.FIRST, None, None))

        definitions = set(m.rows("SELECT id FROM ref WHERE issuer IN ('Категории','Свойства','Атрибуты')"))
        again = self.enable(h.RETURN)
        self.assertEqual(definitions, set(m.rows(
            "SELECT id FROM ref WHERE issuer IN ('Категории','Свойства','Атрибуты')")))
        self.assertEqual(owners(m, again), owners(m, first))
        self.assertEqual(members(m, k.ORDERS), [one, future])
        self.assertEqual(m.read(future, h.WITHDRAWN), "Отозвал врач")
        self.assertIsNone(m.read(BORIS, k.ACTIVE, h.D4))
        self.assertEqual(k.demand(m, h.D4)[0][BORIS], k.FIRST)
        three = k.prescribe(m, BORIS, h.D4, k.B)
        self.assertEqual(three, "НЗ3")
        day4 = h.serve(m, h.D4)
        self.assertEqual(h.history(m, day4, BORIS),
                         h.Answer(h.D4, again, d.DIET, "М2", k.SECOND, three, k.B))
        self.assertEqual(h.history(m, day2, BORIS), saved)
        self.assertEqual(h.history(m, day3, BORIS).edition, off)
        self.assertEqual(h.history(m, "ЗК1", BORIS).edition, u.FIRST)
        self.assertEqual(members(m, u.EDITIONS), [u.FIRST, old, first, off, again])
        self.assertEqual(u.local_ticket(m, BORIS, h.D1), ticket)
        self.assertEqual(m.rows("PRAGMA foreign_key_check"), [])

    def test_as_of_at_both_boundaries(self):
        m = self.m
        first = self.enable()
        off = self.disable()
        again = self.enable(h.RETURN)
        self.assertEqual(h.edition_at(m, h.CONNECT), first)
        self.assertEqual(h.edition_at(m, "2026-08-12 07:59"), first)
        self.assertEqual(h.edition_at(m, h.DISCONNECT), off)
        self.assertEqual(h.edition_at(m, "2026-08-19 07:59"), off)
        self.assertEqual(h.edition_at(m, h.RETURN), again)
        with self.assertRaisesRegex(ValueError, "ещё не создана"):
            h.edition_at(m, "2026-07-01 00:00")
        with self.assertRaisesRegex(ValueError, "порядок редакций"):
            self.disable()

    def test_cannot_keep_dependent_rule(self):
        self.enable()
        before = snapshot(self.m)
        with self.assertRaisesRegex(ValueError, "исключён модуль.*Медицина"):
            h.switch(self.source, self.m, d.PRESCRIBED, h.DISCONNECT, exclude=[k.MEDICINE])
        self.assertEqual(snapshot(self.m), before)

    def test_accepted_sheet_and_amendment_have_different_reasons(self):
        m = self.m
        self.enable()
        one = k.prescribe(m, BORIS, h.D2, k.B)
        original = k.prepare(m, h.D2)
        with self.assertRaisesRegex(ValueError, "ещё не приняла"):
            h.close_day(m, h.D2)
        k.accept(m, original)
        two = k.prescribe(m, BORIS, h.D2, k.A)
        self.assertEqual(h.open_reviews(m), [original])
        with self.assertRaisesRegex(ValueError, "Пересчитайте"):
            h.close_day(m, h.D2)
        with self.assertRaisesRegex(ValueError, "Не закрыт обед за Д2"):
            self.disable()
        amendment = h.serve(m, h.D2)
        self.disable()
        self.assertEqual(m.read(BORIS, k.ACTIVE, h.D2), two)
        self.assertEqual(h.history(m, original, BORIS).prescription, one)
        self.assertEqual(h.history(m, original, BORIS).diet, k.B)
        self.assertEqual(h.history(m, amendment, BORIS).prescription, two)
        self.assertEqual(h.history(m, amendment, BORIS).diet, k.A)

    def test_same_lunch_different_reasons(self):
        m = self.m
        self.enable()
        order = k.prescribe(m, BORIS, h.D2, k.A)
        sheet = h.serve(m, h.D2)
        self.disable()
        normal = h.serve(m, h.D3)
        a, b, c = (h.history(m, doc, person) for doc, person in
                   [(sheet, BORIS), (sheet, VERA), (normal, BORIS)])
        self.assertEqual({a.menu, b.menu, c.menu}, {k.FIRST})
        self.assertEqual([(x.version, x.prescription) for x in (a, b, c)],
                         [("М2", order), ("М2", None), (None, None)])

    def test_no_new_orders_while_off_and_no_late_sheet(self):
        m = self.m
        self.enable()
        k.prescribe(m, BORIS, h.D2, k.B)
        h.serve(m, h.D2)
        self.disable()
        before = snapshot(m)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "не входит"):
            k.prescribe(m, BORIS, h.D3, k.B)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "уже закрыт"):
            k.prepare(m, h.D2)
        self.assertEqual(snapshot(m), before)
        h.serve(m, h.D3)
        self.enable(h.RETURN)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "уже закрыт"):
            k.prescribe(m, BORIS, h.D3, k.B)

    def test_withdrawal_is_explicit_and_targets_the_active_document(self):
        m = self.m
        self.enable()
        old = k.prescribe(m, BORIS, h.D4, k.A)
        active = k.prescribe(m, BORIS, h.D4, k.B)
        with self.assertRaisesRegex(ValueError, "уже не действует"):
            h.withdraw(m, old, "Отзыв")
        with self.assertRaisesRegex(ValueError, "основание"):
            h.withdraw(m, active, "")
        self.assertEqual(m.read(BORIS, k.ACTIVE, h.D4), active)
        k.prepare(m, h.D4)
        with self.assertRaisesRegex(ValueError, "уже есть задание"):
            h.withdraw(m, active, "Отзыв")

    def test_incomplete_reconnection_keeps_archive(self):
        m = self.m
        self.enable()
        k.prescribe(m, BORIS, h.D2, k.B)
        sheet = h.serve(m, h.D2)
        off = self.disable()
        # Повреждение местного соответствия не изменяет уже выданное задание.
        with m.change():
            m.db.execute("DELETE FROM fact WHERE x=? AND p=?", (k.B, k.MATCH))
        before = snapshot(m)
        with self.assertRaisesRegex(ValueError, "Не задан обед"):
            self.enable(h.RETURN)
        self.assertEqual(snapshot(m), before)
        self.assertEqual(u.current(m), off)
        self.assertEqual(h.history(m, sheet, BORIS).menu, k.SECOND)

    def test_incomplete_explanation_is_an_error(self):
        m = self.m
        self.enable()
        ref = k.prescribe(m, BORIS, h.D2, k.B)
        sheet = h.serve(m, h.D2)
        self.disable()
        with m.change():
            m.db.execute("DELETE FROM fact WHERE x=? AND p=?", (ref, k.DIET))
        with self.assertRaisesRegex(ValueError, "Не подтверждено"):
            h.history(m, sheet, BORIS)
        with self.assertRaisesRegex(ValueError, "строка задания"):
            h.history(m, sheet, "Ф999")

    def test_rollback_during_detachment(self):
        m = self.m
        self.enable()
        m.db.execute("""CREATE TRIGGER fail_detach BEFORE DELETE ON other_facts
            WHEN OLD.p = 'Модуль описания' AND OLD.v = 'Медицина'
            BEGIN SELECT RAISE(ABORT, 'Сбой отключения'); END""")
        before = snapshot(m)
        with self.assertRaisesRegex(sqlite3.IntegrityError, "Сбой отключения"):
            self.disable()
        self.assertEqual(snapshot(m), before)
        self.assertEqual(m.read(INCLUDED, k.CHOICE), k.BY_DIET)
        k.prescribe(m, BORIS, h.D2, k.B)
        self.assertEqual(k.demand(m, h.D2)[0][BORIS], k.SECOND)


if __name__ == "__main__":
    unittest.main()
