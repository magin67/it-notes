"""Опыты 24–25. Фиксированный SQL из заметки и сверка с построчным расчётом.

Запрос относится к полной истории муки на Основном складе с нулевым началом.
Дополнительно проверяем нарушение предположения о неотрицательных остатках.
"""

from contextlib import closing
from itertools import combinations_with_replacement
import _calculation_paths
from stock_report import (DATES, PACK, FIRST, FLOUR, LAST, MOVES, STORE,
                          calculate, example, repack, report, sell)

sql = """WITH Расчёт AS (
    SELECT ф.Фасовка,
           COALESCE(SUM(д.Штук) FILTER (WHERE д.Шаг <= :начало), 0) AS Н,
           COALESCE(SUM(д.Штук), 0) AS К,
           COUNT(*) FILTER (WHERE д.Шаг > :начало) AS Д
    FROM Фасовки ф
    LEFT JOIN Позиции п
      ON п.Счёт = :счёт AND п.Склад = :склад AND п.Товар = ф.Товар
     AND COALESCE(п.Вид, '') = ''
     AND COALESCE(п.Фасовка, '') = COALESCE(ф.Фасовка, '')
     AND COALESCE(п.Длина, 0) = 0
    LEFT JOIN Движения д
      ON д.Позиция = п.Номер AND д.Шаг <= :конец
    WHERE ф.Товар = :товар
    GROUP BY ф.Фасовка
)
SELECT Фасовка, Н AS "Начальный остаток", К AS "Конечный остаток"
FROM Расчёт
WHERE Н > 0 OR К > 0 OR Д > 0
ORDER BY Фасовка
"""
details = sql[:sql.rindex("SELECT")] + "SELECT * FROM Расчёт ORDER BY Фасовка"


def compare():
    m, _ = example()
    with closing(m.db):
        for change in (None, repack, sell):
            if change:
                change(m)
            before = m.db.total_changes
            for a, b in combinations_with_replacement(DATES, 2):
                params = dict(счёт="Запасы", товар=FLOUR, склад=STORE,
                              начало=m.attr(a, "Дт.Шаг"), конец=m.attr(b, "Дт.Шаг"))
                result = m.db.execute(sql, params)
                columns = tuple(col[0] for col in result.description)
                assert (columns, result.fetchall()) == report(m, a, b)
                expected = [(r["Р.Фасовка"], r[FIRST], r[LAST], r[MOVES])
                            for r in calculate(m, a, b)]
                assert m.db.execute(details, params).fetchall() == expected
            assert m.db.total_changes == before
        print("Все 30 ведомостей и показатели до отбора совпали.")


def repeat_sale():
    m, _ = example()
    with closing(m.db):
        repack(m)
        a, b = DATES[2:]
        params = dict(счёт="Запасы", товар=FLOUR, склад=STORE,
                      начало=m.attr(a, "Дт.Шаг"), конец=m.attr(b, "Дт.Шаг"))
        control = sql.replace("Н > 0 OR К > 0", "Н <> 0 OR К <> 0")
        for n, balance in ((1, 0), (2, -25)):
            sell(m)
            count, = m.db.execute("SELECT count(*) FROM Движения").fetchone()
            row = calculate(m, a, b, pack=PACK)
            before = row[FIRST], row[LAST], row[MOVES]
            assert count == n + 3 and before == (balance, balance, 0)
            assert (PACK, *before) in m.db.execute(details, params).fetchall()
            assert m.db.execute(sql, params).fetchall() == report(m, a, b)[1] == []
            visible = m.db.execute(control, params).fetchall()
            assert visible == ([(PACK, -25, -25)] if n == 2 else [])
            print("Продаж:", n, "Записей:", count, "До отбора:", before,
                  "Контроль по ненулевым остаткам:", visible)


if __name__ == "__main__":
    compare()
    repeat_sale()
