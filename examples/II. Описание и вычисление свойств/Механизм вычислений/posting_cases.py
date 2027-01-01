"""Два опыта с записью для заметок 22, 24 и 26. Базы независимы и живут в памяти.

В первом опыте открываем позицию при первом движении. Во втором один отправитель
продаёт пачки П2 на одну дату. Предусмотрено одно исправление исходной продажи.
Проверки касаются транзакций одного соединения, без конкурирующих продавцов.
"""

from contextlib import closing, contextmanager
import sqlite3

import _calculation_paths
import stock_report as stock
import stock_units as units
from movement_folds import days, journal, post


@contextmanager
def rejected(error, reason):
    try:
        yield
    except error as exc:
        if reason not in str(exc):
            raise
    else:
        raise AssertionError(f"Ожидался отказ: {reason}")


def receipt(m, warehouse, pack, quantity):
    """Один приход муки на шаге 1. Вызывающий открывает транзакцию m.change()."""
    if not m.fits(warehouse, "Склады"):
        raise ValueError("Неизвестный склад")
    if (warehouse, pack) not in {(stock.STORE, stock.PACK), (stock.STORE, stock.BAG)}:
        raise ValueError("Недопустимое сочетание")
    if type(quantity) is not int or quantity <= 0:
        raise ValueError("Ожидалось положительное целое количество")
    # Существующей записи должна отвечать ссылка. Новый номер должен быть свободен.
    found = m.rows(units.EXACT, units.ACCOUNT, warehouse, stock.FLOUR, None, pack, None)
    number = units.position(m, stock.FLOUR, pack=pack, warehouse=warehouse)
    if bool(found) != m.fits(f"П{number}", "Позиции"):
        raise ValueError("Не согласованы запись и ссылка позиции")
    # В опыте 24 post находит эту строку по тому же ключу на Основном.
    stock.post(m, 1, pack, quantity)


def opening():
    north = "Северный"
    m, _ = stock.example()
    with closing(m.db):
        # Воспроизводим ошибку прямой вставки в таблицу из опыта 22.
        with m.change():
            number = units.position(m, stock.FLOUR, pack=stock.PACK, warehouse=north)
        assert number == 2 and not m.fits("П2", "Позиции")
        with rejected(ValueError, "Неизвестный склад"):
            stock.balance_on(m, stock.DATES[1], warehouse=north, pack=stock.PACK)
        with m.change():
            m.register(north, "Склады")
        with rejected(ValueError, "Неверный результат О.Позиция"):
            stock.balance_on(m, stock.DATES[1], warehouse=north, pack=stock.PACK)

    for missing in ("ссылка", "запись"):
        m, _ = stock.example()
        with closing(m.db):
            with m.change():
                if missing == "ссылка":
                    units.position(m, stock.FLOUR, pack=stock.PACK)
                else:
                    m.register("П2", "Позиции")
                    m.field("П2", "Пз.Открыта", 1)
            with rejected(ValueError, "Не согласованы"), m.change():
                receipt(m, stock.STORE, stock.PACK, 25)
            assert m.rows("SELECT count(*) FROM Движения") == [(1,)]
            assert m.fits("П2", "Позиции") == (missing == "запись")
            assert bool(m.rows("SELECT 1 FROM Позиции WHERE Номер=2")) == (missing == "ссылка")

    m, _ = stock.example()
    with closing(m.db):
        with rejected(ValueError, "Неизвестный склад"), m.change():
            receipt(m, north, stock.PACK, 1)
        with m.change():
            m.register(north, "Склады")
        with rejected(ValueError, "Недопустимое сочетание"), m.change():
            receipt(m, north, stock.PACK, 1)
        with rejected(ValueError, "Недопустимое сочетание"), m.change():
            receipt(m, stock.STORE, "Бухта 100 м", 1)
        with rejected(RuntimeError, "Сбой"), m.change():
            receipt(m, stock.STORE, stock.PACK, 25)
            assert m.fits("П2", "Позиции") and m.attr("П2", "Пз.Открыта") == 1
            raise RuntimeError("Сбой перед фиксацией")
        before = m.db.total_changes
        assert stock.balance_on(m, stock.DATES[1], pack=stock.PACK) == 0
        assert m.db.total_changes == before
        assert m.rows("SELECT Номер FROM Позиции") == [(1,)]
        assert not m.fits("П2", "Позиции")
        assert m.rows("SELECT count(*) FROM Движения") == [(1,)]
        with m.change():
            receipt(m, stock.STORE, stock.PACK, 20)
        with m.change():
            receipt(m, stock.STORE, stock.PACK, 5)
        assert m.rows("SELECT Номер FROM Позиции WHERE Фасовка=?", stock.PACK) == [(2,)]
        assert m.attr("П2", "Пз.Открыта") == 1
        assert stock.balance_on(m, stock.DATES[0], pack=stock.PACK) == 0
        assert stock.balance_on(m, stock.DATES[1], pack=stock.PACK) == 25
        print("Открытие: отказ и откат проверены. Два прихода, одна П2, 25 пачек.")


