"""Числовые примеры серии «Замкнутые системы учёта». Python 3.10+."""

from collections import Counter
from itertools import product
import unittest


def transfer(balances, credit, debit, amount):
    """Одно балансовое изменение. Ограничения на остатки проверяет операция."""
    if type(amount) is not int or amount <= 0:
        raise ValueError("Ожидалось положительное целое число")
    balances[credit] -= amount
    balances[debit] += amount


# Один вид услуг, одна цена. Денежные остатки хранятся в копейках.
PRICE = 600_00  # 600 рублей
ORDER, PLANNED, DONE = "Заказ", "К оказанию", "К акту"
TOTAL, DUE = "По заказу", "К оплате"


class ServiceBook:
    """Пример для последовательной обработки событий в памяти."""

    def __init__(self):
        self.balances = Counter()
        self.events = {}
        self.journal = []

    def snapshot(self, order, act):
        b = self.balances
        return (b[ORDER, order], b[PLANNED, order], b[DONE, order],
                b[TOTAL, order], b[DUE, order, act])

    def record(self, event, kind, order, amount, *, act=None):
        """Для платежа amount в копейках, для остальных событий в сеансах."""
        data = (kind, order, amount, act)
        if event in self.events:
            if self.events[event] != data:
                raise ValueError("Под тем же номером пришло другое событие")
            return
        if bool(act) != (kind in ("Акт", "Платёж")):
            raise ValueError("Проверьте ссылку на акт")

        # Сначала составляем все проводки документа в двух планах.
        origin, plan, done = (ORDER, order), (PLANNED, order), (DONE, order)
        total, due = (TOTAL, order), (DUE, order, act)
        match kind:
            case "Назначение":
                moves = [(origin, plan, amount)]
            case "Оказание":
                moves = [(plan, done, amount)]
            case "Отмена":
                moves = [(plan, origin, amount)]
            case "Акт":
                if due in self.balances:
                    raise ValueError("Акт уже выставлен по этому заказу")
                moves = [(done, origin, amount), (total, due, amount * PRICE)]
            case "Платёж":
                moves = [(due, total, amount)]
            case _:
                raise ValueError("Неизвестная операция")

        candidate = self.balances.copy()
        for credit, debit, value in moves:
            transfer(candidate, credit, debit, value)
        if min(candidate[plan], candidate[done], candidate[due]) < 0:
            raise ValueError("Недостаточный остаток")
        self.balances = candidate
        self.journal.extend(moves)
        self.events[event] = data

    def turnover(self, order, credit, debit):
        return sum(x for a, b, x in self.journal
                   if a[1] == order and (a[0], b[0]) == (credit, debit))


def check_acts(acts, journal):
    """Расхождения в копейках. Начинаем с актов, включая акты без движений."""
    accrued = Counter()
    for credit, debit, amount in journal:
        if debit[0] == DUE:
            accrued[debit[1:]] += amount
    return {key: acts.get(key, 0) - accrued[key] for key in acts.keys() | accrued.keys()
            if acts.get(key, 0) != accrued[key]}


def profile(history, as_of, days):
    """Брони одного номера по одному месту. В истории (день записи, дата кредита, дата дебета)."""
    changes = Counter()
    for posted, credit, debit in history:
        if posted <= as_of:
            transfer(changes, credit, debit, 1)
    return [sum(x for boundary, x in changes.items() if boundary <= day)
            for day in days]


