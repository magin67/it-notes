---
title: Входы проверок и отбор движений на SQLite
description: Как пройти от проведения Н2 к проверкам, количествам и источникам остатка. Сопоставляем изменение вклада движения с полным пересчётом.
date: 2026-12-28
updated: 2026-12-28
revision: 1
order: 15
---

Изменился остаток перед проведением. Надо ли отказывать в продаже? Сначала отыщем в плане Н2 все входы проверки и сами величины движений. Затем от одного входа дойдём до записей журнала.

Запускайте Python 3.10 или новее из корня библиотеки с включёнными проверками `assert`. Три фрагмента к № 53 выполняйте по порядку в одном процессе. Для № 54 откройте новый сеанс. Обе базы SQLite создаются в памяти.

## От проведения к двенадцати входам

В [заметке 53](../Часть%20VI.%20Клиент%20и%20серверы/Какие%20данные%20проверить%20перед%20фиксацией%20проведения.md) соединили граф требований к совместной записи с планом вычислений. Сначала цену используют для подсказки. Затем в том же плане потребуем совпадения цен Н2 и договора.

### Какие результаты нужны проведению

Из [предыдущего примера](../Часть%20VI.%20Клиент%20и%20серверы/Как%20определить%20границы%20транзакции%20при%20проведении%20накладной.md) оставим взаимные требования. Свойство «Вместе» запишем один раз для пары. При чтении добавим обратное направление. У каждого изменения укажем, что проверить и какие величины записать.

«Кол1», «Кол2» и «Кол3» — количества по номерам строк. «Ц1», «Ц2» и «Ц3» — цены этих строк. «СтолД2» и «СтулД2» — цены договора. Логические ответы кодируем числами 0 и 1.

~~~python
import sys
sys.path.insert(0, "Examples/Категории и свойства")
from self_description import Model
from storage import add_storage
from projections import add_projections, record
from property_calls import add_calls, bind, plan

m = Model()
add_storage(m)
add_projections(m)
add_calls(m)
db = m.db
inputs = ("Версия Ожидали Черновик Попытка Моя БезОтвета НетЗапрета "
          "Столы Стулья Кол1 Кол2 Кол3 Ц1 Ц2 Ц3 СтолД2 СтулД2").split()
graph = """
ВерсияОК    Равно      Версия     Ожидали
ПопыткаОК   Равно      Попытка    Моя
Расход      Сложить    Кол1       Кол2
СтолыОК     НеМеньше   Столы      Расход
СтульяОК    НеМеньше   Стулья     Кол3
Ц1ОК        Равно      Ц1         СтолД2
Ц2ОК        Равно      Ц2         СтолД2
Ц3ОК        Равно      Ц3         СтулД2
Подсказка   Умножить   Расход     СтолД2
"""
steps = [line.split() for line in graph.splitlines() if line]
changes = ["Н", "М1", "М2", "М3", "К"]
with m.change():
    m.category("Изменения")
    for x in changes:
        m.register(x, "Изменения")
    m.prop("Вместе", "Вместе", "Целые")
    m.assign("Изменения", "Вместе", "Изменения")
    for x in changes[1:]:
        m.put("Н", "Вместе", 1, x)
    for op in ("Равно", "Сложить", "НеМеньше", "Умножить"):
        m.prop(op, op, "Целые")
        m.assign("Целые", op, "Целые")
    names = inputs + [d for d, *_ in steps]
    record(m, "Контроль", "Т.", dict.fromkeys(names, "Целые"), inputs)
    for d, op, x, y in steps:
        bind(m, "Т."+d, op, "Т."+x, {None: "Т."+y})
    m.prop("Проверить", "Проверить", "Атрибуты")
    m.assign("Изменения", "Проверить", "Строки")
    for x, attrs in {"Н": ["ВерсияОК", "Черновик", "НетЗапрета"],
                     "К": ["ПопыткаОК", "БезОтвета"],
                     "М1": ["СтолыОК"], "М2": ["СтолыОК"],
                     "М3": ["СтульяОК"]}.items():
        for attr in attrs:
            m.put(x, "Проверить", "Т."+attr, attr)
    m.prop("Записать", "Записать", "Атрибуты")
    m.assign("Изменения", "Записать")
    for i in "123":
        m.put("М"+i, "Записать", "Т.Кол"+i)
