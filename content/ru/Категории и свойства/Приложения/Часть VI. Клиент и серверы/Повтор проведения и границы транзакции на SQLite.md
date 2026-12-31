---
title: Повтор проведения и границы транзакции на SQLite
description: Как воспроизвести обрыв в трёх точках проведения и по взаимным требованиям найти изменения, между которыми нельзя ставить фиксацию.
date: 2026-12-28
updated: 2026-12-28
revision: 1
order: 14
---

Проведём исходную Н2 на четыре стола и четыре стула. Сначала выберем, в какой момент остановить исполнителя. Затем проверим, какие записи потребовалось бы включить в ту же транзакцию при изменении правил уведомления.

Для каждой заметки начните отдельный сеанс Python 3.10 или новее с включёнными проверками `assert`. Для № 51 достаточно стандартной библиотеки. Для № 52 запускайте Python из корня библиотеки.

## Обрыв до и после фиксации

В [заметке 51](../../Часть%20VI.%20Клиент%20и%20серверы/Как%20не%20списать%20товар%20дважды%20при%20повторе%20проведения.md) клиент повторяет К1, потому что не получил ответа. У С2 одна и та же команда во всех трёх случаях. Откуда узнать, должен ли он проводить документ?

Для каждой точки обрыва создадим отдельную временную базу. В ней все исполнители работают с одними таблицами. У каждого товара есть начальный остаток. Представление `stock` складывает его с движениями. В `job` заполненное поле `result` означает успешное проведение. Цены и расчёты с покупателем в этот опыт не входят.

Вызов `BEGIN IMMEDIATE` запрашивает право записи до чтения задания. В этой модели SQLite второй писатель ждёт окончания первой транзакции. Если не дождётся, он получит ошибку занятости. Время ожидания ограничено пятью секундами. При выходе из `closing` соединение закрывается. До `COMMIT` это отменяет незавершённую транзакцию. После `COMMIT` имитируем потерю ответа. Повторную выдачу запускаем вручную, считая, что срок из [№ 50](../../Часть%20VI.%20Клиент%20и%20серверы/Как%20поручить%20вычисление%20одному%20из%20нескольких%20серверов.md) наступил.

~~~python
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

def connect():
    return closing(sqlite3.connect(path, isolation_level=None, timeout=5))

schema = """
CREATE TABLE doc(id TEXT PRIMARY KEY, version INTEGER, posted INTEGER);
CREATE TABLE line(doc, n, item, qty, PRIMARY KEY(doc,n));
CREATE TABLE opening(item TEXT PRIMARY KEY, qty INTEGER);
CREATE TABLE job(cmd TEXT PRIMARY KEY, doc, expected, worker, attempt, result);
CREATE TABLE movement(doc, n, item, delta, PRIMARY KEY(doc,n));
INSERT INTO doc VALUES ('Н2',7,0);
INSERT INTO line VALUES ('Н2',1,'Стол',2), ('Н2',2,'Стол',2), ('Н2',3,'Стул',4);
INSERT INTO opening VALUES ('Стол',10), ('Стул',10);
INSERT INTO job VALUES ('К1','Н2',7,'С1',1,NULL);
CREATE VIEW stock AS
    SELECT o.item, o.qty + coalesce(sum(m.delta),0) AS balance
    FROM opening o LEFT JOIN movement m ON o.item=m.item
    GROUP BY o.item, o.qty;
"""

def post(cmd, doc, version, worker, attempt, stop=""):
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("""
            SELECT doc, expected, worker, attempt, result FROM job WHERE cmd=?
        """, (cmd,)).fetchone()
        if row is None or row[:2] != (doc, version):
            return "Ошибка команды"
        if row[4] is not None:
            return "Повтор", row[4]
        if row[2:4] != (worker, attempt):
            return "Чужая попытка"
        changed = db.execute("""
            UPDATE doc SET posted=1, version=version+1
            WHERE id=? AND version=? AND posted=0
        """, (doc, version)).rowcount
        if not changed:
            return "Документ изменён или проведён"
        for n, item, qty in db.execute(
                "SELECT n,item,qty FROM line WHERE doc=? ORDER BY n", (doc,)):
            db.execute("INSERT INTO movement VALUES (?,?,?,?)", (doc, n, item, -qty))
            if stop == "после строки":
                return "Обрыв"
        if db.execute("SELECT 1 FROM stock WHERE balance<0").fetchone():
            return "Нехватка"
        db.execute("UPDATE job SET result=? WHERE cmd=?", (version+1, cmd))
        if stop == "до фиксации":
            return "Обрыв"
        db.execute("COMMIT")
        if stop == "после фиксации":
            return "Обрыв"
        return "Проведено", version+1

