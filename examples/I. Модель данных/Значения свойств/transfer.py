"""Опыт 14. Смена аналитики счёта 62 в учебной базе SQLite."""

from pathlib import Path
import sqlite3

from analytics import day_iso
from positions import FIRST, number, ref

JUNE, JULY, AUGUST = "2026-06-30", "2026-07-01", "2026-08-01"
DOCS = ("Д17", "Д18")
PAYMENT = 70000


class Transfer:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))

    def close(self):
        self.db.close()

    def setting(self, day):
        row = self.db.execute("""
            SELECT * FROM Настройки62 WHERE Начало <= ? ORDER BY Начало DESC LIMIT 1
        """, (day_iso(day),)).fetchone()
        if row is None:
            raise ValueError("Учёт начат " + FIRST)
        return row

    def _balances(self, day, phase):
        # На границе нужны три состояния. В начале дня уже учтены переносы.
        rows = self.db.execute("""
            SELECT п.Номер, п.Входящий + coalesce(sum(д.Дт - д.Кт), 0)
            FROM Позиции п LEFT JOIN Движения д ON п.Номер = д.Позиция AND
                (д.День < :day OR (д.День = :day AND
                 (:phase = 'конец' OR (:phase = 'начало' AND д.Вид = 'Перенос'))))
            GROUP BY п.Номер
        """, {"day": day, "phase": phase})
        return dict(rows)

    def balances(self, day, opening=False):
        """Все позиции, включая прежние. Для ожидающего перехода ответа пока нет."""
        if self.setting(day)["Основание"] is None:
            return None
        return self._balances(day, "начало" if opening else "конец")

    def turnover(self, day):
        """Дебет и кредит счёта 62 за день, раздельно по видам движений."""
        if self.setting(day)["Основание"] is None:
            return None
        rows = self.db.execute("""
            SELECT Вид, sum(Дт), sum(Кт) FROM Движения д
            JOIN Позиции п ON п.Номер = д.Позиция
            WHERE п.Счёт = '62' AND День = ? GROUP BY Вид
        """, (day,))
        return {kind: (debit, credit) for kind, debit, credit in rows}

    def journal(self):
        return self.db.execute("""
            SELECT п.*, н.Основание FROM Проводки п
            LEFT JOIN Настройки62 н ON н.Начало = п.День AND п.Вид = 'Перенос'
            ORDER BY п.День, п.Вид = 'Оплата', п.Номер
        """).fetchall()

    def payment(self, day, amount, document=None, partner="К1"):
        if type(amount) is not int or not 0 < amount < 2**63:
            raise ValueError("Нужна положительная сумма в целых рублях")
        if self.setting(day)["Основание"] is None:
            raise ValueError("Сначала завершите переход")
        row = self.db.execute("""
            SELECT Номер FROM Позиции WHERE Контрагент = ? AND Документ IS ?
        """, (partner, document)).fetchone()
        if row is None:
            raise ValueError("Нет такой позиции расчётов")
        with self.db:
            self.db.execute("""
                INSERT INTO Проводки (День, Вид, Дебет, Кредит, Сумма)
                VALUES (?, 'Оплата', 3, ?, ?)
            """, (day, row[0], amount))

    def split(self, shares, basis):
        """Суммы со знаком по парам (контрагент, документ). Пропущенная доля равна нулю."""
        self._change(JULY, basis, shares)

    def merge(self):
        """По каждому документу переносим его фактический остаток, включая отрицательный."""
        self._change(AUGUST, "Свёртка по контрагенту", None)

    def _change(self, day, basis, shares):
        if not isinstance(basis, str) or not basis.strip():
            raise ValueError("Укажите основание перехода")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            pending = self.db.execute("""
                SELECT min(Начало) FROM Настройки62 WHERE Основание IS NULL
            """).fetchone()[0]
            if day != pending:
                raise ValueError("Нарушена очерёдность или переход уже выполнен")
            old = self._balances(day, "до")
            totals, details = {}, {}
            for pos, party, doc in self.db.execute("""
                SELECT Номер, Контрагент, Документ FROM Позиции WHERE Счёт = '62' ORDER BY Номер
            """):
                if doc is None:
                    totals[party] = pos
                else:
                    details[party, doc] = pos

            split = self.setting(day)["ПоДокументам"]
            if split and (not isinstance(shares, dict) or shares.keys() - details.keys()):
                raise ValueError("Проверьте контрагента и документы распределения")
            for key, detail in details.items():
                party, doc = key
                if party not in totals:
                    raise ValueError(f"{party} — нет общей позиции")
                total = totals[party]
                if split:
                    amount = shares.get(key, 0)
                    if type(amount) is not int or abs(amount) >= 2**63:
                        raise ValueError(f"{doc} — нужны целые рубли")
                    if amount and amount * old[total] <= 0:
                        raise ValueError(f"{doc} — проверьте знак доли")
                    if abs(amount) > abs(old[total]):
                        raise ValueError(f"{doc} — доля превышает остаток {ref(total)}")
                    self._move(day, total, detail, amount)
                else:
                    self._move(day, detail, total, old[detail])

            # Проверка по каждому уходящему ключу. Общий ноль по счёту недостаточен.
            opening = self._balances(day, "начало")
            for pos in (totals if split else details).values():
                if opening[pos]:
                    raise ValueError(f"{ref(pos)} — разница {number(opening[pos])} руб. "
                                     "Переход отменён")
            self.db.execute("UPDATE Настройки62 SET Основание = ? WHERE Начало = ?",
                            (basis.strip(), day))

    def _move(self, day, source, target, amount):
        if amount == 0:
            return
        debit, credit = (target, source) if amount > 0 else (source, target)
        self.db.execute("""
            INSERT INTO Проводки (День, Вид, Дебет, Кредит, Сумма)
            VALUES (?, 'Перенос', ?, ?, ?)
        """, (day, debit, credit, abs(amount)))


def demo():
    for first, second, basis in [(70000, 40000, "Сверка"), (60000, 50000, "Гипотеза")]:
        model = Transfer()
        try:
            print(basis, "· суммы в рублях")
            print("30 июня, П7", number(model.balances(JUNE)[7]))
            try:
                model.split({("К1", "Д17"): first}, "Только Д17")
            except ValueError as exc:
                print(exc)
            model.split({("К1", "Д17"): first, ("К1", "Д18"): second}, basis)
            model.payment(JULY, PAYMENT, "Д17")
            model.merge()
            print("Позиции 62        П7        П4        П5     Итого")
            for title, day, opening in [("На 30.06", JUNE, False), ("Перенос", JULY, True),
                                        ("Оплата", JULY, False), ("На 01.08", AUGUST, True)]:
                row = model.balances(day, opening)
                amounts = [row[p] for p in (7, 4, 5)]
                print(f"{title:10}", *(f"{number(n):>9}" for n in amounts + [sum(amounts)]))
            for line in model.journal():
                print(line["День"], line["Вид"], "Дт", ref(line["Дебет"]), "Кт",
                      ref(line["Кредит"]), number(line["Сумма"]), line["Основание"] or "")
            for kind, (debit, credit) in model.turnover(JULY).items():
                print("1 июля · 62 ·", kind, "· Дт", number(debit), "Кт", number(credit))
            print()
        finally:
            model.close()


if __name__ == "__main__":
    demo()
