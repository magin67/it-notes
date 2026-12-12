"""Планы пересчёта строки. Python 3.10+, стандартная библиотека.

P — цена, Q — количество, S — сумма, r — ставка в долях единицы,
V — сумма НДС, T — всего. Основной опыт использует точные дроби.
Здесь проверяется маленький фиксированный каталог, а не произвольные уравнения.
"""

import unittest
from dataclasses import dataclass
from fractions import Fraction as F
from graphlib import CycleError, TopologicalSorter
from itertools import combinations
from typing import Callable


@dataclass(frozen=True)
class Method:
    name: str
    reads: str
    writes: str
    compute: Callable  # Порядок аргументов и результатов соответствует строкам выше.


METHODS = (
    Method("amount", "PQ", "S", lambda p, q: (p*q,)),
    Method("price", "SQ", "P", lambda s, q: (s/q,)),
    Method("quantity", "SP", "Q", lambda s, p: (s/p,)),
    Method("tax", "Sr", "V", lambda s, r: (s*r,)),
    Method("base_by_tax", "Vr", "S", lambda v, r: (v/r,)),
    Method("total", "SV", "T", lambda s, v: (s+v,)),
    Method("base_by_total", "TV", "S", lambda t, v: (t-v,)),
    Method("tax_by_total", "TS", "V", lambda t, s: (t-s,)),
    Method("split", "Tr", "SV", lambda t, r: (t/(1+r), t - t/(1+r))),
)
COST = {"S": 1, "V": 1, "T": 1, "P": 10, "Q": 100}
START = dict(P=100, Q=2, S=200, r=F(1, 5), V=40, T=240)


def valid(x):
    return (min(x.values()) >= 0
            and x["S"] == x["P"] * x["Q"]
            and x["V"] == x["S"] * x["r"]
            and x["T"] == x["S"] + x["V"])


def order(methods, protected):
    """Любая переменная с писателем читается только после его выполнения."""
    writers = {}
    for method in methods:
        for key in method.writes:
            if key in writers or key in protected:
                return None
            writers[key] = method
    graph = TopologicalSorter()
    for method in methods:
        graph.add(method, *(writers[k] for k in method.reads if k in writers))
    try:
        return tuple(graph.static_order())
    except CycleError:
        return None


def plans(before, patch, *, pinned=(), history=(), catalog=METHODS):
    """Перебор всех подмножеств. История содержит имена от новых к старым."""
    if (before.keys() != START.keys() or not valid(before)
            or not patch.keys() <= before.keys()
            or not (set(history) | set(pinned)) <= before.keys()):
        raise ValueError("Неверное состояние или неизвестное свойство")
    draft = {k: F(v) for k, v in (before | patch).items()}
    if min(draft.values()) < 0:
        raise ValueError("Отрицательные значения вне учебной модели")
    protected = set(patch) | set(pinned)
    for count in range(len(catalog) + 1):
        for chosen in combinations(catalog, count):
            sequence = order(chosen, protected)
            if sequence is None:
                continue
            trial = draft.copy()
            try:
                for method in sequence:
                    out = method.compute(*(trial[k] for k in method.reads))
                    trial.update(zip(method.writes, out, strict=True))
            except ZeroDivisionError:
                continue
            if not valid(trial):
                continue
            loss = tuple(int(trial[k] != before[k]) for k in history if k not in patch)
            cost = sum(COST[k] for method in chosen for k in method.writes)
            names = tuple(m.name for m in sequence)
            yield (loss, cost, names), trial


def best(*args, **kwargs):
    return min(plans(*args, **kwargs), key=lambda x: x[0], default=None)


def half_up(x):
    """Округление неотрицательной дроби до целого, половина вверх."""
    return (2*x.numerator + x.denominator) // (2*x.denominator)


def tax_cents(net, rate=F(1, 5)):
    return half_up(net*rate)


def net_cents(total, rate=F(1, 5)):
    """Первая сумма, чей итог не меньше заданного. При пропуске вернём None."""
    if total < 0 or rate < 0:
        raise ValueError("Ожидаются неотрицательные итог и ставка")
    low, high = 0, total
    while low < high:
        mid = (low + high) // 2
        if mid + tax_cents(mid, rate) < total:
            low = mid + 1
        else:
            high = mid
    return low if low + tax_cents(low, rate) == total else None