class Examples(unittest.TestCase):
    def test_service_order(self):
        book = ServiceBook()
        order, act = "З-7", "А-1"
        steps = [
            ("Назначение", 3, None, (-3, 3, 0, 0, 0)),
            ("Оказание", 2, None, (-3, 1, 2, 0, 0)),
            ("Отмена", 1, None, (-2, 0, 2, 0, 0)),
            ("Акт", 2, act, (0, 0, 0, -1200_00, 1200_00)),
            ("Платёж", 500_00, act, (0, 0, 0, -700_00, 700_00)),
            ("Платёж", 700_00, act, (0, 0, 0, 0, 0)),
        ]
        for number, (kind, qty, invoice, expected) in enumerate(steps, 1):
            book.record(number, kind, order, qty, act=invoice)
            self.assertEqual(book.snapshot(order, act), expected)
        self.assertEqual(book.turnover(order, PLANNED, DONE), 2)
        self.assertEqual(book.turnover(order, PLANNED, ORDER), 1)
        self.assertEqual(book.turnover(order, DUE, TOTAL), 1200_00)
        self.assertEqual(check_acts({(order, act): 1200_00}, book.journal), {})

    def test_missing_posting(self):
        book = ServiceBook()
        book.record(1, "Назначение", "З-7", 2)
        book.record(2, "Оказание", "З-7", 2)
        book.record(3, "Акт", "З-7", 2, act="А-1")
        # Имитируем пропуск последней проводки в выгрузке.
        journal = book.journal[:-1]
        balances = Counter()
        for credit, debit, amount in journal:
            transfer(balances, credit, debit, amount)
        self.assertEqual(balances, Counter())
        acts = {("З-7", "А-1"): 1200_00}
        self.assertEqual(check_acts(acts, journal), {("З-7", "А-1"): 1200_00})

    def test_rejection_and_retry(self):
        book = ServiceBook()
        book.record(1, "Назначение", "З", 3)
        book.record(2, "Оказание", "З", 2)
        book.record(2, "Оказание", "З", 2)
        for args in [(2, "Оказание", 1), (3, "Отмена", 2), (4, "Акт", 3),
                     (5, "Платёж", 100_00), (6, "Оказание", -1)]:
            number, kind, qty = args
            with self.assertRaises(ValueError):
                book.record(number, kind, "З", qty,
                            act="А" if kind in ("Акт", "Платёж") else None)
        self.assertEqual(book.snapshot("З", "А"), (-3, 1, 2, 0, 0))
        self.assertEqual(len(book.journal), 2)
        self.assertEqual(set(book.events), {1, 2})

    def test_payment_by_act(self):
        book = ServiceBook()
        book.record(1, "Назначение", "З", 2)
        book.record(2, "Оказание", "З", 2)
        book.record(3, "Акт", "З", 1, act="А")
        book.record(4, "Акт", "З", 1, act="Б")
        book.record(5, "Платёж", "З", 200_00, act="Б")
        with self.assertRaises(ValueError):
            book.record(6, "Платёж", "З", 700_00, act="А")
        self.assertEqual(book.snapshot("З", "А")[-2:], (-1000_00, 600_00))
        self.assertEqual(book.snapshot("З", "Б")[-1], 400_00)

    def test_same_balance_different_turnover(self):
        # Сравниваем только план услуг для одного заказа.
        normal, direct = ServiceBook(), ServiceBook()
        for book in (normal, direct):
            book.record(1, "Назначение", "З", 1)
        normal.record(2, "Оказание", "З", 1)
        normal.record(3, "Акт", "З", 1, act="А")
        # Сокращённый путь в плане услуг совпал с проводкой отмены.
        direct.record(2, "Отмена", "З", 1)
        self.assertEqual(normal.snapshot("З", "А")[:3], direct.snapshot("З", "А")[:3])
        for book, done, cancelled in [(normal, 1, 0), (direct, 0, 1)]:
            self.assertEqual(book.turnover("З", PLANNED, DONE), done)
            self.assertEqual(book.turnover("З", PLANNED, ORDER), cancelled)

    def test_booking_and_correction(self):
        history = [(10, 25, 20), (12, 23, 25), (13, 20, 23)]
        for t, end in [(9, 20), (11, 25), (12, 23), (13, 20)]:
            days = range(19, 27)
            self.assertEqual(profile(history, t, days),
                             [int(20 <= d < end) for d in days])
        self.assertEqual(profile(history, 11, [23, 24, 25]), [1, 1, 0])
        wrong = history[:2] + [(13, 20, 25)]
        self.assertEqual(profile(wrong, 13, [23, 24, 25]), [-1, -1, 0])

    def test_all_interval_pairs(self):
        # Все упорядоченные пары непустых интервалов на шести границах.
        intervals = [(a, b) for a in range(6) for b in range(a + 1, 6)]
        for pair in product(intervals, repeat=2):
            history = [(0, b, a) for a, b in pair]
            expected = [sum(a <= d < b for a, b in pair) for d in range(6)]
            self.assertEqual(profile(history, 0, range(6)), expected)

    def test_archive(self):
        b = Counter()
        route = ["Архив", "Новая", "Работа", "Проверка", "Архив"]
        for credit, debit in zip(route, route[1:]):
            transfer(b, credit, debit, 1)
            self.assertEqual(sum(b.values()), 0)
            self.assertEqual(b, Counter({debit: 1, "Архив": -1})
                             if debit != "Архив" else Counter())
        for _ in range(2):
            transfer(b, "Архив", "Новая", 1)
        self.assertEqual(sum(b.values()), 0)
        self.assertEqual(b["Архив"], -2)

    def test_assembly(self):
        b = Counter()
        transfer(b, "Потребность", "Дефицит", 10)
        transfer(b, "Дефицит", "В комплекте", 6)
        self.assertEqual(b["Дефицит"], 4)
        for target in ["В комплекте", "Потребность"]:
            branch = b.copy()
            transfer(branch, "Дефицит", target, 4)
            transfer(branch, "В комплекте", "Потребность", branch["В комплекте"])
            self.assertEqual(branch, Counter())

    def test_assembly_cost(self):
        staged, immediate = Counter(), Counter()
        transfer(staged, "Детали", "Производство", 1200_00)
        self.assertEqual(staged["Производство"], 1200_00)
        transfer(staged, "Производство", "Узлы", 1200_00)
        transfer(immediate, "Детали", "Узлы", 1200_00)
        self.assertEqual(staged, immediate)

    def test_shipping(self):
        b = Counter({"А": 20})
        transfer(b, "А", "В пути", 12)
        transfer(b, "В пути", "Б", 9)
        self.assertEqual(b, Counter({"А": 8, "В пути": 3, "Б": 9}))
        transfer(b, "В пути", "Б", 3)
        self.assertEqual(b, Counter({"А": 8, "Б": 12}))


if __name__ == "__main__":
    unittest.main()
