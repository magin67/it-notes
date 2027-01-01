---
title: Спецификация и граф обращений на Python
description: Как проверить путь к детали, построить граф по описанию вклада строки и пересчитать число винтов после правки в спецификации Б.
date: 2026-12-28
updated: 2027-01-02
revision: 2
order: 3
---

Кладовщик выдал четыре винта вместо восьми. В [примере с рекурсивным расчётом](../Итерационные%20и%20рекурсивные%20вычисления.md) мы проследили путь к каждому слагаемому. В [опыте с графом обращений](../Как%20одни%20обращения%20к%20свойствам%20порождают%20другие.md) два пути прошли через одну сборку К. Проверим, как посчитать её состав один раз и сохранить оба вклада в требование.

Для каждого раздела откройте отдельный сеанс Python в папке `examples/II. Описание и вычисление свойств/Механизм вычислений`. Внутри раздела выполняйте фрагменты по порядку. Вариант с циклом проверяйте только в функции `finish` с контролем пути. В [рекурсивном запросе для расчёта потребности](../Итерационные%20и%20рекурсивные%20вычисления.md) такой проверки нет.

## Пути от изделия к детали

Запустим Python в папке `examples/II. Описание и вычисление свойств/Механизм вычислений`. Выполним три фрагмента подряд. Начнём с [программы для накладных](../../../../examples/I.%20Модель%20данных/Категории%20и%20свойства/document_lines.py). Она создаёт базу SQLite в памяти.

Функция `finish` получает начальное состояние, функцию шага и правило `mark`, по которому проверяет повтор в текущей ветви. Шаг возвращает словарь. Его ключ — номер строки, значение — следующее состояние. Пустой словарь означает, что мы дошли до конца ветви.

~~~python
from collections import Counter
from contextlib import closing
import _calculation_paths
from document_lines import DocumentLines

def finish(start, steps, mark):
    pending = [((), (), start)]
    result = []
    while pending:
        path, ancestors, state = pending.pop()
        label = mark(state)
        chain = ancestors + (label,)
        if label in ancestors:
            raise ValueError("Цикл " + " → ".join(map(str, chain)))
        branches = steps(state)
        if not branches:
            result.append((path, state))
        for number, child in reversed(sorted(branches.items())):
            pending.append((path + (number,), chain, child))
    return result

def invoice(state):
    doc, last, amount, count = state
    row = docs.db.execute("""
        SELECT НомерСтроки, Количество * Цена FROM Товары
        WHERE Владелец = ? AND НомерСтроки > ?
        ORDER BY НомерСтроки LIMIT 1
    """, (doc, last)).fetchone()
    if row is None:
        return {}
    number, value = row
    return {number: (doc, number, amount + value, count + 1)}

with closing(DocumentLines()) as docs:
    docs.db.execute("""UPDATE Товары SET НомерСтроки = 7
                       WHERE Владелец = 'Н1' AND НомерСтроки = 3""")
    print(finish(("Н1", 0, 0, 0), invoice, lambda x: x[:2]))
~~~

Получили `[((1, 2, 7), ('Н1', 7, 520, 3))]`. В накладной при проверке повтора берём документ вместе с номером последней учтённой строки. Если взять один документ, программа объявит циклом уже переход к первой строке.

Что произойдёт, когда у состояния окажется два продолжения? В стек `pending` положим оба, сначала второе, затем первое. Пока разбираем первое, второе остаётся в стеке со своим путём и своими предками. Рекурсивное определение потребности мы тем самым исполним в цикле, без вложенных вызовов функции.

~~~python
purchased = {"Винт", "Шайба"}
parts = {
    "У": {1: ("А", 2), 2: ("Б", 1)},
    "А": {1: ("Винт", 2), 2: ("Шайба", 1)},
    "Б": {1: ("Винт", 4)},
}

def components(state):
    item, qty = state
    if item in purchased:
        return {}
    if not parts.get(item):
        raise ValueError("Нет состава у " + item)
    return {i: (part, qty * norm)
            for i, (part, norm) in parts[item].items()}

def demand(item, qty):
    leaves = finish((item, qty), components, lambda x: x[0])
    total = Counter()
    for path, (part, number) in leaves:
        print(path, part, number)
        total[part] += number
    return dict(total)

print(demand("У", 1))
~~~

Перед итогом `{'Винт': 8, 'Шайба': 2}` программа напечатает три строки с путями из спецификации с прямыми деталями. Складывать количества она начнёт только после успешного обхода всех ветвей.

Второй фрагмент можно выполнить ещё три раза, меняя вызов или состав. После каждой пробы верните исходный вариант. Перед третьим фрагментом снова выполните второй без изменений.