def retry():
    with connect() as db:
        return db.execute("""
            UPDATE job SET worker='С2', attempt=2
            WHERE cmd='К1' AND attempt=1 AND result IS NULL
        """).rowcount

def state():
    with connect() as db:
        return (db.execute("SELECT version,posted FROM doc WHERE id='Н2'").fetchone(),
                db.execute("SELECT count(*) FROM movement").fetchone()[0],
                dict(db.execute("SELECT item,balance FROM stock")),
                db.execute("SELECT result FROM job WHERE cmd='К1'").fetchone()[0])

before = ((7,0), 0, {"Стол":10, "Стул":10}, None)
after = ((8,1), 3, {"Стол":6, "Стул":6}, 8)
args = ("К1","Н2",7)
for point in ("после строки", "до фиксации", "после фиксации"):
    with TemporaryDirectory() as folder:
        path = Path(folder) / "test.db"
        with connect() as db:
            db.executescript(schema)
        assert post(*args, "С1", 1, point) == "Обрыв"
        committed = point == "после фиксации"
        assert state() == (after if committed else before)
        assert retry() == (0 if committed else 1)
        if not committed:
            assert post(*args, "С1", 1) == "Чужая попытка"
        result = post(*args, "С2", 2)
        assert result == ("Повтор" if committed else "Проведено", 8)
        assert post(*args, "С1", 1) == ("Повтор", 8)
        assert post("К1","Н2",8,"С2",2) == "Ошибка команды"
        assert state() == after
        print(point, result, state())
~~~

В первых двух строках вывода ждём «Проведено», в третьей — «Повтор». Состояние в конце каждой строки одинаково. Документ версии 8 проведён, движений три, на складе по шесть столов и стульев, в ответе К1 сохранена версия 8.

В последнем варианте `retry()` вернул ноль. Попытка 2 не выдавалась. Почему вызов `post` от имени С2 с таким номером возвращает «Повтор»? Он находит уже принятый ответ до проверки попытки. В примере обоим исполнителям разрешено читать ответ. Попробуйте передать версию 8 вместо 7 под тем же номером команды. Проверка содержания поручения сработает ещё раньше.

### Если стульев не хватает

В том же сеансе запустите продолжение. В новой базе оставим только три стула. Отказ происходит после вставки всех трёх движений. Посмотрим на состояние базы из нового соединения.

~~~python
with TemporaryDirectory() as folder:
    path = Path(folder) / "stock.db"
    with connect() as db:
        db.executescript(schema)
        db.execute("UPDATE opening SET qty=3 WHERE item='Стул'")
    assert post(*args, "С1", 1) == "Нехватка"
    assert state() == ((7, 0), 0, {"Стол": 10, "Стул": 3}, None)
    with connect() as db:
        db.execute("UPDATE opening SET qty=10 WHERE item='Стул'")
    assert post(*args, "С1", 1) == ("Проведено", 8)
    assert state() == after
~~~

Успешные проверки проходят без вывода. Сведения о нехватке считаем промежуточным ответом. После восстановления запаса ту же команду допустимо выполнить.

## Поручение сейчас или позже

В [заметке 52](../../Часть%20VI.%20Клиент%20и%20серверы/Как%20определить%20границы%20транзакции%20при%20проведении%20накладной.md) у Н2 шесть возможных изменений. В [модель самоописания](../../../../../Examples/Категории%20и%20свойства/self_description.py) внесём их взаимные требования. При первом запуске У требует К, при втором ещё и К требует У. Достаточно изменить одно значение свойства «Условие».

