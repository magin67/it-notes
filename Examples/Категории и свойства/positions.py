"""Позиция как ссылочная роль счёта. Учебная база в памяти."""

from pathlib import Path
import sqlite3

from analytics import day_iso

FIRST = "2026-06-20"
NEXT = "2026-06-21"
FIELDS = {
    "Складские запасы": ("Склад", "Товар"),
    "Денежные средства": ("БанковскийСчёт",),
    "Расчёты": ("Контрагент", "Документ"),
}
COLUMNS = tuple(key for fields in FIELDS.values() for key in fields)


def ref(number):
    return f"П{number}" if number is not None else "—"


def label(row):
    return ", ".join(row[k] for k in FIELDS[row["Состав"]])


def number(n):
    return f"{n:,}".replace(",", " ")


class Ledger:
    def __init__(self, examples=True):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))
        if examples:
            self.move(NEXT, 6)
            self.payment(NEXT, 30000)

    def close(self):
        self.db.close()

    def fields(self, account):
        row = self.db.execute("SELECT Состав FROM Счета WHERE Счёт=?", (account,)).fetchone()
        if row is None:
            raise ValueError("Нет такого счёта")
        return FIELDS[row[0]]

    def _key(self, account, values):
        fields = self.fields(account)
        if set(fields) != values.keys() or not all(values.values()):
            raise ValueError("Нужны ровно эти измерения — " + ", ".join(fields))
        # Имена полей берутся только из FIELDS. Значения передаются параметрами.
        where = " AND ".join(f"{key}=?" for key in fields)
        row = self.db.execute(
            "SELECT * FROM Ключи WHERE Счёт=? AND " + where,
            (account, *(values[k] for k in fields)),
        ).fetchone()
        if row is None:
            raise ValueError("Недопустимое сочетание аналитики")
        return row

    def find(self, account, day, **values):
        row = self._key(account, values)
        day = day_iso(day)
        return row["Номер"] if row["Открыта"] and row["Открыта"] <= day else None

    def _register(self, day, account, values):
        row = self._key(account, values)
        if row["Номер"] is not None:
            if row["Открыта"] > day:
                raise ValueError("Позиция на эту дату ещё не открыта")
            return row["Номер"]
        return self.db.execute("""
            INSERT INTO Позиции (Счёт, Склад, Товар, БанковскийСчёт, Контрагент, Документ, Открыта)
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (account, *(row[f] for f in COLUMNS), day)).lastrowid

    def post(self, day, reason, debit, credit, amount):
        if day_iso(day) < FIRST:
            raise ValueError("Начало учёта — 20 июня 2026 года")
        if type(amount) is not int or not 1 <= amount <= 1_000_000_000:
            raise ValueError("Введите целое число от 1 до 1 000 000 000")
        with self.db:
            dr = self._register(day, *debit)
            cr = self._register(day, *credit)
            self.db.execute("""
                INSERT INTO Проводки (День, Основание, Дебет, Кредит, Величина)
                VALUES (?, ?, ?, ?, ?)
            """, (day, reason, dr, cr, amount))
        return dr, cr

    def move(self, day, qty, origin="Северный", target="Новый"):
        return self.post(day, "Перемещение",
                         ("Запасы", {"Склад": target, "Товар": "Т1"}),
                         ("Запасы", {"Склад": origin, "Товар": "Т1"}), qty)

    def payment(self, day, amount, document="Д17"):
        return self.post(day, "Оплата",
                         ("51", {"БанковскийСчёт": "Б1"}),
                         ("62", {"Контрагент": "К1", "Документ": document}), amount)

    def journal(self, day):
        return self.db.execute("""
            SELECT * FROM Проводки WHERE День <= ? ORDER BY День, Номер
        """, (day_iso(day),)).fetchall()

    def report(self, day, start=FIRST, *, totals=False):
        """Входящий — на начало первого дня, остаток — на конец последнего."""
        if not FIRST <= day_iso(start) <= day_iso(day):
            raise ValueError("Начните с 20 июня 2026 года. Проверьте порядок дат.")
        detail = """
            WITH Обороты AS (
                SELECT Позиция,
                       SUM(CASE WHEN День < :start THEN Дт - Кт ELSE 0 END) AS Ранее,
                       SUM(CASE WHEN День >= :start THEN Дт ELSE 0 END) AS Дебет,
                       SUM(CASE WHEN День >= :start THEN Кт ELSE 0 END) AS Кредит
                FROM Движения WHERE День <= :day GROUP BY Позиция
            ), Строки AS (
                SELECT к.Счёт, к.План, к.Единица, к.Состав, к.Склад, к.Товар,
                       к.БанковскийСчёт, к.Контрагент, к.Документ,
                       CASE WHEN к.Открыта <= :day THEN к.Номер END AS Номер,
                       COALESCE(к.Входящий, 0) + COALESCE(о.Ранее, 0) AS Входящий,
                       COALESCE(о.Дебет, 0) AS Дт, COALESCE(о.Кредит, 0) AS Кт
                FROM Ключи к LEFT JOIN Обороты о ON о.Позиция = к.Номер
            )
        """
        if totals:
            query = """
                SELECT Счёт, План, Единица, SUM(Входящий) AS Входящий,
                       SUM(Дт) AS Дт, SUM(Кт) AS Кт, SUM(Входящий+Дт-Кт) AS Остаток
                FROM Строки GROUP BY Счёт, План, Единица ORDER BY План DESC, Счёт
            """
        else:
            query = """
                SELECT *, Входящий+Дт-Кт AS Остаток FROM Строки
                ORDER BY План DESC, Счёт, Номер IS NULL, Номер, Склад
            """
        return self.db.execute(detail + query, {"day": day, "start": start}).fetchall()


if __name__ == "__main__":
    ledger = Ledger()
    try:
        for until in (FIRST, NEXT):
            print("На дату", until, "   Входящий / Дт / Кт / Остаток")
            for total in (False, True):
                for r in ledger.report(until, totals=total):
                    name = "Итого" if total else ref(r["Номер"]) + "  " + label(r)
                    print(r["Счёт"], name, *(number(r[k]) for k in ("Входящий", "Дт", "Кт", "Остаток")),
                          r["Единица"])
    finally:
        ledger.close()
