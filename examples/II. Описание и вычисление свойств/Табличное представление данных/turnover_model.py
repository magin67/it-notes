"""Загрузка описания оборотной ведомости в МКС. Исполнители читают только модель.

В «Свёртках» указаны источник, показатель строки и операция (№ 27).
В «Обращениях» — свойство, владелец и пары «компонент контекста → переменная» (№ 24).
В «Ресурсах» переменным ключа назначаются способы получения итога.
Порядок полей одного уровня задаёт массив «Развороты», вложенность — порядок уровней.
"""

from datetime import timedelta
from itertools import product

import _table_paths
from projections import record
from property_calls import bind, plan, Plan
from self_description import require
from stock_report import SOURCE
from turnover_forms import (FORMS, ITEMS, MONTHS, STORE_SOURCE, GOODS_SOURCE, MONTH_SOURCE,
                            describe_forms, period_dates, values)


AS_OF, DURING = "Движения по дату", "Движения за период"
SUM, FIRST, LAST = "Сумма", "На начало периода", "На конец периода"
STATS = ("Минимум", "Максимум", "Среднее")
AXES = ("Строки", "Колонки")
CONTEXT = {AS_OF: ("Срез товара", "СТ."), DURING: ("Обороты товара", "ОТ.")}
SCALARS = {
    "Товарная категория": (ITEMS, "Строки"),
    "Год месяца": (MONTHS, "Целые"), "Квартал месяца": (MONTHS, "Целые"),
    "Начальная граница": (MONTHS, "Даты"), "Конечная граница": (MONTHS, "Даты"),
}
INDICATORS = ("Изменение количества", "Вклад в приход", "Вклад в расход", "Единица строки")


def metadata(m):
    for category, values in (
        (ITEMS, ()), (MONTHS, ()), ("Строки движений", ()), ("Группировки", ()),
        ("Операции итогов", (SUM, FIRST, LAST, *STATS)),
        ("Расположения итогов", ("До", "После", "Нет")),
    ):
        m.category(category)
        for v in values:
            m.register(v, category)
    for prop, owner, result, *ctx in (
        ("Счёт ведомости", "Отчёты", "Счета"),
        ("Категория расчёта", "Отчёты", "Категории"),
        ("Источник значений", "Атрибуты", "Свойства"),
        ("Показатель строки", "Свойства", "Свойства"),
        ("Операция свёртки", "Свойства", "Операции итогов"),
        ("Операция получения итога", "Атрибуты", "Операции итогов", "Атрибуты"),
        ("Подпись ресурса", "Атрибуты", "Строки"),
        ("Порядок вывода", "Атрибуты", "Целые", "Отчёты"),
        ("Корень группировок", "Отчёты", "Группировки", "Строки"),
        ("Родитель группировки", "Группировки", "Группировки"),
        ("Номер разворота", "Группировки", "Целые", "Атрибуты"),
        ("Расположение итога", "Группировки", "Расположения итогов"),
        ("Свёрнута", "Группировки", "Целые"),
    ):
        m.prop(prop, prop, result)
        m.assign(owner, prop, *ctx)
    m.assign("Свойства", SOURCE)
    describe_forms(m)
    for name, (owner, kind) in SCALARS.items():
        m.prop(name, name, kind)
        m.assign(owner, name)
    for name in INDICATORS:
        m.prop(name, name, "Целые")
        m.assign("Строки движений", name)
    for name, (category, prefix) in CONTEXT.items():
        fields = ("Дата",) if name == AS_OF else ("Начало", "Конец")
        record(m, category, prefix, {"Склад": "Склады", **dict.fromkeys(fields, "Даты")})
        m.prop(name, name, "Строки движений")
        m.assign(ITEMS, name, category)


def variable(name):
    return "ОВ." + name


def calculations(m, spec, report):
    for prop, (source, indicator, op) in spec["Свёртки"].items():
        require(source in CONTEXT and indicator in INDICATORS and op == SUM,
                f"Неизвестная свёртка у «{prop}»")
        if not m.fits(prop, "Свойства"):
            m.prop(prop, prop, "Целые")
        m.assign(ITEMS, prop, CONTEXT[source][0])
        m.put(prop, SOURCE, source)
        m.put(prop, "Показатель строки", indicator)
        m.put(prop, "Операция свёртки", op)

    category = spec["Категория расчёта"]
    inputs, calls = spec["Источники"], spec["Обращения"]
    require(len(inputs) == 3 and set(inputs.values()) == {STORE_SOURCE, GOODS_SOURCE, MONTH_SOURCE}
            and not inputs.keys() & calls.keys(),
            "Нужны три разных источника ключа расчёта")
    fields = {name: m.attr(source, "С.Тип") for name, source in inputs.items()}
    for name, (prop, owner, ctx) in calls.items():
        require(prop in SCALARS or prop in spec["Свёртки"], f"Неизвестное свойство «{prop}»")
        fields[name] = m.attr(prop, "С.Тип")
    record(m, category, "ОВ.", fields, inputs)
    m.put(report, "Категория расчёта", category)
    for name, source in inputs.items():
        m.put(variable(name), "Источник значений", source)
    for name, (prop, owner, ctx) in calls.items():
        source = m.read(prop, SOURCE)
        prefix = CONTEXT[source][1] if source else ""
        require(owner in fields and all(a in fields for a in ctx.values()), f"Чужой аргумент у {name}")
        require(len(ctx) == len(set(ctx.values())), f"Повтор аргумента у {name}")
        bind(m, variable(name), prop, variable(owner),
             {prefix + k: variable(v) for k, v in ctx.items()})


