"""Учебные документы для оборотной ведомости. Хранилище и проведение первой версии склада."""

from contextlib import contextmanager
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory

import _table_paths
import stock_units as units
from self_description import require
from stock_report import DATES, FLOUR, STORE
from warehouse import ARRIVE, SPLIT, SELL, FIX
from warehouse_store import Command, Warehouse, RECEIPT, SALE, create, snapshot, template


PIECES = "Штучные товары"
CONTENT = "Товар в коробке"
GROUP = "Группа номенклатуры"
BASE = date.fromisoformat(DATES[0])


def calendar_day(m, day):
    if not m.fits(day, "Даты"):
        m.register(day, "Даты")
        m.field(day, "Дт.Шаг", (date.fromisoformat(day) - BASE).days)


class UnitWarehouse(Warehouse):
    """Для опыта в каждой коробке одно изделие. В ключе позиции только склад и товар."""

    def _entries(self, c):
        require(c.operation in (RECEIPT, SALE) and c.corrects is None,
                "В примере с коробками есть только приход и продажа")
        item = self.read(c.pack, CONTENT)
        require(item, "Для коробки не указан товар")
        return [(item, c.quantity if c.operation == RECEIPT else -c.quantity)]

    def _position(self, item, step):
        number = units.position(self, item, warehouse=STORE)
        ref = f"П{number}"
        if not self.fits(ref, "Позиции"):
            self.register(ref, "Позиции")
            self.field(ref, "Пз.Открыта", step)
        return number


def kettles(m):
    # Входящие остатки тоже получаем из документов до начала отчётного периода.
    events = [
        ("2026-12-31", "Т1", 100), ("2026-12-31", "Т2", 200),
        ("2027-01-05", "Т1", -20), ("2027-01-10", "Т2", 40),
        ("2027-01-31", "Т2", -40), ("2027-02-01", "Т1", 20),
        ("2027-02-28", "Т2", -20), ("2027-03-10", "Т1", 10),
        ("2027-03-31", "Т2", -10),
    ]
    with m.change():
        m.category(PIECES)
        m.prop(CONTENT, CONTENT, PIECES)
        m.assign("Фасовки", CONTENT)
        m.prop(GROUP, GROUP, "Строки")
        m.assign(PIECES, GROUP)
        for item in ("Т1", "Т2"):
            m.register(item, "Номенклатура")
            m.include(item, PIECES)
            m.put(item, GROUP, "Чайники")
            m.register("Коробка " + item, "Фасовки")
            m.put("Коробка " + item, CONTENT, item)
            m.put("СА.Товар", units.LAYOUT, units.EMPTY, item)
            m.db.execute("INSERT INTO Составы VALUES (?,?,'',0,0)", (units.ACCOUNT, item))
        for day, _, _ in events:
            calendar_day(m, day)

    return [Command(f"К{i}", RECEIPT if qty > 0 else SALE, day, "Коробка " + item,
                    abs(qty), "Кладовщик", f"Накладная {i}")
            for i, (day, item, qty) in enumerate(events, 1)]


@contextmanager
def source(model, path=None, *, flour=False, known=None):
    """Готовую базу читаем только через срез. Пример без файла живёт до конца запуска."""
    with TemporaryDirectory() as folder:
        if path is None:
            path = Path(folder) / "склад.sqlite"
            if flour:
                warehouse, commands = Warehouse, (ARRIVE, SPLIT, SELL, FIX)
            else:
                warehouse, commands = UnitWarehouse, kettles(model)
            create(model, path)
            writer = warehouse(path)
            try:
                for command in commands:
                    writer.post(command)
            finally:
                writer.db.close()
        with snapshot(path, known) as reader:
            yield reader


def journal_dimension(db):
    return "Товар" if db.fits(PIECES, "Категории") else "Фасовка"


def catalog(db):
    """Берём допустимые значения независимо от наличия движений в выбранном срезе."""
    if journal_dimension(db) == "Товар":
        items = {item: db.read(item, GROUP) for item, in db.rows(
            "SELECT x FROM member WHERE c=? ORDER BY x", PIECES)}
        return items, "шт.", ("2027-01-01", "2027-03-31")
    items = {pack: FLOUR for pack, in db.rows(
        "SELECT Фасовка FROM Фасовки WHERE Товар=? ORDER BY Фасовка", FLOUR)}
    return items, "упаковок", (DATES[1], DATES[2])