~~~

### Два обхода

В функции `roots` рекурсивный запрос находит группу Н и получает ссылки на атрибуты плана по свойствам «Проверить» и «Записать». Функция `required` идёт от этих атрибутов к входам плана. У каждого обращения берём атрибут владельца и все атрибуты контекста. Множество `seen` позволяет не разбирать повторно уже просмотренный атрибут.

~~~python
program = plan(m, "Контроль")
def roots():
    rows = list(db.execute("""
        WITH RECURSIVE edge(x,y) AS (
            SELECT x,ctx FROM fact WHERE p='Вместе' AND v=1
            UNION SELECT ctx,x FROM fact WHERE p='Вместе' AND v=1
        ), part(x) AS (
            VALUES ('Н') UNION SELECT y FROM part JOIN edge USING(x)
        )
        SELECT DISTINCT p,v FROM part JOIN fact USING(x) WHERE p IN ('Проверить','Записать')
    """))
    return {p: {v for kind,v in rows if kind == p}
            for p in ("Проверить","Записать")}

def required():
    todo = list(set.union(*roots().values()))
    seen = set()
    while todo:
        x = todo.pop()
        if x in seen:
            continue
        seen.add(x)
        if x in program.calls:
            c = program.calls[x]
            todo.extend([c.owner, *c.context.values()])
    return {x[2:] for x in seen if x in program.inputs}

advice = roots()
base = required()
print(sorted(base))
with m.change():
    for i in "123":
        m.put("М"+i, "Проверить", "Т.Ц"+i+"ОК", "Цена")
strict = roots()
extra = required() - base
print(sorted(extra))
assert extra == {"Ц1", "Ц2", "Ц3", "СтолД2", "СтулД2"}
~~~

Первый список содержит двенадцать входов. В нём нет «СтолД2», хотя в плане есть умножение расхода на эту цену для подсказки. После добавления проверок цен появятся пять новых входов. «СтолД2» встречается в добавке один раз.

### Как отличить прежнее решение от прежних движений

Вызов `decide` возвращает количества движений со знаком либо `None` при отказе. Состояние базы не меняем. Входы задаём непосредственно. В частности, `НетЗапрета` уже вычислен. В основном тексте приведён запрос, которым можно получить его из таблицы запретов.

~~~python
methods = {"Равно": lambda x,y: int(x == y),
           "НеМеньше": lambda x,y: int(x >= y),
           "Сложить": lambda x,y: x+y, "Умножить": lambda x,y: x*y}

def decide(targets, values):
    row = {"Т."+k: v for k,v in values.items()}
    def get(x):
        if x not in row:
            c = program.calls[x]
            row[x] = methods[c.prop](get(c.owner), get(c.context[None]))
        return row[x]
    checks = targets["Проверить"]
    if not all(get(x) for x in sorted(checks)):
        return None
    return tuple(-get(x) for x in sorted(targets["Записать"]))

values = dict(Версия=7, Ожидали=7, Черновик=1, Попытка=1, Моя=1,
              БезОтвета=1, НетЗапрета=1, Столы=6, Стулья=10,
              Кол1=2, Кол2=2, Кол3=4, Ц1=100, Ц2=100, Ц3=30,
              СтолД2=100, СтулД2=30)
assert decide(advice, {k: values[k] for k in base}) == (-2,-2,-4)
assert decide(strict, values) == (-2,-2,-4)
for changes, ok in [({"Столы": 4}, True), ({"Столы": 3}, False),
                    ({"НетЗапрета": 0}, False), ({"Версия": 8}, False),
                    ({"Попытка": 2}, False), ({"СтолД2": 120}, False)]:
    assert (decide(strict, values | changes) is not None) == ok
assert decide(advice, values | {"СтолД2": 120}) == (-2,-2,-4)
db.close()
~~~

