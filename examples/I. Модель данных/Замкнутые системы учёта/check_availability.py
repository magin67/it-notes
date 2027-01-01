"""Шахматка и подбор времени по движениям. Python 3.10+, стандартная библиотека."""

from collections import Counter, defaultdict
from functools import reduce
from itertools import product
import unittest


OUT, FREE, BOOKED, USED, REPAIR = (
    "Вне фонда", "Свободно", "Забронировано", "Занято", "В ремонте"
)


def interval(a, b, credit=FREE, debit=BOOKED, qty=1):
    """Две проводки одного объекта. Время в пределах примера измеряется в днях или минутах."""
    if a >= b:
        raise ValueError("Пустой или обратный интервал")
    return [(a, credit, debit, qty), (b, debit, credit, qty)]


def spans(moves, start, stop, capacity=1):
    """Остатки одного объекта на участках [a,b) внутри окна [start,stop)."""
    if start >= stop:
        raise ValueError("Проверьте границы окна")
    changes = defaultdict(Counter)
    for t, credit, debit, qty in moves:
        if type(qty) is not int or qty <= 0:
            raise ValueError("Количество должно быть целым положительным")
        changes[t][credit] -= qty
        changes[t][debit] += qty

    # Добавляем границы окна. Все более ранние движения образуют входящий остаток.
    times = sorted({t for t in changes if t < stop} | {start, stop})
    balance = Counter()
    for a, b in zip(times, times[1:]):
        balance.update(changes[a])  # В отличие от +=, сохраняет отрицательные остатки.
        if a < start:
            continue
        if not (0 <= -balance[OUT] <= capacity and sum(balance.values()) == 0
                and min(balance[s] for s in (FREE, BOOKED, USED, REPAIR)) >= 0):
            raise ValueError(f"Недопустимый остаток в момент {a}")
        yield a, b, balance.copy()


def board(rooms, start, stop):
    """Возвращает только номера из фонда. None в ячейке означает прочерк."""
    result = {}
    for room, (capacity, moves) in rooms.items():
        row = []
        for a, b, state in spans(moves, start, stop, capacity):
            value = state[FREE] if -state[OUT] > 0 else None
            row.extend([value] * (b - a))
        if any(value is not None for value in row):
            result[room] = row
    return result


def free_ranges(segments, need=1):
    """Склеиваем соседние участки, пока хватает мест для одной и той же заявки."""
    result = []
    for a, b, state in segments:
        if state[FREE] >= need:
            if result and result[-1][1] == a:
                a = result.pop()[0]
            result.append((a, b))
    return result


def starts(ranges, duration):
    """Из полуинтервалов доступности получаем замкнутые отрезки возможных начал."""
    if duration <= 0:
        raise ValueError("Требуется положительная длительность")
    return [(a, b - duration) for a, b in ranges if b - a >= duration]


def intersect(first, second):
    """Пересечение двух упорядоченных списков непересекающихся отрезков."""
    result = []
    i = j = 0
    while i < len(first) and j < len(second):
        a, b = first[i]
        c, d = second[j]
        left, right = max(a, c), min(b, d)
        if left <= right:  # Одно допустимое начало тоже подходит.
            result.append((left, right))
        if b <= d:
            i += 1
        if d <= b:
            j += 1
    return result


def common_starts(requirements, start, stop):
    """В каждой паре свои движения и длительность. Все объекты единичные."""
    return reduce(intersect, (starts(free_ranges(spans(m, start, stop)), length)
                              for m, length in requirements))


def rooms_example():
    return {
        101: (2, [(20, OUT, FREE, 2)] + interval(22, 25)
              + interval(27, 29, FREE, REPAIR, 2)),
        102: (1, [(18, OUT, FREE, 1)] + interval(18, 30)),
        103: (1, []),
    }


def procedure():
    # Минуты от 09:00. Аппарат на обслуживании с 09:40 до 10:00.
    device = interval(0, 120, OUT, FREE) + interval(40, 60, FREE, REPAIR)
    room = interval(0, 90, OUT, FREE)
    anna = interval(20, 100, OUT, FREE)
    return [(device, 20), (room, 30), (anna, 40)]


class Availability(unittest.TestCase):
    def test_calendar_and_carry_in(self):
        rooms = rooms_example()
        self.assertEqual(board(rooms, 19, 30), {
            101: [None, 2, 2, 1, 1, 1, 2, 2, 0, 0, 2],
            102: [0] * 11,
        })
        self.assertEqual(board(rooms, 27, 28), {101: [0], 102: [0]})
        self.assertEqual(board(rooms, 19, 20), {102: [0]})
        self.assertEqual(board(rooms, 30, 31), {101: [2], 102: [1]})

    def test_capacity_and_internal_conflict(self):
        limit, moves = rooms_example()[101]
        self.assertEqual(free_ranges(spans(moves, 19, 30, limit)), [(20, 27), (29, 30)])
        self.assertEqual(free_ranges(spans(moves, 19, 30, limit), 2),
                         [(20, 22), (25, 27), (29, 30)])
        with self.assertRaisesRegex(ValueError, "22"):
            list(spans(moves + interval(21, 26, FREE, REPAIR, 2), 21, 26, limit))
        with self.assertRaisesRegex(ValueError, "20"):
            list(spans(moves + [(20, OUT, FREE, 2)], 19, 30, limit))

    def test_check_in_replaces_scheduled_return(self):
        opened = [(20, OUT, FREE, 2)]
        booking, planned_return = interval(22, 25)
        checked_in = opened + [booking, (22, BOOKED, USED, 1)]
        with self.assertRaisesRegex(ValueError, "25"):
            list(spans(checked_in + [planned_return], 22, 26, 2))
        actual = checked_in + [(25, USED, FREE, 1)]
        self.assertEqual([(a, b, x[FREE], x[BOOKED], x[USED])
                          for a, b, x in spans(actual, 22, 26, 2)],
                         [(22, 25, 1, 0, 1), (25, 26, 2, 0, 0)])

    def test_different_durations(self):
        items = procedure()
        self.assertEqual(common_starts(items, 0, 120), [(20, 20), (60, 60)])
        for duration, expected in [(40, []), (20, [(20, 20), (60, 70)])]:
            self.assertEqual(common_starts([(m, duration) for m, _ in items], 0, 120),
                             expected)
        # Оба сеанса можно провести подряд. Порядок одновременных записей не важен.
        for moves, length in items:
            plan = moves + interval(20, 20 + length) + interval(60, 60 + length)
            self.assertEqual(list(spans(plan, 0, 120)), list(spans(reversed(plan), 0, 120)))

    def test_no_switch_of_performer(self):
        for a, b in [(60, 80), (80, 100)]:
            employee = interval(a, b, OUT, FREE)
            self.assertEqual(common_starts([(employee, 40)], 60, 100), [])

    def test_against_minute_scan(self):
        # Все расписания двух объектов на пяти минутах. Во входных данных
        # каждую свободную минуту открываем и закрываем отдельно.
        cases = []
        for mask in product([False, True], repeat=5):
            moves = [entry for t, free in enumerate(mask) if free
                     for entry in interval(t, t + 1, OUT, FREE)]
            ranges = free_ranges(spans(moves, 0, 5))
            for length in (1, 2, 3):
                direct = {s for s in range(6 - length) if all(mask[s:s + length])}
                cases.append((starts(ranges, length), direct))
        for (x, direct_x), (y, direct_y) in product(cases, repeat=2):
            result = {s for a, b in intersect(x, y) for s in range(a, b + 1)}
            self.assertEqual(result, direct_x & direct_y)


if __name__ == "__main__":
    unittest.main()