В представлении `edge` получим стрелки, в `reach` — достижимость, в `together` — взаимную достижимость. В рекурсивном запросе `UNION` исключает уже полученные пары. О циклах такого расчёта говорили в [заметке 29](../../Часть%20IV.%20Механизм%20вычислений/Итерационные%20и%20рекурсивные%20вычисления.md).

Функция `block` находит группу изменений без перебора возможных состояний документа. Перебор выполняет отдельная функция `test` для сверки со значениями исходных формул. Неотрицательность остатка проверяется после проверки связей.

~~~python
import sys
from itertools import product
sys.path.insert(0, "Examples/Категории и свойства")
from self_description import Model

m = Model()
db = m.db
nodes = ("Н", "М1", "М2", "М3", "К", "У")
with m.change():
    m.category("Изменения")
    for x in nodes:
        m.register(x, "Изменения")
    m.category("Виды условий")
    for kind in ("Совпадение", "Следование"):
        m.register(kind, "Виды условий")
    m.prop("Условие", "Условие", "Виды условий")
    m.assign("Изменения", "Условие", "Изменения")
    for x in nodes[1:5]:
        m.put("Н", "Условие", "Совпадение", x)
    m.put("У", "Условие", "Следование", "К")

db.executescript("""
CREATE VIEW edge AS
    SELECT x, ctx AS y FROM fact WHERE p='Условие'
    UNION
    SELECT ctx, x FROM fact WHERE p='Условие' AND v='Совпадение';
CREATE VIEW reach AS
    WITH RECURSIVE path(x,y) AS (
        SELECT id,id FROM ref WHERE issuer='Изменения'
        UNION
        SELECT path.x, edge.y FROM path JOIN edge ON path.y=edge.x
    )
    SELECT * FROM path;
CREATE VIEW together AS
    SELECT a.x,a.y FROM reach a JOIN reach b ON a.x=b.y AND a.y=b.x;
""")

def block(x):
    return {y for y, in db.execute("SELECT y FROM together WHERE x=?", (x,))}

def test(strict, stock):
    accepted = []
    for bits in product((0, 1), repeat=len(nodes)):
        changes = {x for x, bit in zip(nodes, bits) if bit}
        h, a, b, c, k, u = bits
        graph_ok = all(y in changes for x,y in db.execute("SELECT * FROM edge")
                       if x in changes)
        expected = (h == a == b == c == k and u <= k
                    and (not strict or k == u))
        assert graph_ok == expected
        if graph_ok and stock - 2*a - 2*b >= 0 and 10 - 4*c >= 0:
            accepted.append(changes)
    return accepted

core = set(nodes[:-1])
assert block("Н") == core and block("У") == {"У"}
assert test(False, 10) == [set(), core, set(nodes)]
assert test(False, 3) == [set()]
with m.change():
    db.execute("""UPDATE fact SET v='Совпадение'
                  WHERE x='У' AND p='Условие' AND ctx='К'""")
assert block("Н") == set(nodes)
assert test(True, 10) == [set(), set(nodes)]
assert test(True, 3) == [set()]
print("Проверено четыре варианта по 64 состояния")
db.close()
~~~

Программа проверит по 64 состояния для двух вариантов требований и двух начальных запасов, десяти и трёх столов.

Для сравнения перед вторым `with m.change()` выведите `sorted(block("У"))` и `len(test(False, 4))`. Непосредственно перед закрытием базы выведите `sorted(block("У"))` и `len(test(True, 4))`. Сначала у У в группе только оно само, допустимых состояний три. После изменения правила в группе все шесть изменений, состояний два. Четырёх столов хватает ровно на одну Н2.

[К опытам шестой части](../Как%20повторить%20опыты%20серии.md#Опыты%20шестой%20части) · [Навигатор серии](../../0.%20Категории%20и%20свойства.md) · [Приложения к части VI](../0.%20Приложения.md#Часть%20VI.%20Клиент%20и%20серверы)
