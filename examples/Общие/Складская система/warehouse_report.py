"""Запрос из № 25 для муки на Основном складе. Источник, привязки дат,
отбор и колонки читаем из описаний № 24. Исполнитель знает размещение
позиций и движений, три операции расчёта и селектор «Больше».
"""

from typing import NamedTuple

import _warehouse_paths
import order_filters as filters
import projections
from property_calls import plan
from self_description import require
from stock_report import (BALANCE, COUNT, DISPLAY, FIRST, LAST, MOVES, REPORT,
                          SOURCE, FLOUR, STORE)
from stock_units import ACCOUNT
from storage import quote


FIELDS = FIRST, LAST, MOVES, "Р.Изменение"
BOUNDS = {"Р.Начало": ":a", "Р.Конец": ":b"}


class Query(NamedTuple):
    sql: str
    parameters: dict

    def run(self, m, start, end):
        a, b = m.attr(start, "Дт.Шаг"), m.attr(end, "Дт.Шаг")
        require(a <= b, "Неверный период")
        cursor = m.db.execute(self.sql, dict(self.parameters, a=a, b=b))
        return tuple(c[0] for c in cursor.description), cursor.fetchall()


def build(m, *, before_filter=False):
    """Два варианта чтения одного расчёта. До отбора нужны и скрытые поля."""
    source = projections.plan(m, m.read(REPORT, SOURCE))
    require(not source.fixed and not source.groups[projections.CONTEXT] and
            source.groups[projections.OWNER][None].name == "Товар" and
            source.groups[projections.VALUE][None].name == "Фасовка",
            "Нужна проекция фасовок по товару")
    table = quote(m.read(source.base, "Таблица", "У1"))
    calls = plan(m, "Расчёт изменения").calls
    parameters = dict(product=FLOUR, store=STORE, account=ACCOUNT)
    aggregates = {}

    def expression(field):
        call = calls[field]
        ctx = call.context
        if call.prop == "Разность":
            return f"({expression(call.owner)} - {expression(ctx[None])})"
        require(call.owner == "Р.Товар", "Нужен расчёт по товару")
        if call.prop == BALANCE:
            date = BOUNDS[ctx["Ср.Дата"]]
            sql = f"coalesce(sum(д.Штук) FILTER (WHERE д.Шаг <= {date}), 0)"
        elif call.prop == COUNT:
            a, b = BOUNDS[ctx["П.Начало"]], BOUNDS[ctx["П.Конец"]]
            sql = f"count(*) FILTER (WHERE д.Шаг > {a} AND д.Шаг <= {b})"
        else:
            raise ValueError(f"Нет перевода свойства {call.prop} в SQL")
        # Совпавшие обращения дают один столбец внутреннего запроса.
        return aggregates.setdefault(sql, f"П{len(aggregates) + 1}")

    output = ["Фасовка"]
    for field in FIELDS:
        if before_filter or m.read(field, DISPLAY, REPORT) == "Колонка":
            output.append(f"{expression(field)} AS {quote(m.attr(field, 'А.Имя'))}")
    groups = []
    if not before_filter:
        for group in filters.read_groups(m, REPORT).values():
            terms = []
            for field, kind, arg in group:
                require(kind == filters.GREATER, "В ведомости поддержан только селектор «Больше»")
                parameter = f"limit{len(parameters)}"
                parameters[parameter] = arg
                terms.append(f"{expression(field)} > :{parameter}")
            groups.append("(" + " AND ".join(terms) + ")")

    columns = ["ф.Фасовка", *(f"{sql} AS {name}" for sql, name in aggregates.items())]
    join = """
        LEFT JOIN Позиции п
          ON п.Счёт=:account AND п.Склад=:store AND п.Товар=ф.Товар
         AND coalesce(п.Вид,'')='' AND coalesce(п.Длина,0)=0
         AND coalesce(п.Фасовка,'')=ф.Фасовка
        LEFT JOIN Движения д ON д.Позиция=п.Номер AND д.Шаг<=:b""" if aggregates else ""
    where = "WHERE " + " OR ".join(groups) if groups else ""
    sql = f"""WITH Расчёт AS (
        SELECT {", ".join(columns)}
        FROM {table} ф {join}
        WHERE ф.Товар=:product GROUP BY ф.Фасовка
    )
    SELECT {", ".join(output)} FROM Расчёт {where} ORDER BY Фасовка"""
    return Query(sql, parameters)
