"""Два итога, общий план вычислений и исправление продажи.

python -B "examples/II. Описание и вычисление свойств/Табличное представление данных/check_calculation_plan.py"
"""

from collections import Counter, defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

import _table_paths
from check_fold_response import KEYED, LOW, correction_bounds, describe_updates, save
from check_retroactive import TestWarehouse, changes, correction
from check_saved_totals import ANY, BY_ITEM, ITEM, MONTH, number
from check_total_order import OP, STEP, describe, fold, steps
from self_description import require
from stock_report import STORE
from turnover_data import catalog, kettles
from turnover_forms import create_formation
from turnover_model import FIRST, LAST
from turnover_query import calculate, prepare_batch
from warehouse import equal
from warehouse_store import CORRECTION, Command, create, snapshot, template


@dataclass(frozen=True)
class Fold:
    dimension: str
    operation: str
    arguments: tuple  # (ключ аргумента, номер источника значения) в порядке ключей


class Plan:
    """Нумерация начинается с разных обращений. Свёртка ссылается только на готовые номера."""

    def __init__(self, rows, dimensions, uses, count):
        self.rows = rows
        self.dimensions = dimensions
        self.inputs = {(i, field): index for i, field, index in uses}
        self.count = count
        self.folds = {}

    @classmethod
    def from_batch(cls, batch):
        return cls(batch.rows, (batch.item, batch.month), batch.uses, len(batch.requests))

    def total(self, m, field, indexes):
        """Делим ключи на группы по тем переменным, которые останутся после шага."""
        order = {d: m.read(field, STEP, d) for d in self.dimensions}
        require(set(order.values()) == set(range(1, len(order) + 1)),
                f"Проверьте номера шагов у {field}")
        dims = sorted(order, key=order.get)
        layer = {}
        for i in indexes:
            key = tuple(self.rows[i][d] for d in dims)
            require(key not in layer, "Повтор ключа расчёта")
            layer[key] = self.inputs[i, field]
        require(layer, "Для итога не выбраны записи")
        for dimension in dims:
            operation = m.read(field, OP, dimension)
            require(operation, f"Не задана операция у {field} по {dimension}")
            groups = defaultdict(list)
            for (k, *rest), source in layer.items():
                groups[tuple(rest)].append((k, source))
            layer = {}
            for key, args in groups.items():
                args.sort()
                if operation in (FIRST, LAST):
                    require(dimension == MONTH and number(args[-1][0]) - number(args[0][0]) + 1
                            == len(args), "Для остатков нужны смежные месяцы")
                if len(args) == 1:
                    # Все операции опыта на одном аргументе возвращают его значение.
                    layer[key] = args[0][1]
                else:
                    node = Fold(dimension, operation, tuple(args))
                    layer[key] = self.folds.setdefault(node, self.count + len(self.folds))
        return layer[()]

    def run(self, inputs, model=None):
        require(set(inputs) == set(range(self.count)), "Неполный ответ на запрос")
        state = {i: (v, None) for i, v in inputs.items()}
        for node, index in self.folds.items():
            values = {k: state[j][0] for k, j in node.arguments}
            keep = model is not None and model.read(node.operation, LOW, KEYED) is not None
            state[index] = save(node.operation, values, keep)
        return state

    def revise(self, m, old, deltas, registration):
        """Временные записи о поправках создаём для одного перехода к новому срезу."""
        require(all(0 <= i < self.count for i in deltas), "Чужое обращение")
        new, log = dict(old), {}
        for i, delta in deltas.items():
            new[i] = (old[i][0] + delta, None)
        with m.change():
            for node, index in self.folds.items():
                changes_by_key = {k: new[j][0] - old[j][0] for k, j in node.arguments}
                if not any(changes_by_key.values()):
                    continue
                value, key = old[index]
                ref = f"Регистрация {registration}, итог {index}"
                limits = correction_bounds(m, ref, node.operation, key, changes_by_key)
                if limits is not None and limits[0] == limits[1]:
                    new[index] = value + limits[0], key
                    log[index] = "Поправка" if limits[0] else "Перенос"
                else:
                    values = {k: new[j][0] for k, j in node.arguments}
                    new[index] = save(node.operation, values, key is not None)
                    log[index] = "Повторная свёртка"
        return new, log


