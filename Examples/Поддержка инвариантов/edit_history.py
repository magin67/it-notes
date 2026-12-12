"""Учебный пример «История ручного ввода». Python 3.10+, стандартная библиотека.

P — цена в копейках, Q — количество в штуках, S — сумма в копейках.
В перечислении методов один шаг меняет максимум одно дополнительное поле.
"""

import unittest
from dataclasses import dataclass
from itertools import permutations, product


# При одинаковой защите дешевле пересчитать сумму, затем цену и лишь потом количество.
OUTPUTS = ("S", "P", "Q")


class NoPlan(ValueError):
    """Нет разрешённого одношагового пересчёта."""


@dataclass(frozen=True)
class Row:
    P: int
    Q: int
    S: int
    manual: tuple[str, ...] = ()  # Только действующие значения, от новых к старым.

    def values(self):
        return {"P": self.P, "Q": self.Q, "S": self.S}


def consistent(values):
    return values["P"] * values["Q"] == values["S"]


def calculate(target, draft):
    """Деление допустимо лишь при точном результате в выбранных единицах."""
    if target == "S":
        return draft["P"] * draft["Q"]
    divisor = draft["Q" if target == "P" else "P"]
    if divisor == 0:
        raise ArithmeticError("нулевой делитель")
    result, remainder = divmod(draft["S"], divisor)
    if remainder:
        raise ArithmeticError(f'{draft["S"]} не делится на {divisor} нацело')
    return result


def restore(row, patch, *, manual=False, policy="history", pinned=()):
    """Одна операция. Пакет внешних значений не задаёт порядка ручного ввода."""
    before = row.values()
    pinned = set(pinned)
    if not patch or not patch.keys() <= before.keys() or not pinned <= before.keys():
        raise ValueError("Нужны известные поля и непустая правка")
    if len(set(row.manual)) != len(row.manual) or not set(row.manual) <= before.keys():
        raise ValueError("Некорректная история")
    if policy not in ("history", "fixed", "lock") or (manual and len(patch) != 1):
        raise ValueError("Режим или число полей ручной правки")
    if not all(type(v) is int and v >= 0 for v in (*before.values(), *patch.values())):
        raise ValueError("Ожидаются неотрицательные целые числа")
    if not consistent(before):
        raise ValueError("До правки строка уже была несогласованной")

    draft = before | patch
    if draft == before:
        return row
    blocked = set(patch) | pinned
    if policy == "lock":
        blocked.update(row.manual)
    if not consistent(draft):
        targets = [k for k in OUTPUTS if k not in blocked]
        if policy == "history":
            # 0 — у текущего значения нет ручной метки. Больше — важнее сохранить.
            rank = {key: i for i, key in enumerate(reversed(row.manual), 1)}
            targets.sort(key=lambda k: rank.get(k, 0))  # Сортировка устойчива.
        reasons = []
        for key in targets:
            try:
                value = calculate(key, draft)
            except ArithmeticError as error:
                reasons.append(f"{key} — {error}")
                continue
            if consistent(draft | {key: value}):
                draft[key] = value
                break
            reasons.append(f"{key} — равенство не восстановлено")
        else:
            reasons.append("Запрещена автоматическая запись в " + ", ".join(sorted(blocked)))
            raise NoPlan(". ".join(reasons))

    # Отметки принадлежат конкретным значениям. Обновляем только при успехе.
    kept = tuple(k for k in row.manual if before[k] == draft[k])
    history = tuple(patch) + kept if manual else kept
    return Row(**draft, manual=history)


def edit(row, key, value, **options):
    return restore(row, {key: value}, manual=True, **options)


def change_lines(lines, patches):
    """Изменения заданы по ключу строки. При отказе исходный словарь не меняется."""
    result = lines.copy()
    for key, patch in patches.items():
        result[key] = restore(lines[key], patch)
    return result


