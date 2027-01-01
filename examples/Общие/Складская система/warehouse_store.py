"""Часть X. Один склад, мука, один файл SQLite. Запуск опытов — warehouse.py."""

from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
from typing import NamedTuple

import _warehouse_paths
import projections
import stock_report as report
import stock_units as units
from self_description import Model, require
from stock_report import BAG, PACK, FLOUR, STORE, DATES


MASS = "Масса в граммах"
OPENED = "Фасовки с движениями"
RECEIPT, REPACK, SALE, CORRECTION = "Приход", "Фасовка", "Продажа", "Исправление"


class Command(NamedTuple):
    code: str
    operation: str
    day: str
    pack: str
    quantity: int
    author: str
    basis: str
    corrects: str | None = None


class Movement(NamedTuple):
    document: str
    line: int
    pack: str
    delta: int


class Document(NamedTuple):
    sequence: int
    ref: str
    registered: str
    command: Command
    lines: list[Movement]


REQUEST = "Команда, Операция, Дата, Фасовка, Количество, Автор, Основание, Исправляет"
LINES = """
    SELECT д.Ссылка, ж.Строка, п.Фасовка, ж.Штук
    FROM Движения ж JOIN Документы д USING (Регистрация)
    JOIN Позиции п ON п.Номер = ж.Позиция
"""


def add_pack(m, name, grams):
    """Допустимость фасовки и её масса задаются до начала работы склада."""
    require(type(grams) is int and grams > 0, "Нужна положительная масса в граммах")
    with m.change():
        m.register(name, "Фасовки")
        m.put(name, MASS, grams)
        m.db.execute("INSERT INTO Фасовки VALUES (?,?)", (FLOUR, name))


@contextmanager
def template():
    """Только описания. Даже первый приход пройдёт через обычное проведение."""
    m, _ = report.example(opening=False)
    with closing(m.db):
        m.db.executescript(Path(__file__).with_name("warehouse.sql").read_text(encoding="utf-8"))
        with m.change():
            m.prop(MASS, MASS, "Целые")
            m.assign("Фасовки", MASS)
            m.put(BAG, MASS, 25000)
            m.put(PACK, MASS, 1000)
            m.put(report.MOVES, report.DISPLAY, "Колонка", report.REPORT)
            source = "Открытые фасовки"
            projections.record(m, source, "ОФ.", {"Товар": "Номенклатура", "Фасовка": "Фасовки"})
            m.put(source, "Таблица", "ОткрытыеФасовки", "У1")
            projections.projection(m, OPENED, source, "ОФ.Товар", "ОФ.Фасовка")
        yield m


def create(model, path):
    """Новый файл для одного опыта. Существующую базу никогда не перезаписываем."""
    path = Path(path)
    path.touch(exist_ok=False)
    with closing(sqlite3.connect(path)) as db:
        model.db.backup(db)