Перед `db.close()` выведите `decide(strict, values | {"Кол1": 1, "Кол2": 3})`. Для новой расстановки столов получим `(-1, -3, -4)`. Общий расход столов прежний. Этот вызов моделирует новый расчёт с согласованной версией. При изменении документа в базе прежнюю команду с версией 7 пришлось бы отклонить.

В этом примере на каждое движение приходится свой вход количества. Их имена «Кол1», «Кол2», «Кол3» при сортировке идут в порядке строк. Если два движения берут число из одного входа, множество ссылок годится для поиска зависимостей, но для записи нужно сохранить обе связи с движениями. При десяти строках порядок имён тоже нельзя считать порядком строк.

## Откуда взять отбор движений

К [заметке 54](../Часть%20VI.%20Клиент%20и%20серверы/Какие%20движения%20могут%20изменить%20остаток.md). Для проверки возьмём готовый [журнал из № 26](../../../../Examples/Категории%20и%20свойства/movement_folds.py). В нём у позиции П2 на 22 июня 25 пачек муки. Склад и товар уже определены ссылкой П2. Принцип проверки тот же, что у столов на Основном складе.

Выполните фрагмент Python из корня библиотеки. Значение владельца П2 и день среза передаёт вызывающая программа. Имена «П.Дата» и «П.Штук» относятся к ответу проекции «Движения позиции». Соответствующие колонки исходной таблицы читаем из описания МКС.

~~~python
import sys
from itertools import product
sys.path.insert(0, "Examples/Категории и свойства")
from movement_folds import journal, by_pos, days
from projections import plan, project, OWNER, VALUE

def describe(m, prop, owner, cutoff):
    p = plan(m, prop)
    fixed = {**p.fixed, p.groups[OWNER][None].name: owner}
    date = p.groups[VALUE]["П.Дата"].name
    amount = p.groups[VALUE]["П.Штук"].name

    def contribution(row):
        if row is None or row[date] > cutoff:
            return 0
        if any(row[k] != v for k, v in fixed.items()):
            return 0
        return row[amount]

    return p.base, fixed, date, amount, contribution

with journal(sold=False) as m:
    table, eq, day, qty, part = describe(m, by_pos, "П2", days[2])
    print(table, eq, day, days[2], qty)

    def balance():
        return sum(row["П.Штук"] for _, row in project(m, by_pos, "П2")
                   if row["П.Дата"] <= days[2])

    def install(row):
        m.db.execute("DELETE FROM Движения WHERE Регистратор='Д3'")
        if row is not None:
            m.db.execute("""INSERT INTO Движения
                (Регистратор, Номер, Позиция, Дата, Штук)
                VALUES ('Д3',1,:Позиция,:Дата,:Штук)""", row)

    variants = [None] + [dict(Позиция=p, Дата=d, Штук=q)
        for p,d,q in product(("П1","П2"), days, (-4,-2,3))]
    assert balance() == 25
    totals = []
    for row in variants:
        install(row)
        totals.append(balance())
    for i,j in product(range(len(variants)), repeat=2):
        delta = part(variants[j]) - part(variants[i])
        assert totals[j] - totals[i] == delta
    print(len(variants)**2, "переходов")
~~~

Для строки Д3 с номером 1 рассмотрели отсутствие записи и 24 варианта её заполнения — две позиции, четыре дня и три количества. Сначала независимо посчитали остаток в каждом из 25 состояний журнала. Затем сверили все 625 пар состояний с разностью вкладов. Записи меняются только в памяти.

Поменяйте в одном из вариантов дату движения с дня после среза на день среза. Если изменившуюся запись проверить только по новой позиции и дате, что произойдёт при обратном переносе? Проверить себя можно по таблице исправлений в [№ 54](../Часть%20VI.%20Клиент%20и%20серверы/Какие%20движения%20могут%20изменить%20остаток.md).

[К опытам шестой части](Как%20повторить%20опыты%20серии.md#Опыты%20шестой%20части) · [Навигатор серии](../0.%20Категории%20и%20свойства.md)
