"""Адрес доставки. Прямое назначение состава на связи владельца со свойством."""

from datetime import date
from pathlib import Path
import sqlite3

START = "2026-07-01"
ALL = "*"


def day_iso(day):
    try:
        if not isinstance(day, str) or date.fromisoformat(day).isoformat() != day:
            raise ValueError
    except ValueError:
        raise ValueError("Нужна календарная дата ГГГГ-ММ-ДД") from None
    return day


class Delivery:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))

    def close(self):
        self.db.close()

    def labels(self, table):
        if table == "Владельцы":
            return dict(self.db.execute("SELECT Код, Категория FROM Владельцы ORDER BY rowid"))
        if table == "Адреса":
            return dict(self.db.execute("SELECT Код, Дом FROM Адреса ORDER BY Код"))
        raise ValueError("Неизвестный список")

    def assign(self, owner, day, branch, address):
        """Повторная запись на ту же дату исправляет значение. None прекращает правило."""
        with self.db:
            self.db.execute("""
                INSERT INTO Доставка VALUES (?, 'С3', ?, ?, ?)
                ON CONFLICT (Владелец, Свойство, Филиал, День)
                DO UPDATE SET Адрес = excluded.Адрес
            """, (owner, branch, day_iso(day), address))

    def report(self, day):
        # Сначала последнее назначение каждого условия, включая отмену.
        # Только затем выбираем между адресом филиала и общим адресом.
        return self.db.execute("""
            WITH Действуют AS (
                SELECT * FROM Условия WHERE Свойство = 'С3'
                AND Начало <= :day AND (Конец IS NULL OR :day < Конец)
            ), Выбор AS (
                SELECT у.Владелец, у.Филиал, у.Состав, у.Начало,
                       д.Филиал AS Правило, д.День, д.Адрес,
                       ROW_NUMBER() OVER (
                           PARTITION BY у.Владелец, у.Филиал, д.Филиал
                           ORDER BY д.День DESC
                       ) AS Номер
                FROM Действуют у LEFT JOIN Доставка д
                  ON д.Владелец = у.Владелец AND д.Свойство = у.Свойство
                 AND д.День BETWEEN у.Начало AND :day
                 AND д.Филиал IN (у.Филиал, '*')
            ), Ответы AS (
                SELECT Владелец, Филиал, Состав, Начало,
                       CASE WHEN Адрес IS NOT NULL THEN Правило END AS Источник,
                       CASE WHEN Адрес IS NOT NULL THEN День END AS ДействуетС,
                       Адрес,
                       ROW_NUMBER() OVER (
                           PARTITION BY Владелец, Филиал
                           ORDER BY Адрес IS NULL, Правило = '*'
                       ) AS Приоритет
                FROM Выбор WHERE Номер = 1
            )
            SELECT Владелец, Филиал, Состав, Начало, Адрес, Источник, ДействуетС
            FROM Ответы WHERE Приоритет = 1 ORDER BY Владелец, Филиал
        """, {"day": day_iso(day)}).fetchall()

    def one(self, owner, day, branch=None):
        rows = [r for r in self.report(day) if r["Владелец"] == owner]
        if not rows:
            raise ValueError("Нет назначения для владельца на эту дату")
        if rows[0]["Филиал"] == "":
            if branch is not None:
                raise ValueError("Филиал неприменим")
            return rows[0]
        if not branch or branch == ALL:
            raise ValueError("Для одного ответа укажите конкретный филиал")
        for r in rows:
            if r["Филиал"] == branch:
                return r
        raise ValueError("Такого филиала у владельца нет")


def source(row):
    return {None: "нет адреса", "": "у владельца", ALL: "все филиалы"}.get(
        row["Источник"], "у филиала")


if __name__ == "__main__":
    model = Delivery()
    try:
        for day in ("2026-06-30", START, "2026-07-02"):
            if day == "2026-07-02":
                model.assign("О1", day, ALL, "А1")
            print("На дату", day)
            for r in model.report(day):
                print(r["Владелец"], r["Филиал"] or "—", r["Адрес"] or "—", source(r))
    finally:
        model.close()
