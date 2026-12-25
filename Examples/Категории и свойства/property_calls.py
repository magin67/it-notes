"""Опыт 24. Описания обращений, привязка аргументов и порядок вычислений.

Категории и свойства — из опыта 19, ключи — из 20, роли — из 21.
Пример запуска в stock_report.py, проверки в check_property_calls.py.
"""

from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter

from projections import CONTEXT, EMPTY, OWNER, record
from self_description import require
from stock_units import layouts
from storage import describe, members


BY = "Свойство, определяющее состав контекста"
OUTPUTS = "Вычисляемые атрибуты"
VIA = "Получить по свойству"
ROLE = "Роль в обращении"
PART = "Компонент контекста"


def add_calls(m):
    """Категория «Роли атрибутов» уже задана при описании проекций."""
    with m.change():
        m.category(OUTPUTS)
        for p, domain, owners, ctx in [
            (BY, "Свойства", "Свойства", "Категории"),
            (VIA, "Свойства", OUTPUTS, EMPTY),
            (ROLE, "Роли атрибутов", "Атрибуты", OUTPUTS),
            (PART, "Атрибуты", "Атрибуты", OUTPUTS),
        ]:
            m.prop(p, p, domain)
            m.assign(owners, p, ctx)


def fixed_context(m, owners, prop):
    rows = m.rows("SELECT ctx_type FROM assignment WHERE c=? AND p=?", owners, prop)
    require(len(rows) == 1, f"Не задан постоянный состав контекста у {owners}, {prop}")
    return rows[0][0]


def components(m, ctx):
    """Для простого аргумента достаточно роли. Для записи указываем ссылки на атрибуты."""
    if ctx == EMPTY:
        return {}
    if ctx in ("Целые", "Строки") or not m.fits(ctx, "Бессылочные категории"):
        return {None: ctx}
    structure = describe(m, ctx)
    fields = {col.attribute: col.value_type for col in structure.columns}
    require(len(structure.keys) == 1 and set(structure.keys[0]) == fields.keys(),
            f"В опыте контекст {ctx} должен состоять из одного ключа")
    return fields


@dataclass(frozen=True)
class Shape:
    category: str
    prefix: str
    when: dict
    inputs: dict


def generate(m, owners, prop, owner_name, category, prefix, extra=None):
    """Условия выбора могут различаться у обращений с одинаковым составом ключа.

    У переменного контекста раскрываем конечные ветви по правилам опыта 22.
    У постоянного берём состав из назначения свойства. Отдельных таблиц не создаём.
    """
    method = m.read(prop, BY, owners)
    if method is None:
        ctx = components(m, fixed_context(m, owners, prop))
        variants = [({}, ctx)]
    else:
        require(m.attr(method, "С.Тип") == "Категории", "Состав должен указывать категорию")
        variants = []
        for x in members(m, owners):
            root = m.read(x, method)
            require(root, f"Не задан состав для {x}")
            for choices, fields in layouts(m, root):
                variants.append(({owner_name: x, **choices},
                                 {a: m.attr(a, "А.Тип") for a in sorted(fields)}))

    # Одинаковые подписи у разных атрибутов ещё не означают одинаковых ключей.
    structures = {}
    result = []
    with m.change():
        for when, fields in variants:
            key = frozenset(fields.items())
            inputs = {owner_name: owners}
            for a, domain in fields.items():
                name = m.attr(a, "А.Имя") if a else "Контекст"
                require(name not in inputs, f"Два одноимённых аргумента {name}")
                inputs[name] = domain
            if key not in structures:
                suffix = str(len(structures) + 1) if method else ""
                c = category + suffix
                code = prefix + suffix + "."
                more = {name: m.attr(p, "С.Тип") for name, p in (extra or {}).items()}
                require(not inputs.keys() & more.keys() and prop not in inputs and prop not in more,
                        "Совпали имена входных и вычисляемых атрибутов")
                record(m, c, code, {**inputs, **more, prop: m.attr(prop, "С.Тип")}, inputs)
                structures[key] = c, code
            c, code = structures[key]
            result.append(Shape(c, code, when, inputs))
    return result


def bind(m, result, prop, owner, context):
    """Один вычисляемый атрибут — одно обращение. У одного свойства их может быть несколько."""
    m.include(result, OUTPUTS)
    m.put(result, VIA, prop)
    m.put(owner, ROLE, OWNER, result)
    for part, arg in context.items():
        m.put(arg, ROLE, CONTEXT, result)
        if part is not None:
            m.put(arg, PART, part, result)


@dataclass(frozen=True)
class Call:
    prop: str
    owner: str
    context: dict


@dataclass(frozen=True)
class Plan:
    types: dict
    inputs: tuple
    calls: dict

    def run(self, m, arguments, methods):
        require(set(self.inputs) == arguments.keys(), "Неверный состав аргументов")
        row = dict(arguments)
        for a in self.inputs:
            require(m.fits(row[a], self.types[a]), f"Неверный тип аргумента {a}")
        for result, call in self.calls.items():
            ctx = {part: row[a] for part, a in call.context.items()}
            require(call.prop in methods, f"Не задано вычисление {call.prop}")
            v = methods[call.prop](row[call.owner], ctx.get(None, ctx))
            require(m.fits(v, self.types[result]), f"Неверный результат {result}")
            row[result] = v
        return row


def plan(m, category):
    """Восстанавливаем порядок вычислений по ссылкам на результаты."""
    shape = describe(m, category)
    require(not shape.referenced and len(shape.keys) == 1, "Нужна запись с одним ключом")
    inputs, = shape.keys
    types = {col.attribute: col.value_type for col in shape.columns}
    calls = {}
    for result in types:
        computed = m.fits(result, OUTPUTS)
        require(computed == (result not in inputs), f"Проверьте вычисление {result}")
        if not computed:
            continue
        prop = m.read(result, VIA)
        require(prop and m.attr(prop, "С.Тип") == types[result],
                f"Неверный тип результата {result}")
        rows = m.rows("SELECT x, v FROM fact WHERE p=? AND ctx=?", ROLE, result)
        require(all(a in types and r in (OWNER, CONTEXT) for a, r in rows),
                f"Чужой аргумент или роль у {result}")
        owners = [a for a, r in rows if r == OWNER]
        require(len(owners) == 1, f"Нужен один владелец у {result}")
        parts = dict(m.rows("SELECT x, v FROM fact WHERE p=? AND ctx=?", PART, result))
        require(parts.keys() <= {a for a, r in rows if r == CONTEXT},
                f"Лишний компонент контекста у {result}")
        owner = owners[0]
        expected = components(m, fixed_context(m, types[owner], prop))
        ctx = {}
        for a, role in rows:
            if role == CONTEXT:
                part = parts.get(a)
                require(part not in ctx, f"Повтор компонента у {result}")
                ctx[part] = a
        require({k: types[a] for k, a in ctx.items()} == expected,
                f"Неверный состав контекста у {result}")
        calls[result] = Call(prop, owner, ctx)

    deps = {r: {call.owner, *call.context.values()} & calls.keys() for r, call in calls.items()}
    try:
        order = list(TopologicalSorter(deps).static_order())
    except CycleError as exc:
        raise ValueError("Цикл вычислений: " + " → ".join(exc.args[1])) from exc
    return Plan(types, inputs, {r: calls[r] for r in order})
