"""Часть XI, № 96. Изменение сохранённых итогов после исправления продажи.

python -B "examples/II. Описание и вычисление свойств/Табличное представление данных/check_retroactive.py"
"""

from contextlib import closing
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import _table_paths
from check_saved_totals import ANY, BY_ITEM, ITEM, JAN, MAR, MONTH, answers, number, save
from check_total_order import describe, steps
from self_description import require
from stock_report import SOURCE, STORE
from turnover_data import CONTENT, UnitWarehouse, catalog, kettles
from turnover_forms import create_formation
from turnover_model import AS_OF, DURING, SUM, prepare, variable
from turnover_query import calculate
from warehouse import equal
from warehouse_store import CORRECTION, SALE, Command, create, snapshot, template


class TestWarehouse(UnitWarehouse):
    """В учебном складе штучных товаров разрешим одно исправление количества продажи."""

    def _entries(self, c):
        if c.operation != CORRECTION:
            return super()._entries(c)
        old = self.document(c.corrects).command
        require(old.operation == SALE and (old.day, old.pack) == (c.day, c.pack),
                "Исправляем только количество исходной продажи")
        item = self.read(c.pack, CONTENT)
        return [(item, old.quantity), (item, -c.quantity)]


def correction(db, known):
    # В опыте ровно одна новая регистрация. Читаем только её движения.
    require(db.sequence() == known + 1, "Ожидалась одна новая регистрация")
    rows = db.rows("""
        SELECT п.Склад, п.Товар, д.Дата, ж.Штук
        FROM Документы д JOIN Движения ж USING (Регистрация)
        JOIN Позиции п ON п.Номер = ж.Позиция
        WHERE д.Регистрация=? AND д.Операция=? ORDER BY ж.Строка
    """, known + 1, CORRECTION)
    require(len(rows) == 2 and rows[0][:3] == rows[1][:3], "Ожидалось исправление продажи")
    store, item, day = rows[0][:3]
    return store, item, day, sum(r[3] for r in rows)


def changes(model, formation, event):
    """Привязки аргументов берём из МКС, правила вклада относятся к исправлению продажи."""
    store, item, day, delta = event
    _, _, keys, calls = prepare(model, formation)
    impact = {}
    for field, call in calls.items():
        source = model.read(call.prop, SOURCE)
        indicator = model.read(call.prop, "Показатель строки")
        require(model.read(call.prop, "Операция свёртки") == SUM, "Нужна сумма вкладов")
        for row in keys:
            ctx = {part.split(".", 1)[1]: row[arg] for part, arg in call.context.items()}
            if row[call.owner] != item or ctx["Склад"] != store:
                continue
            if source == AS_OF:
                inside = day <= ctx["Дата"]
            else:
                require(source == DURING, "Неизвестный источник строк")
                inside = ctx["Начало"] < day <= ctx["Конец"]
            if inside:
                value = {"Изменение количества": delta, "Вклад в расход": -delta,
                         "Вклад в приход": 0, "Единица строки": 2}[indicator]
                if value:
                    impact[row[ITEM], row[MONTH], field] = value
    return impact


def periods(scope, rows):
    months = sorted({row[MONTH] for row in rows})
    return {(a, b): save(scope, [row for row in rows if a <= row[MONTH] <= b])
            for a in months for b in months if a <= b}


def refresh(old, impact, sequence):
    """Обновляем каждое из трёх чисел отдельно. Первичные движения здесь недоступны."""
    months = sorted(a for a, b in old if a == b)
    new, paths = {}, {}
    for a, b in sorted(old, key=lambda pair: pair[0] != pair[1]):
        block = deepcopy(old[a, b])
        scope = block["Условия"]
        require(sequence == scope["Регистрация"] + 1, "Нарушен порядок регистраций")
        scope["Регистрация"] = sequence
        interval = [m for m in months if a <= m <= b]
        require(interval and (interval[0], interval[-1]) == (a, b)
                and number(b) - number(a) + 1 == len(interval), "Нужны все месяцы периода")
        values = block["Итоги"]

        def update(value, shifts, read_month):
            if len(shifts) > 1:
                return min(read_month(new[m, m]["Итоги"]) for m in interval), "Из месяцев"
            shift, = shifts
            if shift == 0:
                return value, "Перенос"
            return value + shift, "Поправка"

        for t in scope["Товары"]:
            shifts = {impact.get((t, m, BY_ITEM), 0) for m in interval}
            values[BY_ITEM][t], paths[a, b, t] = update(
                values[BY_ITEM][t], shifts, lambda v: v[BY_ITEM][t])
        sums = {sum(impact.get((t, m, ANY), 0) for t in scope["Товары"]) for m in interval}
        values[ANY], paths[a, b, ANY] = update(values[ANY], sums, lambda v: v[ANY])
        new[a, b] = block
    return new, paths