def inputs_changed(batch, impact):
    """Вклад новой регистрации уже распределён по переменным функцией changes из check_retroactive."""
    deltas = {}
    for i, field, index in batch.uses:
        row = batch.rows[i]
        delta = impact.get((row[batch.item], row[batch.month], field), 0)
        # Общий ответ исправляем один раз, даже если он нужен в нескольких местах.
        require(deltas.setdefault(index, delta) == delta, "Разные поправки к одному обращению")
    return {i: d for i, d in deltas.items() if d}


def compile_orders(m, formation):
    batch = prepare_batch(m, formation, fields=(BY_ITEM, ANY))
    plan = Plan.from_batch(batch)
    roots = {r.field: plan.total(m, r.field, range(len(batch.rows))) for r in batch.resources}
    return batch, plan, roots


def amounts(roots, state):
    return tuple(state[roots[field]][0] for field in (BY_ITEM, ANY))


def check():
    with template() as m, TemporaryDirectory() as folder:
        commands = kettles(m)
        path = Path(folder) / "склад.sqlite"
        create(m, path)
        writer = TestWarehouse(path)
        with closing(writer.db):
            for command in commands:
                writer.post(command)
            with snapshot(path) as db:
                items, _, dates = catalog(db)
                known = db.sequence()
            report = describe(m, items)
            formation = create_formation(m, "Ф1", report, STORE, items, *dates)
            describe_updates(m)
            batch, plan, roots = compile_orders(m, formation)
            sizes = (len(batch.rows), len(batch.uses), plan.count, len(plan.folds))
            equal(sizes, (6, 12, 6, 7))
            print("Ключи, назначения ответов, разные обращения, свёртки", sizes)
            with snapshot(path, known) as db:
                statements = []
                db.db.set_trace_callback(statements.append)
                inputs, _, _ = batch.read(db)
                equal(sum("WITH Обращения AS" in sql for sql in statements), 1)
            initial = plan.run(inputs, m)
            equal(amounts(roots, initial), (250, 280))
            sale = writer.document("Д7").command
            writer.post(Command("К10", CORRECTION, sale.day, sale.pack, 15,
                                "Кладовщик", "Акт от 02.04.2027", "Д7"))

        with snapshot(path) as db:
            seq = db.sequence()
            impact = changes(m, formation, correction(db, known))
        deltas = inputs_changed(batch, impact)
        equal(sorted(deltas.values()), [5, 5])
        updated, log = plan.revise(m, initial, deltas, seq)
        equal(Counter(log.values()), {"Перенос": 1, "Поправка": 3, "Повторная свёртка": 1})
        equal(amounts(roots, updated), (255, 280))
        print("Номер | Операция | Аргументы | Было | Стало | Действие")
        for i, (item, _, _, day, _) in enumerate(batch.requests):
            print(i, "Остаток", (item, day), initial[i][0], updated[i][0],
                  "Поправка" if i in deltas else "—", sep=" | ")
        for node, i in plan.folds.items():
            print(i, node.operation, node.arguments, initial[i][0], updated[i][0],
                  log.get(i, "—"), sep=" | ")
        print("Заявки", amounts(roots, initial), "→", amounts(roots, updated))

        # Контроль полным запросом и независимой свёрткой из check_total_order на обеих границах.
        for boundary, expected in ((known, initial), (seq, updated)):
            with snapshot(path, boundary) as db:
                full = calculate(m, db, formation)
                actual = batch.read(db)[0]
            equal(plan.run(actual, m), expected)
            direct = tuple(fold(full.rows, f, steps(m, f, (ITEM, MONTH)))[1] for f in (BY_ITEM, ANY))
            equal(direct, amounts(roots, expected))

        # Копируем порядок шагов второй заявки в первую. Сами обращения не меняются.
        with m.change():
            for dim in (ITEM, MONTH):
                m.db.execute("UPDATE fact SET v=? WHERE x=? AND p=? AND ctx=?",
                             (m.read(ANY, STEP, dim), BY_ITEM, STEP, dim))
        other, shared, outputs = compile_orders(m, formation)
        equal(other.requests, batch.requests)
        equal(len(shared.folds), 4)
        equal(outputs[BY_ITEM], outputs[ANY])
        result = amounts(outputs, shared.run(inputs, m))
        equal(result, (280, 280))
        print("После замены двух номеров шагов", len(shared.folds), "свёртки. Заявки", result)
        print("Проверки пройдены.")


if __name__ == "__main__":
    check()
