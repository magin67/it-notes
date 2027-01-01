"""Часть X. Семь проверок первой версии складской системы.

python -B warehouse.py
python -B warehouse.py --compare
python -B warehouse.py --save <новый файл>
python -B warehouse.py --view <файл> --as-of 3
python -B warehouse.py --view <файл> --document Д3
"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from itertools import combinations_with_replacement, product
from multiprocessing import get_context
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier

import _warehouse_paths
import order_filters as filters
import stock_report as report
import warehouse_report as sql
from property_calls import PART, ROLE
from stock_report import BAG, PACK, DATES, FIRST, LAST, MOVES, REPORT
from warehouse_store import (Command, Movement, Warehouse, add_pack, create, snapshot,
                             template, RECEIPT, REPACK, SALE, CORRECTION, OPENED)


DAY20, DAY21, DAY22, DAY23 = DATES
ARRIVE = Command("КП", RECEIPT, DAY20, BAG, 1, "Кладовщик", "Поставка ПР1")
SPLIT = Command("КФ", REPACK, DAY21, PACK, 25, "Кладовщик", "Задание Ф1")
SELL = Command("К1", SALE, DAY22, PACK, 25, "Продавец 1", "Заказ З1")
FIX = Command("К4", CORRECTION, DAY22, PACK, 24, "Продавец 1", "Акт А1", "Д3")
SELL_ONE = Command("К5", SALE, DAY23, PACK, 1, "Продавец 1", "Заказ З2")
CRASH = 73


def equal(actual, expected):
    if actual != expected:
        raise AssertionError(f"Получено {actual!r}, ожидалось {expected!r}")


@contextmanager
def connect(path):
    m = Warehouse(path)
    try:
        yield m
    finally:
        m.db.close()


def prepare(model, path, *commands):
    create(model, path)
    with connect(path) as m:
        for n, c in enumerate(commands, 1):
            equal(m.post(c), f"Д{n}")
    return path


def state(m):
    """Сверяем сами записи, включая ссылки и дату открытия позиции."""
    return tuple(m.rows(f"SELECT * FROM {table} ORDER BY rowid")
                 for table in ("Документы", "Движения", "Позиции", "ref", "field"))


def refused(m, command, reason):
    before = state(m)
    try:
        m.post(command)
    except ValueError as error:
        if reason not in str(error):
            raise
        equal(state(m), before)
        return str(error)
    raise AssertionError(f"Команда {command.code} должна была получить отказ")


def child(path, interrupted):
    """Отдельный процесс. В одном случае ответ потерян, в другом фиксации нет."""
    with connect(path) as m:
        if not interrupted:
            equal(m.post(SELL), "Д3")
            return

        def stop():
            # Расход мешка, новая позиция и её ссылка уже записаны в транзакции.
            equal(m.rows("SELECT Штук FROM Движения WHERE Регистрация=2"), [(-1,)])
            equal(m.rows("SELECT Фасовка FROM Позиции WHERE Номер=2"), [(PACK,)])
            equal(m.fits("П2", "Позиции"), True)
            os._exit(CRASH)  # Только в дочернем процессе, без close и rollback.

        m.db.create_function("оборвать", 0, stop)
        m.db.executescript("""
            CREATE TEMP TRIGGER Обрыв BEFORE INSERT ON main.Движения
            WHEN NEW.Строка=2 BEGIN SELECT оборвать(); END;
        """)
        m.post(SPLIT)
        raise AssertionError("Обрыв не произошёл")


def run_child(path, interrupted):
    worker = get_context("spawn").Process(target=child, args=(path, interrupted))
    worker.start()
    worker.join(30)
    if worker.is_alive():
        worker.terminate()
        worker.join()
        raise TimeoutError("Не завершился опыт в отдельном процессе")
    equal(worker.exitcode, CRASH if interrupted else 0)


def statement(m, start=DAY20, end=DAY22):
    result = sql.build(m).run(m, start, end)
    equal(result, report.report(m, start, end))
    return result


def trace(path):
    with snapshot(path) as m:
        columns, rows = statement(m)
        equal(columns, ("Фасовка", "Начальный остаток", "Конечный остаток", "Число движений"))
        equal(rows, [(BAG, 1, 0, 1), (PACK, 0, 0, 2)])
        pack = rows[1][0]
        details = m.details(pack)
        equal(details, [Movement("Д2", 2, PACK, 25), Movement("Д3", 1, PACK, -25)])
        repack, sale = [m.document(row.document) for row in details]
        equal(repack.command, SPLIT)
        equal(repack.lines, [Movement("Д2", 1, BAG, -1), details[0]])
        equal(sale.command, SELL)
        equal(sale.lines, [details[1]])
        equal(m.details(rows[0][0]), repack.lines[:1])
        print(f"1. Две строки за 21–22 июня. По {repack.ref} поступило 25 пачек, "
              f"по {sale.ref} продано 25.")
        print(f"   Накладная {sale.ref}, {sale.command.code}, {sale.command.author}, {sale.command.basis}.")


def empty_day(path):
    with snapshot(path) as m:
        equal(statement(m, DAY22, DAY23)[1], [])
        equal(m.details(PACK, DAY22, DAY23), [])
        equal(report.balance_on(m, DAY23, pack=PACK), 0)
        print("2. Ведомость за 23 июня пуста. Прямой запрос дал 0 пачек.")


def retry(path):
    run_child(path, interrupted=False)
    with connect(path) as m:
        before = state(m)
        equal(m.post(SELL), "Д3")
        equal(state(m), before)
        equal(m.rows("SELECT count(*) FROM Движения"), [(4,)])
        refused(m, SELL._replace(quantity=24), "Изменилось содержание")
        refused(m, SELL._replace(basis="Заказ З2"), "Изменилось содержание")
        print("3. После перезапуска К1 вернула Д3. Движений 4. Изменённая К1 отклонена.")


def shortage(path):
    with connect(path) as m:
        message = refused(m, SELL_ONE, "Недостаточно товара")
        equal(report.balance_on(m, DAY23, pack=PACK), 0)
        print("4. Другая продажа отклонена.", message)


def interrupted_repack(path):
    with connect(path) as m:
        before = state(m)
    run_child(path, interrupted=True)
    with connect(path) as m:
        equal(m.rows("PRAGMA integrity_check"), [("ok",)])
        equal(m.rows("PRAGMA foreign_key_check"), [])
        equal(state(m), before)
        equal(report.balance_on(m, DAY21), [(BAG, 1), (PACK, 0)])
        equal(m.rows("SELECT Фасовка FROM Позиции"), [(BAG,)])
        equal(m.fits("П2", "Позиции"), False)
        equal(state(m), before)
        print("5. После обрыва фасовки остался один мешок. Документа Д2 и позиции П2 нет.")
        equal(m.post(SPLIT), "Д2")
        equal(report.balance_on(m, DAY21, pack=PACK), 25)


def corrected(path):
    with connect(path) as m:
        then = m.sequence()
        equal(m.post(FIX), "Д4")
        equal(m.post(FIX), "Д4")
        equal(m.post(SELL), "Д3")
        refused(m, FIX._replace(code="К9"), "неисправленная продажа")
    with snapshot(path, then) as old, snapshot(path) as now:
        equal(statement(old, DAY22, DAY23)[1], [])
        equal(statement(now, DAY22, DAY23)[1], [(PACK, 1, 1, 0)])
        equal(report.balance_on(old, DAY23, pack=PACK), 0)
        equal(report.balance_on(now, DAY23, pack=PACK), 1)
        equal(now.document("Д3"), old.document("Д3"))
        equal(now.document("Д4").command, FIX)
        equal(now.rows("SELECT count(*) FROM Движения"), [(6,)])
        equal([r.delta for r in old.details(PACK)], [25, -25])
        equal([r.delta for r in now.details(PACK)], [25, -25, 25, -24])
        equal(now.details(PACK, DAY22, DAY23), [])
        print("6. За 23 июня до исправления строк нет. После Д4 в начале и конце дня по пачке, движений 0.")


def competing_sales(path):
    commands = [SELL_ONE, SELL_ONE._replace(code="К6", author="Продавец 2", basis="Заказ З3")]
    start = Barrier(2, timeout=10)

    def sell(command):
        with connect(path) as m:
            # Оба продавца успели увидеть пачку. При записи проверяем остаток заново.
            with m.db:
                m.db.execute("BEGIN")
                equal(report.balance_on(m, DAY23, pack=PACK), 1)
            start.wait()
            try:
                return m.post(command)
            except ValueError as error:
                if "Недостаточно товара" not in str(error):
                    raise
                return str(error)

    with ThreadPoolExecutor(max_workers=2) as pool:
        answers = list(pool.map(sell, commands))
    equal(answers.count("Д5"), 1)
    winner = answers.index("Д5")
    with snapshot(path) as m:
        equal(m.document("Д5").command, commands[winner])
        equal(m.sequence(), 5)
        equal(m.rows("SELECT count(*) FROM Движения"), [(7,)])
        equal(m.rows("SELECT count(*) FROM Позиции"), [(2,)])
        equal(m.fits("Д6", "Документы"), False)
        equal(m.details(PACK, DAY22, DAY23), [Movement("Д5", 1, PACK, -1)])
        equal(report.balance_on(m, DAY23, pack=PACK), 0)
        equal(m.rows("PRAGMA foreign_key_check"), [])
        m.validate()
        print(f"7. {commands[winner].code} получила Д5, {commands[1 - winner].code} отклонена "
              "из-за нехватки. Продана одна пачка, осталось 0.")


def boundaries(model, path):
    with connect(prepare(model, path, ARRIVE)) as m:
        refused(m, SPLIT._replace(quantity=24), "изменилась масса")
        refused(m, SELL, "Недостаточно товара")
        equal(m.post(SPLIT), "Д2")
        equal(m.post(SELL), "Д3")
        # Дополнительный приход 23-го скрывает будущую нехватку при проверке
        # только конечного остатка. 21-го пачек хватает, дефицит возникнет 22-го.
        equal(m.post(ARRIVE._replace(code="К7", day=DAY23, pack=PACK)), "Д4")
        refused(m, SELL_ONE._replace(day=DAY21), DAY22)
        equal(report.balance_on(m, DAY23, pack=PACK), 1)
        print("Проверены масса, отказ при первом расходе и нехватка на следующую дату.")


def compare_reports(path):
    """Пять пачек по 5 кг. Меняем только настройки одной учебной ведомости."""
    periods = list(combinations_with_replacement(DATES, 2))
    dates = [("Р.Начало", "Р.Конец"), ("Р.Конец", "Р.Конец"), ("Р.Начало", "Р.Начало")]
    selections = [(i, field, filters.GREATER, 0) for i, field in enumerate((FIRST, LAST, MOVES), 1)]
    columns = [(), (FIRST, LAST), (FIRST, LAST, MOVES), ("Р.Изменение",)]
    raw = shown = 0
    for source, binding in product((report.PACKS, OPENED), dates):
        with connect(path) as m, m.change():
            m.db.execute("UPDATE fact SET v=? WHERE x=? AND p=?", (source, REPORT, report.SOURCE))
            for field, arg in zip((FIRST, LAST), binding):
                m.db.execute("""UPDATE fact SET x=? WHERE ctx=? AND p IN (?,?)
                                AND x IN ('Р.Начало','Р.Конец')""", (arg, field, ROLE, PART))
            before = sql.build(m, before_filter=True)
            equal(before.sql.count("sum("), len(set(binding)))
        for seq in (1, 2, 3):
            with snapshot(path, seq) as m:
                for a, b in periods:
                    rows = report.calculate(m, a, b, source=source)
                    expected = [(r["Р.Фасовка"], *(r[f] for f in sql.FIELDS)) for r in rows]
                    equal(before.run(m, a, b)[1], expected)
                    raw += 1
        for conditions, visible in product(([], selections[:2], selections), columns):
            with connect(path) as m:
                with m.db:
                    m.db.execute("DELETE FROM fact WHERE p=? AND ctx=?", (report.DISPLAY, REPORT))
                    for field in visible:
                        m.put(field, report.DISPLAY, "Колонка", REPORT)
                filters.replace(m, REPORT, conditions)
                m.db.execute("BEGIN")
                query = sql.build(m)
                if not conditions and not visible:
                    equal("JOIN" in query.sql, False)
            for seq in (1, 2, 3):
                with snapshot(path, seq) as m:
                    for a, b in periods:
                        equal(query.run(m, a, b), report.report(m, a, b))
                        shown += 1
    equal((raw, shown), (180, 2160))
    print(f"Сверка с SQL. Совпали {raw} расчётов до отбора и {shown} ведомостей.")


def five_kg(model, path, compare):
    pack = "Пачка 5 кг"
    add_pack(model, pack, 5000)
    prepare(model, path, ARRIVE, SPLIT._replace(pack=pack, quantity=5),
            SELL._replace(pack=pack, quantity=5))
    with snapshot(path) as m:
        equal(statement(m)[1], [(BAG, 1, 0, 1), (pack, 0, 0, 2)])
        equal([r.delta for r in m.details(pack)], [5, -5])
        equal(report.balance_on(m, DAY21, pack=pack), 5)
    print("Новая фасовка из описания. Получили и продали пять пачек по 5 кг.")
    if compare:
        compare_reports(path)


def check(save=None, compare=False):
    with TemporaryDirectory() as directory, template() as model:
        def initial(n, *commands):
            return prepare(model, Path(directory) / f"склад-{n}.sqlite", *commands)

        trace(initial(1, ARRIVE, SPLIT, SELL))
        empty_day(initial(2, ARRIVE, SPLIT, SELL))
        retry(initial(3, ARRIVE, SPLIT))
        shortage(initial(4, ARRIVE, SPLIT, SELL))
        interrupted_repack(initial(5, ARRIVE))
        path = initial(6, ARRIVE, SPLIT, SELL)
        corrected(path)
        competing_sales(initial(7, ARRIVE, SPLIT, SELL, FIX))
        boundaries(model, Path(directory) / "границы.sqlite")
        five_kg(model, Path(directory) / "пять.sqlite", compare)
        if save:
            with connect(path) as m:
                create(m, save)
            print("База после исправления сохранена в", save)
    print("Пройдены все 7 проверок.")


def show_document(m, ref):
    doc = m.document(ref)
    c = doc.command
    title = "Расходная накладная" if c.operation == SALE else c.operation
    print(f"{title} {ref} от {c.day}. {c.pack}, количество {c.quantity}.")
    print(f"Команда {c.code}. Автор — {c.author}. Основание — {c.basis}.")
    print(f"Регистрация № {doc.sequence} в {doc.registered}.")
    for line in doc.lines:
        print(f"  {ref}.{line.line}  {line.pack}  {line.delta:+d}")
    if c.corrects:
        print("Исправляет документ", c.corrects)
    for (correction,) in m.rows("SELECT Ссылка FROM Документы WHERE Исправляет=?", ref):
        print("Исправление оформлено документом", correction)


def show(path, known, document):
    with snapshot(path, known) as m:
        print(f"Учтены регистрации по № {m.sequence()}. Склад «{report.STORE}», товар «{report.FLOUR}».")
        if document:
            show_document(m, document)
            return
        for label, a, b in [("21–22 июня", DAY20, DAY22), ("23 июня", DAY22, DAY23)]:
            print(label)
            columns, rows = statement(m, a, b)
            print(*columns, sep=" | ")
            if not rows:
                print("Нет строк")
            for row in rows:
                print(*row, sep=" | ")
                for movement in m.details(row[0], a, b):
                    doc = m.document(movement.document)
                    c = doc.command
                    link = f" к {c.corrects}" if c.corrects else ""
                    print(f"  {movement.delta:+d}  {doc.ref}.{movement.line}  {c.day}  "
                          f"{c.operation}{link}  {c.code}  {c.author}  {c.basis}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Складская система. Проверки и просмотр ведомостей")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--save", type=Path, help="сохранить опыт 6 в новый файл SQLite")
    mode.add_argument("--view", type=Path, help="открыть ведомости и основания движений")
    parser.add_argument("--document", help="открыть документ по ссылке из расшифровки, например Д3")
    parser.add_argument("--compare", action="store_true", help="дополнительно сверить варианты ведомости с SQL")
    parser.add_argument("--as-of", type=int, help="учесть документы по номер регистрации включительно")
    args = parser.parse_args()
    if (args.as_of is not None or args.document) and not args.view:
        parser.error("--as-of и --document применяются вместе с --view")
    if args.compare and args.view:
        parser.error("--compare применяется к отдельной базе проверок")
    if args.view:
        try:
            show(args.view, args.as_of, args.document)
        except (ValueError, sqlite3.Error) as error:
            parser.error(str(error))
    elif args.save and args.save.exists():
        parser.error("Для --save укажите новый файл")
    else:
        check(args.save, args.compare)
