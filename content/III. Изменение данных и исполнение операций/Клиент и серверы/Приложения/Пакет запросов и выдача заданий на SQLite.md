---
title: Пакет запросов и выдача заданий на SQLite
description: Как из 17 обращений к свойствам собрать пакет и как двум серверам разделить задания, если оба успели прочитать один список.
date: 2026-12-28
updated: 2027-01-02
revision: 2
order: 2
---

Две строки Н2 ждут одну цену стола. Сначала соберём из двух обращений один вопрос и по ключу цены найдём обоих получателей ответа. Затем проверим, чей ответ принимать, если задание несколько раз переходило от одного исполнителя к другому.

Понадобится Python 3.10 или новее с включёнными проверками `assert`. Запускайте из корня библиотеки. Три фрагмента для отбора готовых обращений выполните по порядку в одном процессе. Для проверки выдачи задания начните новый сеанс.

## Когда готова проверка и когда нужен пакет

В [опыте с отбором готовых обращений](../Как%20найти%20готовые%20обращения%20средствами%20МКС.md) на три проверки нужны две цены. Чтобы понять, когда можно выполнить проверку, опишем состояние расчёта восемью отношениями. В программе у колонок короткие имена. Например, `ja` означает две колонки, номер проверки и вход.

| Отношение | Колонки | Что означает запись |
|---|---|---|
| Запуски | js | Проверка принадлежит экземпляру правки $s$ |
| Текущие | s | Эта правка ещё в силе |
| Завершены | j | Повторно выполнять проверку нельзя |
| Входы | ja | Аргумент обязателен для выбранного способа |
| Известны | ja | Аргумент уже заполнен в контексте |
| Источники | jabrt | Откуда получить недостающий аргумент |
| Ответы | brtv | Получен пригодный ответ со значением $v$ |
| ВПути | brt | Вопрос уже отправлен |

В примере Ф1.7.1 обозначает форму Ф1, версию документа 7 и редакцию ввода 1. При новой правке прежнюю ссылку исключаем из «Текущих». В «Известных» для планирования достаточно пар ключей. Сами цены строк остаются в контексте. В «Ответах» храним и значение, чтобы передать его потребителям.

### От описаний к плану

В таблице `graph` четыре колонки. Первая называет результат, за ней следуют свойство, владелец и аргумент контекста. Прочитайте последнюю колонку у «Доставки». Три буквы `jav` указывают, какие колонки надо оставить после соединения.

~~~python
import sys
sys.path.insert(0, "examples/Общие/МКС")
from self_description import Model
from storage import add_storage
from projections import add_projections, record
from property_calls import add_calls, bind, plan

sources = {"Запуски": "js", "Текущие": "s", "Завершены": "j",
           "Входы": "ja", "Известны": "ja", "Источники": "jabrt",
           "Ответы": "brtv", "ВПути": "brt"}
graph = """
Живые         Соединить Запуски    Текущие
Кандидаты     Оставить  Живые      j
Активны       Вычесть   Кандидаты  Завершены
Требуются     Соединить Активны    Входы
Ждут          Вычесть   Требуются  Известны
Связи         Соединить Ждут       Источники
Получены      Соединить Связи      Ответы
Доставка      Оставить  Получены   jav
Заполнены     Оставить  Доставка   ja
НеХватает     Вычесть   Ждут       Заполнены
Остановлены   Оставить  НеХватает  j
Готовы        Вычесть   Активны    Остановлены
КПолучению    Соединить НеХватает  Связи
Нужны         Оставить  КПолучению brt
Пакет         Вычесть   Нужны      ВПути
Назначены     Оставить  КПолучению ja
БезИсточника  Вычесть   НеХватает  Назначены
"""
m = Model()
add_storage(m)
add_projections(m)
add_calls(m)
steps = [line.split() for line in graph.splitlines() if line.strip()]
rel = "Отношения"
inputs = dict.fromkeys(sources, rel)
inputs.update({x: "Строки" for _, op, _, x in steps if op == "Оставить"})
fields = {**inputs, **{d: rel for d, *_ in steps}}
with m.change():
    m.category(rel)
    for op in ("Соединить", "Вычесть", "Оставить"):
        m.prop(op, op, rel)
        m.assign(rel, op, "Строки" if op == "Оставить" else rel)
    record(m, "Планирование", "В.", fields, inputs)
    for d, op, owner, arg in reversed(steps):
        bind(m, "В." + d, op, "В." + owner, {None: "В." + arg})
program = plan(m, "Планирование")
~~~

Зависимости передали в обратном порядке. Функция [plan](../../../../examples/Общие/МКС/property_calls.py) восстановила порядок вычисления по ролям атрибутов. Входы со значениями вроде `ja` задают постоянные списки колонок. Как в [примере с самоописанием платформы](../../../II.%20Описание%20и%20вычисление%20свойств/Механизм%20вычислений/Как%20замыкается%20самоописание%20прикладной%20платформы.md), для этого опыта читаем их из имён входов.