class Planning(unittest.TestCase):
    def test_change_price(self):
        key, x = best(START, {"P": 50})
        self.assertEqual(key, ((), 3, ("amount", "tax", "total")))
        self.assertEqual((x["S"], x["V"], x["T"]), (100, 20, 120))
        # Пересчёт количества сохраняет прежний итог.
        key, x = best(START, {"P": 50}, pinned={"T"})
        self.assertEqual(key, ((), 100, ("quantity",)))
        self.assertEqual((x["Q"], x["T"]), (4, 240))
        self.assertIsNone(best(START, {"P": 50}, pinned={"Q", "T"}))

    def test_priority_and_cost(self):
        key, x = best(START, {"S": 300})
        self.assertEqual(key[1], 12)
        self.assertEqual((x["P"], x["Q"], x["V"], x["T"]), (150, 2, 60, 360))
        key, x = best(START, {"S": 300}, history=("P", "Q"))
        self.assertEqual(key[:2], ((0, 1), 102))
        self.assertEqual((x["P"], x["Q"]), (100, 3))

    def test_split(self):
        key, x = best(START, {"T": 360})
        self.assertEqual(key, ((), 12, ("split", "price")))
        self.assertEqual((x["S"], x["V"], x["P"]), (300, 60, 150))
        no_block = tuple(m for m in METHODS if m.name != "split")
        self.assertIsNone(best(START, {"T": 360}, catalog=no_block))
        self.assertEqual(START["T"], 240)  # Пробные прогоны изолированы.

    def test_structural_errors(self):
        m = {item.name: item for item in METHODS}
        self.assertIsNone(order([m["base_by_total"], m["tax"]], set()))
        self.assertIsNone(order([m["amount"], m["base_by_tax"]], set()))
        self.assertIsNone(order([m["split"]], {"V"}))
        self.assertEqual(order([m["price"], m["split"]], set()), (m["split"], m["price"]))

    def test_check_result_and_keep_input(self):
        broken = Method("wrong", "SQ", "P", lambda s, q: (s*q,))
        self.assertIsNone(best(START, {"S": 300}, catalog=(broken, METHODS[3], METHODS[5])))
        self.assertIsNone(best(START, {"P": 100, "Q": 2, "S": 300}))
        self.assertEqual(best(START, {"S": 200})[0], ((), 0, ()))
        for key, x in plans(START, {"T": 360}):
            self.assertTrue(valid(x))
            self.assertEqual(x["T"], 360)

    def test_catalogue_default_and_override(self):
        # При выборе товара заполняем отсутствующие данные. Ввод имеет приоритет.
        defaults = {"P": 15, "r": F(1, 10)}
        for external, expected in (({}, 165), ({"P": 17}, 187)):
            _, x = best(START, defaults | external | {"Q": 10})
            self.assertEqual(x["T"], expected)

    def test_reverse_tax_by_enumeration(self):
        for rate in (F(0), F(1, 10), F(1, 5), F(1)):
            table = {s + tax_cents(s, rate): s for s in range(1001)}
            for total in range(1001):
                self.assertEqual(net_cents(total, rate), table.get(total))
        self.assertIsNone(net_cents(3))
        self.assertEqual(net_cents(4), 3)

    def test_iterations_and_rounding(self):
        v = 40
        trace = []
        for _ in range(3):
            s = 360-v
            v = s*F(1, 5)
            trace.append((s, v))
        self.assertEqual(trace, [(320, 64), (296, F("59.2")), (F("300.8"), F("60.16"))])
        # Итог в три копейки не представим при таком правиле округления.
        self.assertEqual([s+tax_cents(s) for s in range(4)], [0, 1, 2, 4])
        self.assertEqual(half_up(F(3, 1)/F(6, 5)), 3)
        self.assertEqual(tax_cents(3)*2, 2)
        self.assertEqual(tax_cents(6), 1)


if __name__ == "__main__":
    unittest.main()
