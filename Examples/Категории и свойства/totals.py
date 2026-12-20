"""Опыт 15. Как получить остаток и оборот при запоздалых движениях."""

from bisect import bisect_left, bisect_right
from contextlib import closing
from copy import copy
from pathlib import Path
import sqlite3

LOG = "Журнал"
DAILY = "Остатки ежедневно"
EXACT = "Остатки на границах"
PERIOD = "Обороты"
TREE = "Иерархия оборотов"
INTERVAL = "Интервалы"
PULSE = "Амплитуды"
METHODS = (LOG, DAILY, EXACT, PERIOD, TREE, INTERVAL, PULSE)

SCHEMA = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
INSERT = "INSERT INTO movement(day, amount) VALUES (?, ?)"
TOTAL = "SELECT coalesce(sum(amount), 0) FROM movement WHERE day > ? AND day <= ?"
VALUE = "(SELECT value FROM summary WHERE day = {t})"
ACTIVE = ("(SELECT coalesce(sum(amount), 0) FROM correction "
          "WHERE start_day <= {t} AND end_day > {t})")
ADJUST = ("(SELECT coalesce(sum(amount), 0) FROM amplitude "
          "WHERE day > {left} AND day <= {right})")
VOLUME = ("(SELECT coalesce(sum(value), 0) FROM summary "
          "WHERE day > {left} AND day <= {right})")
TAIL = ("(SELECT coalesce(sum(amount), 0) FROM movement "
        "WHERE day > {edge} AND day <= {day})")


def _tree_sum(slots):
    # Фиксированная длина запроса, один поиск по набору ключей на всю сумму.
    return f"(SELECT coalesce(sum(value), 0) FROM summary WHERE day IN ({slots}))"


def queries(method, slots, daily):
    """На один ответ один запрос. Имена и выражения заданы в программе."""
    if method == LOG:
        return TOTAL, TOTAL
    if method == TREE:
        total = _tree_sum(slots)
        if daily:
            return f"SELECT {total}", f"SELECT {total} - {total}"
        return (f"SELECT {total} + ({TOTAL})",
                f"SELECT {total} - {total} + ({TOTAL}) - ({TOTAL})")
    # :left и :right — границы слева от дат запроса :start и :end, включая совпадение.
    first, last = VALUE.format(t=":left"), VALUE.format(t=":right")
    start = TAIL.format(edge=":left", day=":start")
    end = TAIL.format(edge=":right", day=":end")
    if method == PERIOD:
        balance = VOLUME.format(left=0, right=":left")
        change = VOLUME.format(left=":left", right=":right")
    else:
        if method == INTERVAL:
            first += " + " + ACTIVE.format(t=":left")
            last += " + " + ACTIVE.format(t=":right")
        balance = first
        change = f"({last}) - ({first})"
        if method == PULSE:
            balance += " + " + ADJUST.format(left=0, right=":left")
            change += " + " + ADJUST.format(left=":left", right=":right")
    if daily:
        return "SELECT " + balance, "SELECT " + change
    return f"SELECT {balance} + {start}", f"SELECT {change} + {end} - {start}"