| Что изменить | Что получим |
|---|---|
| Запросить `demand("У", 3)` | 24 винта и 6 шайб |
| Перед расчётом записать `parts["А"][3] = ("У", 1)` | Цикл У → А → У |
| Перед расчётом записать `parts["Б"] = {}` | Нет состава у Б |

### Проверка типа следующего состояния

До сих пор мы сами передавали в `finish` функцию шага. Теперь запишем в [модели категорий и свойств](../../../../examples/Общие/МКС/self_description.py) по ссылке на свойство шага для каждого расчёта. При подготовке прочитаем ссылку и проверим тип ответа. Функция `fixed_context` из [программы обращений к свойствам](../../../../examples/Общие/МКС/property_calls.py) проверит, назначено ли свойство категории владельцев, и вернёт тип контекста.

~~~python
import _calculation_paths
from self_description import Model, require
from storage import add_storage
from projections import record
from property_calls import fixed_context

m = Model()
add_storage(m)
doc_type, need_type = "Состояние подсчёта", "Потребность"
count_rows, expand = "Подсчёт накладной", "Развёртывание спецификации"
by_row, by_part = "Шаг по накладной", "Шаг по составу"
with m.change():
    for name in ("Документы", "Изделия", "Расчёты"):
        m.category(name)
    record(m, doc_type, "Д.", {"Документ": "Документы", "Последняя": "Целые",
                               "Сумма": "Целые", "Строк": "Целые"})
    record(m, need_type, "П.", {"Изделие": "Изделия", "Количество": "Целые"})
    m.prop("Продолжения", "Продолжения", "Свойства")
    m.assign("Расчёты", "Продолжения", "Пустой контекст")
    for task, step, category in ((count_rows, by_row, doc_type),
                                 (expand, by_part, need_type)):
        m.register(task, "Расчёты")
        m.prop(step, step, category)
        m.assign(category, step, "Целые")
        m.put(task, "Продолжения", step)

def prepare(task, category):
    step = m.read(task, "Продолжения")
    require(m.attr(step, "С.Тип") == category, "Неверный тип ответа")
    require(fixed_context(m, category, step) == "Целые", "Неверный контекст")
    return {by_row: invoice, by_part: components}[step]

row_step = prepare(count_rows, doc_type)
assert row_step is invoice
step = prepare(expand, need_type)
print(finish(("У", 1), step, lambda x: x[0]))
m.db.close()
~~~

Получили те же три вхождения. Заменим последний аргумент в строке `m.put` на `by_part` и повторим третий фрагмент. Теперь у обоих расчётов указан «Шаг по составу». При подготовке подсчёта накладной получим сообщение «Неверный тип ответа».

## Один расчёт на сборку

Откроем новый сеанс Python и выполним следующие фрагменты по порядку из папки `examples/II. Описание и вычисление свойств/Механизм вычислений`. Для начала опишем зависимости обеих задач вручную. Затем получим связи для спецификации из описания вклада строки.

У каждого свойства в опыте одно назначение. Запишем ключ тройкой «Свойство, Владелец, Контекст». По ключу функция `requests` даст таблицу мест использования ответов. Из неё возьмём множество различных ключей, от которых зависит расчёт. По этим множествам [упорядочим вычисления](../../../III.%20Изменение%20данных%20и%20исполнение%20операций/Поддержка%20инвариантов/Граф%20действий.md). Каждый ключ обработаем один раз.

~~~python
from graphlib import TopologicalSorter, CycleError

def compute(roots, requests, calculate):
    uses = {}
    pending = list(roots)
    while pending:
        key = pending.pop()
        if key in uses:
            continue
        uses[key] = requests(key)
        pending.extend(uses[key].values())

    deps = {key: set(places.values()) for key, places in uses.items()}
    order = list(TopologicalSorter(deps).static_order())
    answers = {}
    for key in order:
        inputs = {place: answers[other] for place, other in uses[key].items()}
        answers[key] = calculate(key, inputs)
    return answers, uses
~~~

Обратите внимание, где понадобился `set`. Для определения порядка нам хватает множества `deps[key]`. Когда приходит очередь выполнять расчёт, берём из `uses[key]` все места и в каждое подставляем готовый ответ. Два места могут ссылаться на один ключ.

Начнём с винтов для У. В этом варианте А и Б имеют общую сборку К. На каждую К идут два винта. Внутри одного обращения место обозначим парой «Атрибут, Номер строки». У покупной детали зависимостей нет.

