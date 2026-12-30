"""Опыт 62. Запуск — python check_kitchen_orders.py -v."""

import unittest
from collections import Counter
from unittest.mock import patch

import kitchen_orders as k
from command_plans import boarding_house
from lunch import ANNA, BORIS, VERA, TODAY, TOMORROW, INCLUDED, PEOPLE, recipients
from shared_people import FOOD, PERSONS, PREVIOUS, owners
from split_name import KIM, V4, VERIFIED, ticket, upgrade


INITIAL = Counter({k.SOUP: 3, k.CUTLET: 3})
TARGET = Counter({k.SOUP: 3, k.CUTLET: 2, k.BAKE: 1})
ADJUST = {k.CUTLET: -1, k.BAKE: 1}


class KitchenOrders(unittest.TestCase):
    def test_modules_and_local_rule(self):
        with boarding_house() as m:
            upgrade(m, VERIFIED)
            before = owners(m, V4)
            k.add_kitchen(m)
            self.assertFalse(m.fits(k.MEDICINE, "Модули"))
            first = k.prepare(m, TODAY)
            self.assertEqual(k.values(m, first, k.CHANGE), INITIAL)
            k.attach_medicine(m)
            k.prescribe(m, BORIS, TODAY, k.B)
            self.assertEqual(k.to_review(m), [])  # Пока пансионат не связал назначения и меню.
            k.connect(m)
            self.assertEqual(k.to_review(m), [first])
            self.assertEqual(k.demand(m, TODAY)[2], TARGET)
            self.assertEqual(recipients(m, TODAY, INCLUDED), [ANNA, BORIS, VERA])
            self.assertEqual(ticket(m, BORIS, TODAY), "Белов Борис Иванович — стол 7")
            self.assertEqual(owners(m, V4), before)
            self.assertEqual(m.read(k.V6, PREVIOUS), k.V5)
            catalog = owners(m, k.V6)
            self.assertEqual(catalog[PEOPLE], PERSONS)
            self.assertEqual(catalog[k.PORTIONS], FOOD)
            self.assertEqual(catalog[k.ACTIVE], k.MEDICINE)
            self.assertNotIn(k.MATCH, catalog)

    def test_replace_before_acceptance_and_reject_stale_document(self):
        with k.sanatorium() as m:
            first, second = k.scenario(m, None)
            self.assertEqual(m.read(second, k.REPLACES), first)
            self.assertIsNone(m.read(second, k.BASE))
            self.assertEqual(k.values(m, first, k.CHANGE), INITIAL)
            self.assertEqual(k.values(m, second, k.CHANGE), TARGET)
            old = m.read(first, k.REASON, BORIS)
            new = m.read(second, k.REASON, BORIS)
            self.assertEqual(m.read(new, k.PRIOR), old)
            self.assertEqual([m.read(x, k.DIET) for x in (old, new)], [k.A, k.B])
            self.assertEqual(k.totals(m, TODAY), (Counter(), Counter()))
            with self.assertRaisesRegex(ValueError, "новое задание"):
                k.accept(m, first)
            self.assertTrue(k.accept(m, second))
            self.assertEqual(k.totals(m, TODAY), (TARGET, Counter()))

    def test_accepted_task_needs_a_separate_confirmation(self):
        with k.sanatorium() as m:
            first, second = k.scenario(m, 0)
            self.assertEqual(m.read(second, k.BASE), first)
            self.assertIsNone(m.read(second, k.REPLACES))
            self.assertEqual(k.values(m, second, k.CHANGE), ADJUST)
            self.assertEqual(k.totals(m, TODAY)[0], INITIAL)
            with self.assertRaisesRegex(ValueError, "новое задание"):
                k.cook(m, first, k.CUTLET, 1)
            with self.assertRaisesRegex(ValueError, "не приняла"):
                k.cook(m, second, k.BAKE, 1)
            self.assertEqual(k.prepare(m, TODAY), second)
            self.assertTrue(k.accept(m, second))
            self.assertFalse(k.accept(m, second))
            self.assertFalse(k.accept(m, first))
            self.assertEqual(k.prepare(m, TODAY), second)
            self.assertEqual(k.sheets(m, TODAY), [first, second])
            self.assertEqual(k.totals(m, TODAY)[0], TARGET)

    def test_one_two_or_three_cutlets_ready(self):
        for count in (1, 2, 3):
            with self.subTest(cooked=count), k.sanatorium() as m:
                first, second = k.scenario(m, count)
                self.assertEqual(k.values(m, first, k.CHANGE), INITIAL)
                self.assertEqual(m.read(second, k.READY, k.CUTLET), count)
                self.assertEqual(k.values(m, second, k.CHANGE),
                                 ADJUST if count <= 2 else {k.BAKE: 1})
                extra = {} if count <= 2 else {k.CUTLET: 1}
                self.assertEqual(k.values(m, second, k.EXTRA), extra)
                k.accept(m, second)
                accepted, ready = k.totals(m, TODAY)
                self.assertEqual(ready, Counter({k.CUTLET: count}))
                self.assertEqual(accepted - ready, TARGET - ready)
                for dish, qty in (accepted - ready).items():
                    k.cook(m, second, dish, qty)
                final, done = k.totals(m, TODAY)
                self.assertEqual(done, final)
                self.assertEqual(done, TARGET + Counter(extra))
                self.assertEqual(k.prepare(m, TODAY), second)
                self.assertEqual(m.rows("PRAGMA foreign_key_check"), [])
                self.assertEqual(m.rows("PRAGMA integrity_check"), [("ok",)])

    def test_other_day_and_non_recipient_do_not_change_today(self):
        with k.sanatorium() as m:
            first = k.prepare(m, TODAY)
            future = k.prepare(m, TOMORROW)
            k.prescribe(m, KIM, TODAY, k.B)
            k.prescribe(m, BORIS, TOMORROW, k.B)
            self.assertEqual(k.to_review(m), [future])
            self.assertEqual(k.prepare(m, TODAY), first)
            self.assertNotIn(KIM, k.demand(m, TODAY)[0])
            self.assertEqual(k.demand(m, TOMORROW)[2], {k.SOUP: 1, k.BAKE: 1})
            k.accept(m, first)
            k.cook(m, first, k.SOUP, 2)
            self.assertEqual(k.totals(m, TOMORROW), (Counter(), Counter()))

    def test_swap_between_two_people_with_unchanged_totals(self):
        with k.sanatorium() as m:
            k.prescribe(m, ANNA, TODAY, k.B)
            first = k.prepare(m, TODAY)
            k.accept(m, first)
            k.prescribe(m, ANNA, TODAY, k.A)
            k.prescribe(m, BORIS, TODAY, k.B)
            self.assertEqual(k.to_review(m), [first])
            second = k.prepare(m, TODAY)
            self.assertEqual(k.values(m, first, k.NEED), k.values(m, second, k.NEED))
            self.assertEqual(k.values(m, second, k.CHANGE), {})
            self.assertEqual(m.read(first, k.MENU, ANNA), k.SECOND)
            self.assertEqual(m.read(second, k.MENU, ANNA), k.FIRST)
            self.assertEqual(m.read(second, k.MENU, BORIS), k.SECOND)
            k.accept(m, second)
            self.assertEqual(k.totals(m, TODAY)[0], TARGET)

    def test_unmapped_diet_is_not_the_same_as_no_prescription(self):
        with k.sanatorium() as m:
            first = k.prepare(m, TODAY)
            with m.change():
                m.register("Рацион В", k.DIETS)
            ref = k.prescribe(m, BORIS, TODAY, "Рацион В")
            for action in (lambda: k.prepare(m, TODAY), lambda: k.accept(m, first)):
                with self.assertRaisesRegex(ValueError, "Не указан обед"):
                    action()
            self.assertEqual(m.read(BORIS, k.ACTIVE, TODAY), ref)
            self.assertEqual(k.sheets(m, TODAY), [first])
            self.assertIsNone(m.read(first, k.SIGN))
            with m.change():
                m.put("Рацион В", k.MATCH, k.SECOND)
            self.assertEqual(k.values(m, k.prepare(m, TODAY), k.CHANGE), TARGET)

    def test_pending_amendment_is_not_counted_twice(self):
        with k.sanatorium() as m:
            first, second = k.scenario(m, 0)
            k.prescribe(m, ANNA, TODAY, k.B)
            with self.assertRaisesRegex(ValueError, "Обеды изменились"):
                k.accept(m, second)
            third = k.prepare(m, TODAY)
            self.assertEqual(m.read(third, k.BASE), first)
            self.assertEqual(m.read(third, k.REPLACES), second)
            self.assertEqual(k.values(m, third, k.CHANGE), {k.CUTLET: -2, k.BAKE: 2})
            k.accept(m, third)
            self.assertEqual(k.totals(m, TODAY)[0], {k.SOUP: 3, k.CUTLET: 1, k.BAKE: 2})

    def test_return_to_original_menu_uses_the_surplus(self):
        with k.sanatorium() as m:
            _, second = k.scenario(m, 3)
            k.accept(m, second)
            k.prescribe(m, BORIS, TODAY, k.A)
            third = k.prepare(m, TODAY)
            self.assertEqual(m.read(third, k.BASE), second)
            self.assertEqual(k.values(m, third, k.CHANGE), {k.BAKE: -1})
            self.assertEqual(k.values(m, third, k.EXTRA), {})
            self.assertEqual(k.values(m, second, k.EXTRA), {k.CUTLET: 1})
            k.accept(m, third)
            self.assertEqual(k.totals(m, TODAY), (INITIAL, Counter({k.CUTLET: 3})))

    def test_no_execution_without_current_accepted_balance(self):
        with k.sanatorium() as m:
            first = k.prepare(m, TODAY)
            k.accept(m, first)
            for count in (-1, 0, 1.5, 4):
                with self.assertRaisesRegex(ValueError, "остаток"):
                    k.cook(m, first, k.CUTLET, count)
            k.cook(m, first, k.CUTLET, 2)
            with self.assertRaisesRegex(ValueError, "остаток"):
                k.cook(m, first, k.CUTLET, 2)
            k.prescribe(m, BORIS, TODAY, k.B)
            with self.assertRaisesRegex(ValueError, "Обеды изменились"):
                k.cook(m, first, k.CUTLET, 1)
            self.assertEqual(k.totals(m, TODAY)[1], {k.CUTLET: 2})

    def test_failure_does_not_lose_prescription_or_leave_half_an_amendment(self):
        with k.sanatorium() as m:
            first = k.prepare(m, TODAY)
            k.accept(m, first)
            k.prescribe(m, BORIS, TODAY, k.B)
            before = list(m.db.iterdump())
            with patch.object(m, "validate", side_effect=ValueError("Сбой перед фиксацией")):
                with self.assertRaisesRegex(ValueError, "Сбой"):
                    k.prepare(m, TODAY)
            self.assertEqual(list(m.db.iterdump()), before)
            self.assertEqual(k.to_review(m), [first])
            second = k.prepare(m, TODAY)
            self.assertEqual(k.values(m, second, k.CHANGE), ADJUST)

    def test_all_126_small_balances(self):
        for accepted in range(6):
            for ready in range(accepted + 1):
                for need in range(6):
                    line = k.Line(need, accepted, ready)
                    left = accepted + line.change - ready
                    self.assertGreaterEqual(left, 0)
                    self.assertGreaterEqual(line.extra, 0)
                    self.assertEqual(ready + left, need + line.extra)
                    self.assertEqual(left * line.extra, 0)


if __name__ == "__main__":
    unittest.main()