def experiment(folder, ref, quantity):
    with template() as model:
        commands = kettles(model)
        path = Path(folder) / "склад.sqlite"
        create(model, path)
        writer = TestWarehouse(path)
        with closing(writer.db):
            for command in commands:
                writer.post(command)
            with snapshot(path) as db:
                known = db.sequence()
                items, _, dates = catalog(db)
                report = describe(model, items)
                with model.change():
                    for i, name in enumerate(("Начальный остаток", "Расход", "Число движений"), 5):
                        model.put(variable(name), "Порядок вывода", i, report)
                f = create_formation(model, "Ф1", report, STORE, items, *dates)
                before = calculate(model, db, f)
                plans = {r: steps(model, r, (ITEM, MONTH)) for r in (BY_ITEM, ANY)}
                scope = {"Формирование": f, "Склад": STORE, "Товары": sorted(items),
                         "Регистрация": known, "Шаги": plans}
                old = periods(scope, before.rows)
            sale = writer.document(ref).command
            # Апрель — дата акта в условии задачи. Срезы в базе различаем по номеру регистрации.
            command = Command("К10", CORRECTION, sale.day, sale.pack, quantity,
                              "Кладовщик", "Акт от 02.04.2027", ref)
            equal(writer.post(command), "Д10")
            equal(writer.post(command), "Д10")
        with snapshot(path) as db:
            seq = db.sequence()
            event = correction(db, known)
        impact = changes(model, f, event)
        new, paths = refresh(old, impact, seq)

        # Независимая проверка. Только теперь читаем полную ведомость и старый срез.
        with snapshot(path) as db:
            after = calculate(model, db, f)
        with snapshot(path, known) as db:
            equal(calculate(model, db, f).rows, before.rows)
        equal(old, periods(scope, before.rows))
        equal(new, periods({**scope, "Регистрация": seq}, after.rows))
        projected = [{field: v + impact.get((row[ITEM], row[MONTH], field), 0)
                      if isinstance(v, int) else v for field, v in row.items()} for row in before.rows]
        equal(projected, after.rows)

        print(f"\n{ref}, {event[2]}, {event[1]}. Продажа {sale.quantity} → {quantity}. Срезы {known} → {seq}.")
        print("Период | Минимумы Т1, Т2 и общего остатка | Две заявки")
        for (a, b), part in sorted(new.items()):
            v = part["Итоги"][BY_ITEM]
            print(a if a == b else a + "…" + b, (v["Т1"], v["Т2"], part["Итоги"][ANY]),
                  answers(part), sep=" | ")
        for mode in ("Перенос", "Поправка", "Из месяцев"):
            print(mode, list(paths.values()).count(mode))
        return paths, impact, answers(new[JAN, MAR])


def check():
    for ref, qty, expected, counts in (
        ("Д3", 15, (255, 285), (6, 12, 0)),
        ("Д7", 15, (255, 280), (8, 6, 4)),
        ("Д3", 20, (250, 280), (18, 0, 0)),
    ):
        with TemporaryDirectory() as folder:
            paths, impact, result = experiment(folder, ref, qty)
            equal(result, expected)
            equal(tuple(list(paths.values()).count(p) for p in ("Перенос", "Поправка", "Из месяцев")), counts)
            if qty == 20:
                equal(impact, {("Т1", JAN, variable("Число движений")): 2})
    print("\nВсе три проверки пройдены.")


if __name__ == "__main__":
    check()