~~~python
P = "Потребность на единицу"
slot = "Р.На единицу"
purchased = {"Винт", "Шайба"}
parts = {
    "У": {1: ("А", 2), 2: ("Б", 1)},
    "А": {1: ("К", 1), 2: ("Шайба", 1)},
    "Б": {1: ("К", 2)},
    "К": {1: ("Винт", 2)},
}

def requests(key):
    _, x, d = key
    if x in purchased:
        return {}
    if not parts.get(x):
        raise ValueError("Нет состава у " + x)
    return {(slot, i): (P, child, d) for i, (child, q) in parts[x].items()}

def calculate(key, inputs):
    _, x, d = key
    if x in purchased:
        return int(x == d)
    return sum(q * inputs[slot, i] for i, (child, q) in parts[x].items())

root = (P, "У", "Винт")
common = (P, "К", "Винт")
answers, uses = compute([root], requests, calculate)
print(answers[root], answers[common])
print(sorted((key[1], i) for key in uses
             for (field, i), other in uses[key].items() if other == common))
~~~

На У требуется 8 винтов, на К — 2. Список `[('А', 1), ('Б', 1)]` показывает, в какие строки попала норма для К.

Получим расшифровку. Затем оставим деталь свободной. В опыте для этого переберём все покупные детали и передадим оба вопроса одной программе.

~~~python
def breakdown(root, answers, uses):
    todo = [(root, (), 1)]
    while todo:
        key, path, qty = todo.pop()
        if not uses[key] and answers[key]:
            yield path, qty * answers[key]
        for (field, i), child in uses[key].items():
            norm = parts[key[1]][i][1]
            todo.append((child, path + (i,), qty * norm))

print(sorted(breakdown(root, answers, uses)))
roots = [(P, "У", d) for d in sorted(purchased)]
values, links = compute(roots, requests, calculate)
print({key[2]: values[key] for key in roots})
~~~

По двум путям получили по четыре винта. Вся потребность — восемь винтов и две шайбы. Обращения $P(\text{К},\text{Винт})$ и $P(\text{К},\text{Шайба})$ различаются контекстом. Первое дало 2, второе — 0. Если в справочнике тысячи покупных деталей, такой перебор может оказаться неудобным. Вопрос о том, как выбрать только достижимые детали, пока оставим открытым.

Вернёмся к накладной. В [учебной базе](../../../../examples/I.%20Модель%20данных/Категории%20и%20свойства/document_lines.py) прочитаем её строки по порядку. Для каждого номера запомним предыдущий номер и сумму текущей строки. В каждом обращении по имеющейся строке атрибут Д.Предыдущий итог заполняем один раз. Дополнительный ключ строки не нужен.

~~~python
from contextlib import closing
import _calculation_paths
from document_lines import DocumentLines

T = "Итог по строку"
before = ("Д.Предыдущий итог", None)

def invoice(db, doc):
    rows, last = {}, 0
    for i, amount in db.execute("""
        SELECT НомерСтроки, Количество * Цена FROM Товары
        WHERE Владелец = ? ORDER BY НомерСтроки
    """, (doc,)):
        rows[i] = last, amount
        last = i

    def requests(key):
        _, owner, i = key
        return {before: (T, owner, rows[i][0])} if i else {}

    def calculate(key, inputs):
        i = key[2]
        if not i:
            return (0, 0)
        s, n = inputs[before]
        return (s + rows[i][1], n + 1)

    return compute([(T, doc, last)], requests, calculate)

with closing(DocumentLines()) as docs:
    docs.db.execute("""UPDATE Товары SET НомерСтроки = 7
                       WHERE Владелец = 'Н1' AND НомерСтроки = 3""")
    totals, previous = invoice(docs.db, "Н1")
    print([(key[2], value) for key, value in totals.items()])
~~~

В порядке готовности ответов получились номера 0, 1, 2, 7. Последний ответ — $(520,3)$. Все четыре обращения прошли через ту же функцию `compute`, что и потребность в винтах.

### Зависимость из описания вклада строки

До сих пор в `requests` мы сами написали, что у компонента надо спросить потребность в детали. Запишем эту связь с помощью [программы обращений к свойствам](../../../../examples/Общие/МКС/property_calls.py). Вернёмся к исходному варианту с общей сборкой К.

