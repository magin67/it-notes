"""Формирования отчётов. Склад — значение с пустым контекстом, товары и месяцы — проекции № 21."""

from calendar import monthrange
from datetime import date, timedelta

import _table_paths
from projections import project, projection, record
from self_description import require
from turnover_data import calendar_day


FORMS, PERIODS = "Формирования отчётов", "Периоды отчётов"
ITEMS, MONTHS = "Предметы учёта", "Месяцы ведомости"
STORE_SOURCE, GOODS_SOURCE, MONTH_SOURCE = "Выбранный склад", "Выбранные товары", "Месяцы периода"


def describe_forms(m):
    m.category(FORMS)
    m.category(PERIODS)
    for prop, owners, result, *context in (
        ("Отчёт", FORMS, "Отчёты"),
        (STORE_SOURCE, FORMS, "Склады"),
        ("Период", FORMS, PERIODS),
        ("Первый день", PERIODS, "Даты"),
        ("Последний день", PERIODS, "Даты"),
        ("Товар выбран", FORMS, "Целые", ITEMS),
    ):
        m.prop(prop, prop, result)
        m.assign(owners, prop, *context)

    # Обе связи читаются из обычных фактов. Отдельной копии наборов нет.
    m.db.execute("""CREATE VIEW ТоварыФормирования AS
        SELECT x AS Формирование, ctx AS Товар FROM fact
        WHERE p='Товар выбран' AND v=1""")
    m.db.execute("""CREATE VIEW МесяцыФормирования AS
        SELECT ф.x AS Формирование, м.x AS Месяц
        FROM fact ф
        JOIN fact н ON н.x=ф.v AND н.p='Первый день' AND н.ctx='()'
        JOIN fact к ON к.x=ф.v AND к.p='Последний день' AND к.ctx='()'
        JOIN member м ON м.c='Месяцы ведомости'
            AND м.x BETWEEN substr(н.v,1,7) AND substr(к.v,1,7)
        WHERE ф.p='Период' AND ф.ctx='()'""")
    for prop, relation, table, prefix, value, kind in (
        (GOODS_SOURCE, "Товары формирования", "ТоварыФормирования", "ТФ.", "Товар", ITEMS),
        (MONTH_SOURCE, "Месяцы формирования", "МесяцыФормирования", "МФ.", "Месяц", MONTHS),
    ):
        record(m, relation, prefix, {"Формирование": FORMS, value: kind})
        m.put(relation, "Таблица", table, "У1")
        projection(m, prop, relation, prefix + "Формирование", prefix + value)


def add_period(m, start, end):
    """Общий календарь хранит полные месяцы. У разных формирований свои границы."""
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    require(date.min < first <= last, "Неверные границы периода")
    period = f"Период {first} — {last}"
    if m.fits(period, PERIODS):
        return period
    m.register(period, PERIODS)
    for prop, day in (("Первый день", first), ("Последний день", last)):
        calendar_day(m, day.isoformat())
        m.put(period, prop, day.isoformat())
    calendar_day(m, (first - timedelta(days=1)).isoformat())

    day = first.replace(day=1)
    while True:
        month = day.isoformat()[:7]
        stop = day.replace(day=monthrange(day.year, day.month)[1])
        if not m.fits(month, MONTHS):
            m.register(month, MONTHS)
            m.put(month, "Год месяца", day.year)
            m.put(month, "Квартал месяца", (day.month - 1) // 3 + 1)
            for prop, bound in (("Начальная граница", day - timedelta(days=1)), ("Конечная граница", stop)):
                calendar_day(m, bound.isoformat())
                m.put(month, prop, bound.isoformat())
        if stop >= last:
            return period
        day = stop + timedelta(days=1)


def create_formation(m, ref, report, store, products, start, end):
    """Записываем параметры один раз. Повтор товара в отборе не меняет ключ расчёта."""
    require(ref and not m.rows("SELECT 1 FROM ref WHERE id=?", ref), f"Проверьте ссылку «{ref}»")
    require(m.fits(report, "Отчёты") and m.read(report, "Категория расчёта"),
            f"Нет описания расчёта у «{report}»")
    require(m.fits(store, "Склады"), f"Неизвестный склад «{store}»")
    chosen = tuple(dict.fromkeys(products))
    require(chosen, "Не выбрано ни одного товара")
    with m.change():
        m.register(ref, FORMS)
        m.put(ref, "Отчёт", report)
        m.put(ref, STORE_SOURCE, store)
        m.put(ref, "Период", add_period(m, start, end))
        for item in chosen:
            require(m.fits(item, ITEMS), f"Недопустимый товар или фасовка «{item}»")
            m.put(ref, "Товар выбран", 1, item)
    return ref


def period_dates(m, ref):
    period = m.read(ref, "Период")
    require(period, f"Не задан период формирования «{ref}»")
    first, last = (m.read(period, p) for p in ("Первый день", "Последний день"))
    require(first and last and first <= last, f"Неверные даты у «{period}»")
    return date.fromisoformat(first), date.fromisoformat(last)


def values(m, ref, prop):
    """Различаем обычное свойство и проекцию по принадлежности к категории МКС."""
    if m.fits(prop, "Проекции"):
        result = project(m, prop, ref)
    else:
        value = m.read(ref, prop)
        result = [] if value is None else [value]
    require(result, f"Пустой источник «{prop}» у формирования «{ref}»")
    return result