def presentation(m, spec, report):
    output = spec["Вывод"]
    require(output and len(set(output)) == len(output) and set(output) <= spec["Ресурсы"].keys(),
            "Проверьте состав выводимых ресурсов")
    dimensions = {n for n, s in spec["Источники"].items() if m.fits(s, "Проекции")}
    for name, opts in spec["Ресурсы"].items():
        require(name in spec["Обращения"] and spec["Обращения"][name][0] in spec["Свёртки"],
                f"Нет свёртки у ресурса {name}")
        require(opts.keys() == dimensions | {"Подпись"}, f"Проверьте итоги у {name}")
        a = variable(name)
        m.put(a, "Подпись ресурса", opts["Подпись"])
        for dim in dimensions:
            m.put(a, "Операция получения итога", opts[dim], variable(dim))
        if name in output:
            m.put(a, "Порядок вывода", output.index(name) + 1, report)

    dimensions = set(spec["Источники"]) | {
        name for name, (prop, _, _) in spec["Обращения"].items() if prop in SCALARS}
    used = set()
    for axis in AXES:
        root = report + "." + axis
        m.register(root, "Группировки")
        m.put(report, "Корень группировок", root, axis)
        m.put(root, "Расположение итога", "После" if spec[axis]["Общий итог"] else "Нет")
        parent = root
        for i, level in enumerate(spec[axis]["Группировки"], 1):
            node = f"{root}.{i}"
            m.register(node, "Группировки")
            m.put(node, "Родитель группировки", parent)
            m.put(node, "Расположение итога", level.get("Итог", "Нет"))
            m.put(node, "Свёрнута", int(level.get("Свёрнута", False)))
            require(level["Развороты"], f"Нет разворотов в {node}")
            for number, name in enumerate(level["Развороты"], 1):
                require(name not in used and name in dimensions,
                        f"Лишний разворот по переменной {name}")
                used.add(name)
                m.put(node, "Номер разворота", number, variable(name))
            parent = node


def install(m, spec, items):
    """Один раз загружаем описание отчёта и доступный каталог, без параметров запуска."""
    report = spec["Отчёт"]
    with m.change():
        metadata(m)
        m.register(report, "Отчёты")
        m.put(report, "Счёт ведомости", spec["Счёт"])
        calculations(m, spec, report)
        presentation(m, spec, report)
        for item, group in items.items():
            if m.rows("SELECT 1 FROM ref WHERE id=?", item):
                m.include(item, ITEMS)
            else:
                m.register(item, ITEMS)
            require(group, f"Не задана категория для {item}")
            m.put(item, "Товарная категория", group)
    return report


def _resolve(m, formation):
    require(m.fits(formation, FORMS), f"Неизвестное формирование «{formation}»")
    report = m.read(formation, "Отчёт")
    require(report, f"Не задан отчёт формирования «{formation}»")
    calc = plan(m, m.read(report, "Категория расчёта"))
    inputs = {}
    for a in calc.inputs:
        prop = m.read(a, "Источник значений")
        require(prop and prop not in inputs and m.attr(prop, "С.Тип") == calc.types[a],
                f"Неверный источник значений для {a}")
        inputs[prop] = a
    fields = tuple(inputs.values())
    domains = [values(m, formation, prop) for prop in inputs]
    rows = [dict(zip(fields, combination)) for combination in product(*domains)]
    return report, calc, inputs, rows


def keys(m, formation):
    """Полные ключи расчёта по одной ссылке. Не читаем журнал и описание JSON."""
    _, _, _, rows = _resolve(m, formation)
    return rows


def prepare(m, formation):
    """План № 24 разделяем на подготовку ключей и запрос свёрток к журналу."""
    report, calc, inputs, rows = _resolve(m, formation)
    scalars, folds = {}, {}
    for a, call in calc.calls.items():
        if m.read(call.prop, SOURCE):
            folds[a] = call
        else:
            scalars[a] = call
    scalar_plan = Plan(calc.types, calc.inputs, scalars)
    methods = {p: (lambda x, ctx, p=p: m.read(x, p)) for p in SCALARS}
    # Дни отчёта включены, движение попадает между вечерними срезами (a,b].
    start, end = period_dates(m, formation)
    left, right = (start - timedelta(days=1)).isoformat(), end.isoformat()
    methods["Начальная граница"] = lambda x, ctx: max(left, m.read(x, "Начальная граница"))
    methods["Конечная граница"] = lambda x, ctx: min(right, m.read(x, "Конечная граница"))
    return report, inputs, [scalar_plan.run(m, row, methods) for row in rows], folds