### Три операции в SQL

Для каждого результата построим общее табличное выражение SQLite. В соединении сравниваем все одноимённые колонки. Имена таблиц и колонок задаём сами. Произвольный пользовательский ввод в текст SQL не подставляем.

~~~python
def translate(program):
    tables = {"В." + name: (name, cols) for name, cols in sources.items()}
    clauses = []
    for i, (dest, call) in enumerate(program.calls.items()):
        left, cols = tables[call.owner]
        arg = call.context[None]
        if call.prop == "Оставить":
            keep = arg[2:]
            assert set(keep) <= set(cols)
            cols = keep
            sql = f"SELECT DISTINCT {','.join(cols)} FROM {left}"
        else:
            right, other = tables[arg]
            sql = f"SELECT * FROM {left}"
            if call.prop == "Соединить":
                sql += f" NATURAL JOIN {right}"
                cols += "".join(c for c in other if c not in cols)
            else:
                assert call.prop == "Вычесть" and cols == other
                sql += f" EXCEPT SELECT * FROM {right}"
        name = f"t{i}"
        clauses.append(f"{name}({','.join(cols)}) AS ({sql})")
        tables[dest] = name, cols
    return "WITH " + ",\n".join(clauses), tables

prefix, tables = translate(program)
db = m.db

def result(name):
    table, _ = tables["В." + name]
    return set(db.execute(f"{prefix} SELECT * FROM {table}"))

def put(name, *rows):
    marks = ",".join("?" * len(sources[name]))
    db.executemany(f"INSERT INTO {name} VALUES ({marks})", rows)

keys = {"Запуски": "j", "Источники": "ja", "Ответы": "brt"}
for name, cols in sources.items():
    fields = ", ".join(c + " NOT NULL" for c in cols)
    key = ",".join(keys.get(name, cols))
    db.execute(f"CREATE TABLE {name} ({fields}, PRIMARY KEY ({key}))")
~~~

Каждый вызов `result` получает одно отношение. Между чтениями результатов для одного состояния данные не меняем. Ключи таблиц допускают только один источник на вход и один ответ на вопрос.

### Сначала пришла цена стола

~~~python
put("Текущие", ("Ф1.7.1",))
for j, item in enumerate(("Стол", "Стол", "Стул"), 1):
    put("Запуски", (j, "Ф1.7.1"))
    put("Входы", (j, "Строка"), (j, "Цена договора"))
    put("Известны", (j, "Строка"))
    put("Источники", (j, "Цена договора", "С1", "Р4", item))

desk = ("С1", "Р4", "Стол")
chair = ("С1", "Р4", "Стул")
assert result("Пакет") == {desk, chair}
assert not result("Готовы")
put("ВПути", desk, chair)
assert not result("Пакет") and not result("Готовы")

def receive(key, value):
    db.execute("DELETE FROM ВПути WHERE b=? AND r=? AND t=?", key)
    put("Ответы", (*key, value))

receive(desk, 120)
assert result("Доставка") == {(1, "Цена договора", 120), (2, "Цена договора", 120)}
assert result("Готовы") == {(1,), (2,)}
assert not result("Пакет")
put("Завершены", (1,), (2,))
receive(chair, 45)
assert result("Готовы") == {(3,)}
put("Завершены", (3,))
assert not result("Готовы") and not result("НеХватает")
print("Проверены", len(program.calls), "обращений")
~~~

В конце получим «Проверены 17 обращений». Повторите последний раздел на заново созданных таблицах, поменяв порядок ответов. После `receive(chair, 45)` в «Доставке» должна быть только строка для проверки 3 со значением 45. Отметьте завершённой только её. После `receive(desk, 120)` должны стать готовы проверки 1 и 2.

Проверьте ещё один случай. Сразу после заполнения источников выполните `db.execute("DELETE FROM Источники WHERE j=3")`. До отправки выведите `result("БезИсточника")` и `result("Пакет")`. Третьей проверке неоткуда получить цену, в пакете только вопрос о столе. Исходные проверки пакета рассчитаны на прежние данные.

## Два исполнителя прочитали один номер попытки

В [опыте с выдачей задания](../Как%20поручить%20вычисление%20одному%20из%20нескольких%20серверов.md) уже можно выбирать исполнителя. Запустите следующий фрагмент целиком в новом процессе. Два потока открывают собственные соединения с одной временной базой. Они ждут друг друга после чтения номера попытки, поэтому оба успевают прочитать ноль.