class Totals:
    """Фиксированные границы от 0 до конца истории. Входящий остаток хранится отдельно."""

    def __init__(self, method, edges, movements, opening=0):
        edges = tuple(edges)
        if method not in METHODS or type(opening) is not int:
            raise ValueError("Проверьте способ хранения и входящий остаток")
        if (len(edges) < 2 or edges[0] != 0 or any(type(t) is not int for t in edges)
                or any(x >= y for x, y in zip(edges, edges[1:]))):
            raise ValueError("Нужны возрастающие номера дней, начиная с нуля")
        self.method = method
        self.last = edges[-1]
        self.edges = tuple(range(self.last + 1)) if method == DAILY else edges
        self.opening = opening
        self.levels = (len(self.edges) - 1).bit_length()
        slots = ",".join("?" * self.levels)
        self.daily = len(self.edges) == self.last + 1
        self.as_of, self.net = queries(method, slots, self.daily)
        self.tree_update = f"UPDATE summary SET value = value + ? WHERE day IN ({slots})"
        self.db = sqlite3.connect(":memory:")
        try:
            self.db.executescript(SCHEMA)
            with self.db:
                self.db.executemany(INSERT, (self._entry(t, x) for t, x in movements))
                if method != LOG:
                    self.db.executemany("INSERT INTO summary VALUES (?, ?)", self._initial())
        except Exception:
            self.close()
            raise

    def _initial(self):
        yield 0, 0
        blocks = [0] * len(self.edges) if self.method == TREE else None
        value = 0
        for i, right in enumerate(self.edges[1:], 1):
            flow = self._sum(self.edges[i - 1], right)
            if blocks is not None:
                # Дерево Фенвика. К уже учтённым младшим блокам добавляем
                # оборот текущего интервала и передаём сумму старшему блоку.
                blocks[i] += flow
                parent = i + (i & -i)
                if parent < len(blocks):
                    blocks[parent] += blocks[i]
                yield right, blocks[i]
            else:
                value = flow if self.method == PERIOD else value + flow
                yield right, value

    def clone(self):
        """У каждого повтора своя копия исходной базы."""
        other = copy(self)
        other.db = sqlite3.connect(":memory:")
        self.db.backup(other.db)
        return other

    def close(self):
        self.db.close()

    def _sum(self, left, right):
        return self.db.execute(TOTAL, (left, right)).fetchone()[0]

    def _entry(self, day, amount):
        if type(day) is not int or not 1 <= day <= self.last or type(amount) is not int:
            raise ValueError("Нужны день внутри истории и целое изменение")
        return day, amount

    def _index(self, day):
        if type(day) is not int or not 0 <= day <= self.last:
            raise ValueError("Дата за пределами истории")
        return bisect_right(self.edges, day) - 1

    def _keys(self, i, update=False):
        # Двоичные блоки строятся по номерам интервалов, даже если длины разные.
        keys = []
        while 0 < i < len(self.edges):
            keys.append(self.edges[i])
            width = i & -i
            i += width if update else -width
        # В IN повторяющиеся пропуски не дают совпадений. Все реальные даты >= 0.
        return keys + [-1] * (self.levels - len(keys))

    def balance(self, day):
        i = self._index(day)
        edge = self.edges[i]
        if self.method == LOG:
            return self.opening + self._sum(0, day)
        if self.method == TREE:
            args = self._keys(i)
            if not self.daily:
                args.extend((edge, day))
        else:
            args = {"left": edge, "start": day}
        return self.opening + self.db.execute(self.as_of, args).fetchone()[0]

    def turnover(self, start, end):
        """Чистое изменение за (start, end]."""
        i, j = self._index(start), self._index(end)
        left, right = self.edges[i], self.edges[j]
        if start > end:
            raise ValueError("Начало позже конца периода")
        if self.method == LOG or left == right:
            return self._sum(start, end)
        if self.method == TREE:
            args = self._keys(j) + self._keys(i)
            if not self.daily:
                args.extend((right, end, left, start))
        else:
            args = {"left": left, "start": start, "right": right, "end": end}
        return self.db.execute(self.net, args).fetchone()[0]

    def _pulse(self, day, amount):
        if amount:
            self.db.execute("""
                INSERT INTO amplitude VALUES (?, ?)
                ON CONFLICT(day) DO UPDATE SET amount = amount + excluded.amount
            """, (day, amount))

    def post(self, entries):
        """Весь пакет вместе с обслуживанием итогов в одной транзакции."""
        with self.db:
            for day, amount in entries:
                self.db.execute(INSERT, self._entry(day, amount))
                if self.method == LOG or not amount:
                    continue
                i = bisect_left(self.edges, day)
                edge = self.edges[i]
                if self.method in (DAILY, EXACT):
                    self.db.execute("UPDATE summary SET value = value + ? WHERE day >= ?",
                                    (amount, edge))
                elif self.method == PERIOD:
                    self.db.execute("UPDATE summary SET value = value + ? WHERE day = ?",
                                    (amount, edge))
                elif self.method == TREE:
                    self.db.execute(self.tree_update, (amount, *self._keys(i, update=True)))
                else:
                    # Последний итог всегда точен. Поправка действует на [edge, last).
                    self.db.execute("UPDATE summary SET value = value + ? WHERE day = ?",
                                    (amount, self.last))
                    if edge == self.last:
                        continue
                    if self.method == INTERVAL:
                        self.db.execute("INSERT INTO correction VALUES (?, ?, ?)",
                                        (edge, self.last, amount))
                    else:
                        self._pulse(edge, amount)
                        self._pulse(self.last, -amount)

    def settle(self, day):
        """Включить накопленную поправку в один итог, сохранив все остальные ответы."""
        if self.method != PULSE or self.edges[self._index(day)] != day or day in (0, self.last):
            raise ValueError("Выберите внутреннюю границу в опыте с амплитудами")
        with self.db:
            shift = self.db.execute("SELECT coalesce(sum(amount),0) FROM amplitude WHERE day <= ?",
                                    (day,)).fetchone()[0]
            if shift:
                self.db.execute("UPDATE summary SET value = value + ? WHERE day = ?", (shift, day))
                self._pulse(day, -shift)
                self._pulse(self.edges[bisect_right(self.edges, day)], shift)

    def blocks(self, day):
        """Все блоки с отметкой об участии в запросе и оборот незавершённого интервала."""
        if self.method != TREE:
            raise ValueError("У этого способа нет иерархии оборотов")
        i = self._index(day)
        used = set(self._keys(i))
        rows = []
        for j, (right, value) in enumerate(self.db.execute(
                "SELECT day, value FROM summary WHERE day > 0 ORDER BY day"), 1):
            left = self.edges[j - (j & -j)]
            rows.append((j, left, right, value, right in used))
        return rows, self._sum(self.edges[i], day)

    def trace(self):
        """По строке на границу для разбора примера с долгом."""
        if self.method != PULSE:
            raise ValueError("Таблица предназначена для опыта с амплитудами")
        rows = []
        correction = prev = 0
        for day, base, impulse in self.db.execute("""
            SELECT s.day, s.value, coalesce(a.amount,0) FROM summary s
            LEFT JOIN amplitude a ON a.day=s.day WHERE s.day > 0 ORDER BY s.day
        """):
            correction += impulse
            rows.append((day, self._sum(prev, day), base + self.opening,
                         impulse, correction, self.balance(day)))
            prev = day
        return rows


def debt(method=PULSE):
    return Totals(method, (0, 5, 10, 20, 25), [(5, 50), (10, 20), (20, -10), (25, 40)])


if __name__ == "__main__":
    with closing(debt()) as ledger:
        ledger.post([(7, -30)])
        for edge in (None, 10, 20):
            if edge:
                ledger.settle(edge)
            print(f"После пересчёта на {edge}" if edge else "После записи от 7-го числа")
            print("  День  Оборот  Хранимый  Амплитуда  Поправка  Остаток")
            for row in ledger.trace():
                print("%6d%8d%10d%11d%10d%9d" % row)
            print("На 8-е", ledger.balance(8), " · изменение с конца 10-го по 25-е", ledger.turnover(10, 25))
