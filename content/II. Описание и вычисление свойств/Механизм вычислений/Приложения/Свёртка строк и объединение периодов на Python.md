---
title: Свёртка строк и объединение периодов на Python
description: Как отличить ноль рублей за шкаф от отсутствия строки и почему расчёт по дням пропускает ошибку в объединении периодов.
date: 2026-12-28
updated: 2027-01-02
revision: 2
order: 2
---

У накладной Н1 и счёта-фактуры СФ1 одна и та же сумма, 520 рублей. В [примере со свёрткой строк](../Свёртка%20табличной%20части.md) мы различили документы по числу строк. В [примере с описанием свёртки](../Как%20задать%20операцию%20свёртки%20через%20свойства.md) понадобились оба числа, чтобы получить среднюю сумму строки. Для расчёта наибольшего запаса тоже сохраним два числа. Проверим на трёх днях, как их объединять.

Выполняйте блоки Python каждого из двух разделов по порядку в папке `examples/II. Описание и вычисление свойств/Механизм вычислений`. Для второго раздела откройте новый сеанс.

## Сумма и число строк

Откроем Python в папке `examples/II. Описание и вычисление свойств/Механизм вычислений`. Воспользуемся [программой для документов](../../../../examples/I.%20Модель%20данных/Категории%20и%20свойства/document_lines.py). Каждый источник выдаёт пары из ключа и значения строки. Для проверки запомним ключи в пределах одного обращения. При повторном появлении того же ключа остановимся и выясним причину. Одинаковые значения с разными ключами попадут в расчёт каждое по одному разу.

~~~python
from contextlib import closing
from operator import itemgetter
import _calculation_paths
from document_lines import DocumentLines

def fold(x, source, indicator, operation):
    seen = set()
    values = []
    for key, row in source(x):
        if key in seen:
            raise ValueError(f"Повтор ключа {key} у {x}")
        seen.add(key)
        values.append(indicator(row))
    return operation(values)

def lines(doc):
    for row in docs.rows(doc):
        yield row["НомерСтроки"], row

def selected(x):
    doc, product = x
    for n, row in lines(doc):
        if row["Номенклатура"] == product:
            yield n, row

def one(row):
    return 1

amount = itemgetter("Сумма")
with closing(DocumentLines()) as docs:
    for doc in ("Н1", "СФ1"):
        print(doc, fold(doc, lines, amount, sum), fold(doc, lines, one, sum))
    products = ("Стол", "Стул", "Шкаф")
    for change in (False, True):
        if change:
            docs.add_line("Н1", "Шкаф", 1, 0)
        for product in products:
            x = ("Н1", product)
            print(product, fold(x, selected, amount, sum),
                  fold(x, selected, one, sum))
~~~

Первые две строки вывода — `Н1 520 3` и `СФ1 520 2`. Для шкафа сначала получим `0 0`, потом `0 1`. Чтобы взять товары из документа, замените `for product in products:` на `for product in sorted({r["Номенклатура"] for _, r in lines("Н1")}):`. Теперь в первой таблице шкафа не будет. Во второй останется одна строка по шкафу с нулевой суммой.

### Изменение остатка и число движений

Для движений воспользуемся [готовой программой](../../../../examples/II.%20Описание%20и%20вычисление%20свойств/Механизм%20вычислений/movement_folds.py). Она создаёт журнал из [опыта с двумя проекциями](../Движения%20как%20табличные%20части%20регистратора%20и%20позиции.md), добавляет в календарь 23 июня и применяет ту же функцию `fold`. Её можно запустить из корня библиотеки.

~~~powershell
python "examples/II. Описание и вычисление свойств/Механизм вычислений/movement_folds.py"
~~~

Вот самостоятельный фрагмент для изменения границ в Python из папки примеров. Он не зависит от ранее введённых определений.

~~~python
from operator import itemgetter
from movement_folds import journal, project, by_pos, days, fold, one

def movements(x):
    pos, a, b = x
    if a > b:
        raise ValueError("Начало позже конца")
    for key, row in project(m, by_pos, pos):
        if a < row["П.Дата"] <= b:
            yield (key["К.Регистратор"], key["К.Номер"]), row

qty = itemgetter("П.Штук")
with journal() as m:
    for a, b in ((days[0], days[2]), (days[1], days[2]), (days[2], days[3])):
        x = ("П2", a, b)
        print(a, b, fold(x, movements, qty, sum), fold(x, movements, one, sum))
~~~