def state(db):
    return db.execute("""
        SELECT count(*), coalesce(sum(Штук) FILTER (WHERE Позиция='П2'), 0)
        FROM Движения WHERE Позиция IN ('П1','П2')
    """).fetchone()


def accept(m, command, document, quantity, original=None):
    """В этом опыте склад, П2, отправитель и день постоянны. Результат — документ."""
    if type(quantity) is not int or quantity <= 0:
        raise ValueError("Неверное количество")
    db = m.db
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT Документ, Штук, Исправляет FROM Команды WHERE Код=?",
                         (command,)).fetchone()
        if row is not None:
            if row != (document, quantity, original):
                raise ValueError("Изменилось содержание команды")
            return row[0]
        if db.execute("SELECT 1 FROM Движения WHERE Регистратор=?", (document,)).fetchone():
            raise ValueError("Документ уже проведён")
        entries = []
        if original is not None:
            sale = db.execute("""SELECT Штук FROM Команды
                                 WHERE Документ=? AND Исправляет IS NULL""",
                              (original,)).fetchone()
            if sale is None or db.execute("SELECT 1 FROM Команды WHERE Исправляет=?",
                                          (original,)).fetchone():
                raise ValueError("Нет неисправленной продажи")
            entries.append(("П2", sale[0]))
        entries.append(("П2", -quantity))
        db.execute("INSERT INTO Команды VALUES (?,?,?,?)", (command, document, quantity, original))
        post(m, document, days[2], *entries)
        if state(db)[1] < 0:
            raise ValueError("Недостаточно пачек")
        return document


def sales():
    with journal(extra_docs=("Д4", "Д7", "Д8"), sold=False) as m:
        m.db.execute("""CREATE TABLE Команды(
            Код TEXT PRIMARY KEY NOT NULL, Документ TEXT UNIQUE NOT NULL,
            Штук INTEGER NOT NULL, Исправляет TEXT UNIQUE REFERENCES Команды(Документ))""")
        assert state(m.db) == (3, 25)
        doc = accept(m, "К1", "Д3", 25)
        again = accept(m, "К1", "Д3", 25)
        assert doc == again == "Д3" and state(m.db) == (4, 0)
        with rejected(sqlite3.IntegrityError, "UNIQUE"), m.db:
            post(m, "Д3", days[2], ("П2", -25))
        with rejected(ValueError, "Изменилось содержание"):
            accept(m, "К1", "Д3", 24)
        with rejected(ValueError, "уже проведён"):
            accept(m, "К2", "Д3", 25)
        with rejected(ValueError, "Недостаточно пачек"):
            accept(m, "К3", "Д7", 1)
        assert state(m.db) == (4, 0) and m.rows("SELECT Код FROM Команды") == [("К1",)]
        print("Повтор:", again, "Движений муки и пачек в остатке:", state(m.db))
        accept(m, "К4", "Д4", 24, original="Д3")
        accept(m, "К4", "Д4", 24, original="Д3")
        assert state(m.db) == (6, 1)
        with rejected(ValueError, "Нет неисправленной"):
            accept(m, "К5", "Д8", 24, original="Д3")
        print("Исправление: +25 и −24.", state(m.db))
        accept(m, "К6", "Д7", 1)
        assert state(m.db) == (7, 0)
        print("Самостоятельная продажа одной пачки.", state(m.db))


if __name__ == "__main__":
    opening()
    sales()