class Warehouse(Model):
    def __init__(self, path, *, readonly=False):
        uri = Path(path).resolve().as_uri() + ("?mode=ro" if readonly else "?mode=rw")
        self.db = sqlite3.connect(uri, uri=True, timeout=10)
        self.db.execute("PRAGMA foreign_keys = ON")

    def sequence(self):
        return self.rows("SELECT coalesce(max(Регистрация),0) FROM Документы")[0][0]

    def document(self, ref):
        header = self.rows(f"""SELECT Регистрация, ЗаписаноUTC, {REQUEST}
                               FROM Документы WHERE Ссылка=?""", ref)
        require(header, f"Нет проведённого документа {ref} в этом срезе")
        seq, registered, *request = header[0]
        rows = self.rows(LINES + " WHERE д.Ссылка=? ORDER BY ж.Строка", ref)
        return Document(seq, ref, registered, Command(*request), [Movement(*r) for r in rows])

    def details(self, pack, start=DATES[0], end=DATES[2]):
        """Границы срезов — вечера. Движения выбираем за (start, end]."""
        require(pack in projections.project(self, report.PACKS, FLOUR), "Недопустимая фасовка")
        a, b = self.attr(start, "Дт.Шаг"), self.attr(end, "Дт.Шаг")
        require(a <= b, "Неверный период")
        rows = self.rows(LINES + """
            WHERE п.Счёт=? AND п.Склад=? AND п.Товар=? AND п.Фасовка=?
              AND ж.Шаг>? AND ж.Шаг<=?
            ORDER BY ж.Шаг, ж.Регистрация, ж.Строка
        """, units.ACCOUNT, STORE, FLOUR, pack, a, b)
        return [Movement(*r) for r in rows]

    def _entries(self, c):
        require(c.pack in projections.project(self, report.PACKS, FLOUR), "Недопустимая фасовка")
        if c.operation == CORRECTION:
            require(c.corrects and not self.rows("SELECT 1 FROM Документы WHERE Исправляет=?",
                                                 c.corrects), "Нужна неисправленная продажа")
            old = self.document(c.corrects).command
            require(old.operation == SALE and (old.day, old.pack) == (c.day, c.pack),
                    "Исправлять можно только количество в исходной продаже")
            return [(c.pack, old.quantity), (c.pack, -c.quantity)]
        require(c.corrects is None, "Ссылка на продажу нужна только для исправления")
        if c.operation == RECEIPT:
            return [(c.pack, c.quantity)]
        if c.operation == REPACK:
            # В одной фасовке расходуется ровно один исходный мешок.
            grams = self.read(c.pack, MASS)
            require(grams and grams > 0, "Не задана масса новой фасовки")
            require(c.pack != BAG and self.read(BAG, MASS) == c.quantity * grams,
                    "При фасовке изменилась масса муки")
            return [(BAG, -1), (c.pack, c.quantity)]
        require(c.operation == SALE, "Неизвестная операция")
        return [(c.pack, -c.quantity)]

    def _position(self, pack, step):
        key = (units.ACCOUNT, STORE, FLOUR, None, pack, None)
        existing = self.rows(units.EXACT, *key)
        number = existing[0][0] if existing else units.position(self, FLOUR, pack=pack, warehouse=STORE)
        ref = f"П{number}"
        require(bool(existing) == self.fits(ref, "Позиции"), "Не согласованы позиция и ссылка")
        if not existing:
            self.register(ref, "Позиции")
            self.field(ref, "Пз.Открыта", step)
        elif step < self.attr(ref, "Пз.Открыта"):
            self.db.execute("UPDATE field SET v=? WHERE x=? AND a='Пз.Открыта'", (step, ref))
        return number

    def _check_stock(self, number, pack):
        # Внутри дня документы упорядочены по регистрации. Обе строки
        # исправления вступают в силу вместе. Проверяем и последующие документы.
        violation = self.rows("""
            WITH Остатки AS (
                SELECT Регистрация, Шаг,
                       sum(sum(Штук)) OVER (ORDER BY Шаг, Регистрация) AS Остаток
                FROM Движения WHERE Позиция=? GROUP BY Шаг, Регистрация
            )
            SELECT Дата, Ссылка, Остаток FROM Остатки JOIN Документы USING (Регистрация)
            WHERE Остаток < 0 ORDER BY Шаг, Регистрация LIMIT 1
        """, number)
        if violation:
            day, doc, balance = violation[0]
            raise ValueError(f"Недостаточно товара «{pack}». После {doc} за {day} было бы {balance}.")

    def post(self, c: Command):
        """Проверка повтора предшествует повторной оценке запаса."""
        require(type(c.quantity) is int and c.quantity > 0, "Нужно целое положительное количество")
        require(all(isinstance(s, str) and s.strip() for s in
                    (c.code, c.operation, c.day, c.pack, c.author, c.basis)), "Команда не заполнена")
        require(c.corrects is None or isinstance(c.corrects, str), "Нужна ссылка на продажу")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            found = self.rows(f"SELECT Ссылка, {REQUEST} FROM Документы WHERE Команда=?", c.code)
            if found:
                ref, *request = found[0]
                require(Command(*request) == c, f"Изменилось содержание команды {c.code}")
                return ref

            step = self.attr(c.day, "Дт.Шаг")
            entries = self._entries(c)
            seq = self.sequence() + 1
            ref = f"Д{seq}"
            self.register(ref, "Документы")
            self.db.execute(f"""INSERT INTO Документы (Регистрация, Ссылка, {REQUEST})
                                VALUES (?,?,?,?,?,?,?,?,?,?)""", (seq, ref, *c))
            touched = {}
            for line, (pack, qty) in enumerate(entries, 1):
                number = self._position(pack, step)
                touched[number] = pack
                self.db.execute("""INSERT INTO Движения (Шаг, Позиция, Штук, Регистрация, Строка)
                                   VALUES (?,?,?,?,?)""", (step, number, qty, seq, line))
            for number, pack in touched.items():
                self._check_stock(number, pack)
            return ref


@contextmanager
def snapshot(path, known=None):
    """Один срез для ведомости, её расшифровки и открытия документов.

    Временные представления видны лишь этому читателю. В № 24 запросы
    к Движениям остаются прежними. Сами описания считаем постоянными.
    """
    m = Warehouse(path, readonly=True)
    with closing(m.db):
        m.db.execute("BEGIN")
        last = m.sequence()
        if known is None:
            known = last
        require(type(known) is int and 0 <= known <= last, "Нет такого номера регистрации")
        for table in ("Документы", "Движения"):
            m.db.execute(f"""CREATE TEMP VIEW {table} AS SELECT * FROM main.{table}
                             WHERE Регистрация <= {known}""")
        m.db.execute("""CREATE TEMP VIEW ОткрытыеФасовки AS
                       SELECT DISTINCT п.Товар, п.Фасовка FROM Позиции п JOIN Движения ж
                         ON п.Номер=ж.Позиция WHERE п.Счёт='Запасы' AND п.Склад='Основной'""")
        m.db.execute("PRAGMA query_only = ON")
        yield m