По пачкам за 21–22 июня получим изменение 0 и два движения, за 22 июня — изменение −25 и одно движение, за 23 июня — два нуля. Замените П2 на К5. За 21–22 июня должно получиться увеличение на один отрезок при трёх движениях.

## Объединение соседних периодов

Для каждого периода сохраним пару $(D,M)$. Здесь $D$ — изменение остатка, $M$ — наибольший прирост от начала периода с учётом начального нуля. При объединении периодов надо сравнить $M_1$ и $D_1+M_2$.

Откроем новый сеанс Python в папке `examples/II. Описание и вычисление свойств/Механизм вычислений`. Построим [описание категории](../../../../examples/Общие/МКС/projections.py) для объединения периодов. Воспользуемся [программой для графа обращений](../../../../examples/Общие/МКС/property_calls.py). Нарочно опишем вычисление Р.M первым.

~~~python
from operator import add
import _calculation_paths
from self_description import Model
from storage import add_storage
from projections import add_projections, record
from property_calls import add_calls, bind, plan

m = Model()
add_storage(m)
add_projections(m)
add_calls(m)
methods = {"Сумма": add, "Большее": max}
calc = "Объединение периодов"
inputs = ("D1", "M1", "D2", "M2")
fields = (*inputs, "D", "Кандидат", "M")

with m.change():
    for p in methods:
        m.prop(p, p, "Целые")
        m.assign("Целые", p, "Целые")
    record(m, calc, "Р.", {a: "Целые" for a in fields}, keys=inputs)
    bind(m, "Р.M", "Большее", "Р.M1", {None: "Р.Кандидат"})
    bind(m, "Р.D", "Сумма", "Р.D1", {None: "Р.D2"})
    bind(m, "Р.Кандидат", "Сумма", "Р.D1", {None: "Р.M2"})

order = plan(m, calc)

def join(left, right):
    d1, m1 = left
    d2, m2 = right
    args = {"Р.D1": d1, "Р.M1": m1, "Р.D2": d2, "Р.M2": m2}
    row = order.run(m, args, methods)
    return row["Р.D"], row["Р.M"]

print(join((25, 25), (-25, 0)))
print(join((-25, 0), (25, 25)))
print(join((10, 10), (0, 25)))
~~~

Получим `(0, 25)`, `(0, 0)` и `(10, 35)`. В первых двух строках изменили порядок периодов. В последней объединили один день с двумя следующими.

В том же сеансе переберём последовательности длиной от нуля до пяти со значениями от −2 до 2. Для первой операции это целые суммы строк, в том числе со знаком, для второй — изменения по дням. Это проверка арифметики операций. Для каждого разреза сравним итог из двух частей с прямым вычислением по всей последовательности. В `accumulate` включим ноль на начальной границе.

~~~python
from itertools import accumulate, product

def totals(xs):
    rows = (0, 0)
    days = (0, 0)
    for x in xs:
        s, n = rows
        rows = (s + x, n + 1)
        days = join(days, (x, max(0, x)))
    return rows, days

sequences = splits = 0
daily_errors = split_errors = 0
for n in range(6):
    for xs in product(range(-2, 3), repeat=n):
        sequences += 1
        amounts = (sum(xs), n)
        changes = (sum(xs), max(accumulate(xs, initial=0)))
        rows, days = totals(xs)
        assert rows == amounts
        daily_errors += days != changes
        for k in range(n + 1):
            splits += 1
            (s1, n1), left = totals(xs[:k])
            (s2, n2), right = totals(xs[k:])
            assert (s1 + s2, n1 + n2) == amounts
            split_errors += join(left, right) != changes

print(sequences, splits, daily_errors, split_errors)
m.db.close()
~~~

Теперь в строке `bind` для атрибута Р.Кандидат заменим `"Р.M2"` на `"Р.D2"`. Повторим оба фрагмента с начала.

Первые два числа последней строки — количество последовательностей и разбиений. Следом идут числа ошибок при добавлении по одному дню и при объединении двух частей. С исходным описанием получим `3906 22461 0 0`, с изменённым — `3906 22461 0 3201`. В трёхдневном примере вместо `(10, 35)` появится `(10, 10)`.

[Свёртка табличной части](../Свёртка%20табличной%20части.md) · [Как задать операцию свёртки через свойства](../Как%20задать%20операцию%20свёртки%20через%20свойства.md) · [Навигатор серии](../0.%20Механизм%20вычислений.md) · [Приложения к серии](../../../Приложения/0.%20Приложения.md#6.%20Механизм%20вычислений)