Функция `generate` построит категории обращений по назначениям свойств. Четыре строки из [таблицы расчёта вклада](../Как%20одни%20обращения%20к%20свойствам%20порождают%20другие.md#Один%20ответ%20в%20двух%20строках) зададим с помощью `bind` в обратном порядке. Порядок выполнения определит `plan`.

~~~python
import _calculation_paths
from self_description import Model
from storage import add_storage
from projections import add_projections, record
from property_calls import add_calls, generate, bind, plan
from operator import mul

m = Model()
add_storage(m)
add_projections(m)
add_calls(m)
I, X, D = "Целые", "Изделия", "Покупные"
with m.change():
    for c in (X, D, "Сборочные единицы"):
        m.category(c)
    for x in set(parts) | purchased:
        m.register(x, X)
        m.include(x, D if x in purchased else "Сборочные единицы")
    record(m, "Деталь и номер", "С.", {"Деталь": D, "Номер": I})
    for p, owner, ctx, result in [
        (P, X, D, I),
        ("Компонент", X, I, X),
        ("Норма", X, I, I),
        ("Произведение", I, I, I),
        ("Вклад строки", X, "Деталь и номер", I),
    ]:
        m.prop(p, p, result)
        m.assign(owner, p, ctx)
generate(m, X, P, "Изделие", "Расчёт потребности", "П")
generate(m, X, "Вклад строки", "Изделие", "Расчёт вклада", "Р",
         {"Компонент": "Компонент", "Норма": "Норма", "На единицу": P})
with m.change():
    bind(m, "Р.Вклад строки", "Произведение", "Р.Норма", {None: slot})
    bind(m, slot, P, "Р.Компонент", {None: "Р.Деталь"})
    bind(m, "Р.Норма", "Норма", "Р.Изделие", {None: "Р.Номер"})
    bind(m, "Р.Компонент", "Компонент", "Р.Изделие", {None: "Р.Номер"})
program = plan(m, "Расчёт вклада")

methods = {
    "Компонент": lambda x, i: parts[x][i][0],
    "Норма": lambda x, i: parts[x][i][1],
    "Произведение": mul,
}

def arguments(x, d, i):
    return {"Р.Изделие": x, "Р.Деталь": d, "Р.Номер": i}

def bound(key):
    _, x, d = key
    if x in purchased:
        return {}
    if not parts.get(x):
        raise ValueError("Нет состава у " + x)
    links = {}
    for i in parts[x]:
        row = arguments(x, d, i)
        for dest, call in program.calls.items():
            owner = row[call.owner]
            arg = row[call.context[None]]
            if call.prop == P:
                links[dest, i] = (call.prop, owner, arg)
                break
            row[dest] = methods[call.prop](owner, arg)
    return links

ready, attached = compute([root], bound, calculate)
assert (ready, attached) == (answers, uses)
methods[P] = lambda x, d: ready[P, x, d]
for x in ("А", "Б"):
    row = program.run(m, arguments(x, "Винт", 1), methods)
    print(x, row["Р.Компонент"], row[slot], row["Р.Вклад строки"])
m.db.close()
~~~

Функция `bound` идёт по атрибутам в порядке вычисления. Дойдя до свойства «Потребность на единицу», она уже знает владельца и деталь. Здесь запишем, **какой ответ и куда поставить**, и перейдём к другой строке. В этом описании на каждую строку приходится ровно одно такое обращение. У всех четырёх свойств простой контекст из одного аргумента.

Сравнили с первым расчётом и ответы, и связи. Затем подставили готовые ответы в граф вклада строки. Получили две строки.

| Сборка | Компонент | Р.На единицу | Р.Вклад строки |
|---|---|---:|---:|
| А | К | 2 | 2 |
| Б | К | 2 | 4 |

Попробуем по очереди внести две ошибки в вызовы `bind`. После каждой правки повторим фрагмент с созданием модели.

- У «Произведения» заменим Р.Норма на Р.Вклад строки. Функция `plan` сообщит о цикле вычислений.
- Вернём Р.Норма. В строке с `slot, P` заменим Р.Компонент на Р.Изделие. Теперь `plan` сработает, а при упорядочении обращений в `compute` получим `CycleError` с двумя одинаковыми ключами.

### Изменение спецификации Б

После проб с ошибками верните исходные привязки. Изменим число сборок К в строке 1 спецификации Б с двух на три. Запустим новый расчёт.

~~~python
parts["Б"][1] = ("К", 3)
revised, places = compute([root], requests, calculate)
print(revised[root], sorted(breakdown(root, revised, places)))
~~~

Теперь в требовании десять винтов. В расшифровке по первому пути осталось четыре, по второму стало шесть.

[Итерационные и рекурсивные вычисления](../Итерационные%20и%20рекурсивные%20вычисления.md) · [Как одни обращения к свойствам порождают другие](../Как%20одни%20обращения%20к%20свойствам%20порождают%20другие.md) · [Навигатор серии](../0.%20Механизм%20вычислений.md) · [Приложения к серии](../../../Приложения/0.%20Приложения.md#6.%20Механизм%20вычислений)