Представление `eligible` даёт пары из задания и допустимого узла. Функция `claim` пытается получить задание, `finish` — записать ответ. Сверяем число изменённых строк. Каждый условный `UPDATE` здесь выполняется отдельной транзакцией. Время задаём числами в одной шкале. В `job` храним текущую попытку. Нулевая цена допустима, `NULL` означает, что ответа ещё нет. Ответ «Цена не установлена» из [примера с локальной копией](../Достаточно%20ли%20данных%20в%20локальной%20копии.md) в этом опыте не предусмотрен.

~~~python
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier

def connect():
    return closing(sqlite3.connect(path, isolation_level=None, timeout=5))

schema = """
CREATE TABLE price(rev, item, amount NOT NULL, PRIMARY KEY(rev,item));
CREATE TABLE installed(node, method, PRIMARY KEY(node,method));
CREATE TABLE job(
    id INTEGER PRIMARY KEY, rev NOT NULL, item NOT NULL, method NOT NULL,
    attempt INTEGER NOT NULL DEFAULT 0, worker, until_tick, answer,
    UNIQUE(rev,item)
);
INSERT INTO price VALUES ('Р4','Стол',120), ('Р4','Стул',45);
INSERT INTO installed VALUES ('С1','Чтение'), ('С2','Чтение');
INSERT INTO job(id,rev,item,method)
    VALUES (1,'Р4','Стол','Чтение'), (2,'Р4','Стул','Чтение');
CREATE VIEW eligible AS
    SELECT j.id, i.node FROM job j JOIN installed i ON j.method=i.method;
"""

def claim(db, job, node, old, now):
    return db.execute("""
        UPDATE job SET worker=:node, attempt=attempt+1, until_tick=:now+10
        WHERE id=:job AND attempt=:old AND answer IS NULL
          AND (worker IS NULL OR until_tick<=:now)
          AND EXISTS (SELECT 1 FROM eligible WHERE id=:job AND node=:node)
    """, dict(job=job, node=node, old=old, now=now)).rowcount

def compute(db, job):
    return db.execute("""
        SELECT amount FROM job JOIN price USING(rev,item) WHERE id=?
    """, (job,)).fetchone()[0]

def finish(db, job, node, attempt, value):
    return db.execute("""
        UPDATE job SET answer=?
        WHERE id=? AND worker=? AND attempt=? AND answer IS NULL
    """, (value, job, node, attempt)).rowcount

def compete(node):
    with connect() as db:
        old = db.execute("SELECT attempt FROM job WHERE id=1").fetchone()[0]
        gate.wait(timeout=5)
        return claim(db, 1, node, old, 0)

with TemporaryDirectory() as folder:
    path = Path(folder) / "jobs.db"
    with connect() as db:
        db.executescript(schema)
        assert claim(db, 1, "С3", 0, 0) == 0
        gate = Barrier(2)
        with ThreadPoolExecutor(2) as pool:
            counts = list(pool.map(compete, ["С1", "С2"]))
        assert sorted(counts) == [0, 1]
        first, = db.execute("SELECT worker FROM job WHERE id=1").fetchone()
        second = "С2" if first == "С1" else "С1"
        late = compute(db, 1)
        assert claim(db, 1, second, 1, 9) == 0
        assert claim(db, 1, second, 1, 10) == 1
        assert finish(db, 1, first, 1, late) == 0
        assert claim(db, 1, first, 2, 20) == 1
        assert finish(db, 1, first, 1, late) == 0
        assert finish(db, 1, first, 3, compute(db, 1)) == 1
        assert finish(db, 1, first, 3, 120) == 0
        assert claim(db, 1, second, 3, 30) == 0
        assert claim(db, 2, second, 0, 0) == 1
        assert finish(db, 2, second, 1, compute(db, 2)) == 1
        print(db.execute("SELECT id, attempt, answer FROM job ORDER BY id").fetchall())
~~~

Один поток изменит запись, у второго число изменённых строк будет равно нулю. Кто окажется первым, заранее неизвестно. Последующие действия в примере выполняются по очереди. В момент 9 повтор ещё запрещён, в момент 10 разрешён. Результат в обоих порядках один — `[(1, 3, 120), (2, 1, 45)]`. В каждой тройке указаны номер задания, номер принятой попытки и цена.

Уберите в `finish` условие `AND attempt=?` и соответствующий параметр из списка значений. Когда задание у второго сервера, проверка имени ещё защищает от запоздавшего ответа первого. После возврата задания первому серверу тот же ответ будет принят. Остановится проверка сразу после выдачи третьей попытки в момент 20.

[К опытам серии](../../../Приложения/Как%20повторить%20опыты.md#10.%20Клиент%20и%20серверы) · [Навигатор серии](../0.%20Клиент%20и%20серверы.md) · [Приложения к серии](../../../Приложения/0.%20Приложения.md#10.%20Клиент%20и%20серверы)