class Edits(unittest.TestCase):
    def test_correct_equality_can_hide_lost_input(self):
        before = Row(10000, 2, 20000)
        wrong = before
        self.assertTrue(consistent(wrong.values()))
        self.assertNotEqual(wrong.S, 30000)
        self.assertEqual(edit(before, "S", 30000), Row(15000, 2, 30000, ("S",)))

    def test_same_visible_row_different_order(self):
        start = Row(8000, 4, 32000)
        a = edit(edit(start, "P", 10000), "Q", 2)
        b = edit(edit(start, "Q", 2), "P", 10000)
        self.assertEqual(a.values(), b.values())
        self.assertEqual(edit(a, "S", 30000), Row(15000, 2, 30000, ("S", "Q")))
        self.assertEqual(edit(b, "S", 30000), Row(10000, 3, 30000, ("S", "P")))
        fourth = edit(edit(b, "S", 30000), "P", 7500)
        self.assertEqual(fourth, Row(7500, 4, 30000, ("P", "S")))

    def test_six_orders_three_policies(self):
        inputs = {"P": 10000, "Q": 2, "S": 30000}
        for order, policy in product(permutations("PQS"), ("history", "fixed", "lock")):
            with self.subTest(order=order, policy=policy):
                row = Row(8000, 4, 32000)
                for i, key in enumerate(order):
                    old = row
                    if policy == "lock" and i == 2:
                        with self.assertRaises(NoPlan):
                            edit(row, key, inputs[key], policy=policy)
                        break
                    row = edit(old, key, inputs[key], policy=policy)
                    self.assertTrue(consistent(row.values()))
                    self.assertEqual(row.values()[key], inputs[key])
                    if policy == "history" and i:
                        other = order[i-1]
                        self.assertEqual(row.values()[other], inputs[other])
                        self.assertEqual(row.manual, (key, other))
                    if policy == "fixed":
                        other = "P" if key == "Q" else "Q"
                        self.assertEqual(row.values()[other], old.values()[other])

    def test_repeat_and_failure(self):
        row = Row(10000, 2, 20000, ("P", "Q"))
        self.assertIs(edit(row, "Q", 2), row)
        updated = edit(row, "Q", 3)
        self.assertEqual(updated.manual, ("Q", "P"))
        with self.assertRaises(NoPlan):
            edit(updated, "S", 10000, pinned={"Q"})
        self.assertEqual(updated, Row(10000, 3, 30000, ("Q", "P")))
        self.assertEqual(edit(row, "S", 30000, pinned={"Q"}).P, 15000)

    def test_input_order_with_and_without_history(self):
        start = Row(10000, 2, 20000)
        for policy, expected in (("fixed", 60000), ("history", 30000)):
            a = edit(edit(start, "Q", 4, policy=policy), "S", 30000, policy=policy)
            b = edit(edit(start, "S", 30000, policy=policy), "Q", 4, policy=policy)
            self.assertEqual(a.S, 30000)
            self.assertEqual(b.S, expected)

    def test_batch_is_one_operation(self):
        row = Row(10000, 2, 20000)
        self.assertEqual(restore(row, {"Q": 4, "S": 30000}), Row(7500, 4, 30000))
        self.assertEqual(restore(row, {"S": 30000, "Q": 4}), Row(7500, 4, 30000))
        with self.assertRaises(NoPlan):
            restore(row, {"P": 10000, "Q": 2, "S": 30000})
        self.assertEqual(restore(row, {"P": 0, "Q": 0, "S": 0}), Row(0, 0, 0))

    def test_zero_and_divisibility(self):
        row = Row(2500, 3, 7500)
        self.assertEqual(edit(row, "S", 10000), Row(2500, 4, 10000, ("S",)))
        with self.assertRaisesRegex(NoPlan, "10000 не делится на 3 нацело.*Q"):
            restore(row, {"Q": 3, "S": 10000})
        self.assertEqual(edit(row, "Q", 0).S, 0)
        free = Row(2500, 0, 0)
        self.assertEqual(edit(free, "S", 10000).Q, 4)
        with self.assertRaises(NoPlan):
            edit(free, "S", 10000, pinned={"Q"})
        with self.assertRaises(NoPlan):
            edit(Row(0, 0, 0), "S", 10000)

    def test_document(self):
        lines = {"A": Row(10000, 2, 20000), "B": Row(2500, 3, 7500)}
        new = change_lines(lines, {"A": {"Q": 4}, "B": {"S": 10000}})
        self.assertEqual(sum(r.S for r in new.values()), 50000)
        self.assertEqual(sum(r.S for r in lines.values()), 27500)
        with self.assertRaises(NoPlan):
            change_lines(lines, {"A": {"Q": 4}, "B": {"Q": 3, "S": 10000}})
        self.assertEqual(lines["A"].Q, 2)
        self.assertEqual(lines["B"].S, 7500)

    def test_against_enumeration(self):
        # Для P,Q в 0..4 и любого нового значения в 0..4 все необходимые
        # произведения и точные частные не превосходят 16.
        for p, q, field, value in product(range(5), range(5), "PQS", range(5)):
            old = Row(p, q, p*q)
            draft = old.values() | {field: value}
            if consistent(draft):
                self.assertEqual(edit(old, field, value).values(), draft)
                continue
            solutions = [
                candidate
                for target in OUTPUTS if target != field
                for n in range(17)
                if consistent(candidate := draft | {target: n})
            ]
            if solutions:
                self.assertEqual(edit(old, field, value).values(), solutions[0])
            else:
                with self.assertRaises(NoPlan):
                    edit(old, field, value)


if __name__ == "__main__":
    unittest.main()
