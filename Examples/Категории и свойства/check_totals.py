"""Опыт 15. Сверяем все представления с независимой суммой первичных движений."""

from contextlib import closing
from itertools import accumulate, permutations
import random
import unittest

from compare_totals import compare, workload
from totals import DAILY, EXACT, INTERVAL, LOG, METHODS, PERIOD, PULSE, TREE, Totals, debt


class TotalsTests(unittest.TestCase):
    def assert_history(self, model, series):
        for start, amount in enumerate(series):
            self.assertEqual(model.balance(start), amount)
            for end in range(start, len(series)):
                self.assertEqual(model.turnover(start, end), series[end] - amount)

    def test_debt(self):
        with closing(debt()) as m:
            before = m.balance(25)
            m.post([(7, -30)])
            self.assertEqual(m.trace(), [
                (5, 50, 50, 0, 0, 50), (10, -10, 70, -30, -30, 40),
                (20, -10, 60, 0, -30, 30), (25, 40, 70, 30, 0, 70),
            ])
            self.assertEqual(m.balance(25), before - 30)
            self.assertEqual(m.balance(8), 20)
            self.assertEqual(m.turnover(10, 25), 30)
            m.settle(10)
            self.assertEqual([r[3] for r in m.trace()], [0, 0, -30, 30])
            m.settle(20)
            self.assertEqual([r[3] for r in m.trace()], [0] * 4)
            self.assertEqual(m.db.execute("SELECT count(*) FROM amplitude").fetchone()[0], 0)
            self.assertEqual(m.turnover(10, 25), 30)

    def test_correction_inside_another(self):
        with closing(debt()) as m:
            m.post([(7, -30), (15, 5)])
            expected = [0]*5 + [50]*2 + [20]*3 + [40]*5 + [45]*5 + [35]*5 + [75]
            self.assertEqual([r[3] for r in m.trace()], [0, -30, 5, 25])
            for edge in (None, 20, 10, 20, 5):
                if edge:
                    m.settle(edge)
                self.assert_history(m, expected)

    def test_steps_days_and_boundaries(self):
        rng = random.Random(15)
        source = [(1, 23), (4, -7), (4, 1), (12, -6), (19, 8)]
        changes = [[(day, x)] for day, x in [(1, -23), (4, 30), (5, 10), (19, -10), (18, 0)]]
        changes.append([(rng.randint(1, 19), rng.randint(-10, 10)) for _ in range(90)])
        for cuts in ((0, 19), (0, 4, 9, 12, 19), range(20)):
            for mode in METHODS:
                with self.subTest(mode=mode, cuts=cuts), closing(Totals(mode, cuts, source, -5)) as m:
                    history = [-5] + [0] * 19
                    for day, amount in source:
                        history[day] += amount
                    for batch in [[]] + changes:
                        m.post(batch)
                        for day, amount in batch:
                            history[day] += amount
                        self.assert_history(m, list(accumulate(history)))

    def test_every_input_order(self):
        events = [(5, 50), (10, 20), (20, -10), (7, -30), (25, 40), (15, 5)]
        with closing(Totals(PULSE, (0, 5, 10, 20, 25), [])) as template:
            for seq in permutations(events):
                with closing(template.clone()) as m:
                    truth = [0] * 26
                    for t, x in seq:
                        truth[t] += x
                        m.post([(t, x)])
                        self.assertEqual([m.balance(i) for i in range(26)], list(accumulate(truth)))

    def test_zero_change_with_sales(self):
        # Принято 10, продано 6, перемещено на другой склад 4.
        for mode in METHODS:
            with closing(Totals(mode, (0, 5, 10), [(2, 10), (3, -6), (4, -4)])) as stock, \
                    closing(Totals(mode, (0, 5, 10), [(3, 6)])) as sales:
                self.assertEqual(stock.turnover(0, 5), 0)
                self.assertEqual(sales.turnover(0, 5), 6)
                self.assertEqual(sales.turnover(3, 5), 0)

    def test_batch_is_atomic(self):
        for mode in METHODS:
            with closing(Totals(mode, (0, 4, 8), [])) as m:
                for invalid in [(0, 1), (9, 1), (3, 1.5)]:
                    with self.assertRaises(ValueError):
                        m.post([(2, 10), invalid])
                    self.assert_history(m, [0] * 9)
                    self.assertEqual(m.db.execute("SELECT count(*) FROM movement").fetchone()[0], 0)
                for call, args in [(m.balance, (-1,)), (m.turnover, (9, 10)),
                                   (m.turnover, (3, 2)), (m.settle, (3,))]:
                    with self.assertRaises(ValueError):
                        call(*args)

    def test_number_of_summary_changes(self):
        for method, expected in [(LOG, 0), (DAILY, 9), (EXACT, 2), (PERIOD, 1),
                                 (TREE, 2), (INTERVAL, 2), (PULSE, 3)]:
            with closing(Totals(method, (0, 5, 10), [])) as m:
                before = m.db.total_changes
                m.post([(2, 10)])
                self.assertEqual(m.db.total_changes - before - 1, expected)
                self.assertEqual(m.balance(10), 10)
                m.post([(2, -10)])
                self.assert_history(m, [0] * 11)

    def test_hierarchy_uses_flows_without_opening(self):
        edges = (0, 5, 10, 20, 25)
        entries = [(5, 50), (10, 20), (20, -10), (25, 40)]
        with closing(Totals(TREE, edges, entries, 1000)) as m:
            m.post([(7, -30)])
            rows, tail = m.blocks(22)
            self.assertEqual(rows, [(1, 0, 5, 50, False), (2, 0, 10, 40, True),
                                    (3, 10, 20, -10, True), (4, 0, 25, 70, False)])
            self.assertEqual(tail, 0)
            self.assertEqual(m.balance(22), 1030)
            self.assertEqual(m.turnover(10, 25), 30)
            m.post([(15, 5)])
            self.assertEqual(m.blocks(15)[1], 5)
            self.assertEqual(m.balance(15), 1045)
            self.assertEqual(m.turnover(7, 15), 25)
            self.assertEqual(m.balance(25), 1075)

    def test_hierarchy_paths(self):
        # В том числе границы до и после степеней двойки и укороченный последний интервал.
        for n in (1, 2, 3, 7, 8, 9, 15, 16, 17, 120, 121):
            edges = tuple(range(0, 3 * n, 3)) + (3 * n - 1,)
            with self.subTest(n=n), closing(Totals(TREE, edges, [])) as m:
                for j in range(1, n + 1):
                    before = m.db.total_changes
                    m.post([(edges[j], 1)])
                    touched = m.db.total_changes - before - 1
                    self.assertLessEqual(touched, n.bit_length())
                    self.assertGreater(touched, 0)
                for k, day in enumerate(edges):
                    blocks, tail = m.blocks(day)
                    self.assertEqual(tail, 0)
                    self.assertEqual(len(blocks), n)
                    used = [(lo, hi) for _, lo, hi, _, active in blocks if active]
                    self.assertEqual(len(used), k.bit_count())
                    self.assertEqual([d for lo, hi in used for d in range(lo + 1, hi + 1)],
                                     list(range(1, day + 1)))
                    self.assertEqual(m.balance(day), k)
                self.assertEqual(m.db.execute("PRAGMA integrity_check").fetchone()[0], "ok")

    def test_benchmark(self):
        # Один короткий прогон. Время зависит от машины, проверяем состав и ответы.
        results = compare(edits=5, runs=1)
        self.assertEqual([r.method for r in results], list(METHODS))
        self.assertEqual(results[0].updates, 0)
        early, recent = [workload(key, 5) for key in ("early", "recent")]
        self.assertEqual(early[0], recent[0])
        self.assertEqual(early[2:4], recent[2:4])
        self.assertEqual([x for t, x in early[1]], [x for t, x in recent[1]])


if __name__ == "__main__":
    unittest.main()
