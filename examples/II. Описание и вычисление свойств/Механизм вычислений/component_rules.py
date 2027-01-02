"""Изготовить сборку или купить. Выбор правила для расчёта потребности."""

import _calculation_paths


def main():
    from itertools import product
    import order_filters as f
    from self_description import Model
    from storage import add_storage, create_tables, members
    from projections import add_projections, record
    from property_calls import add_calls, generate

    m = Model()
    add_storage(m)
    add_projections(m)
    add_calls(m)
    P = "Потребность на единицу"
    purchase, build = "Покупные", "Сборочные единицы"
    compare, expand = "Сравнить с деталью", "Развернуть состав"
    method = "Назначенный способ"
    calls = "Расчёт потребности"

    with m.change():
        m.register("У1", "Установки")
        for c in ("Товары", purchase, build, "Правила", "Владельцы отбора", "Способы"):
            m.category(c)
        for x in ("У", "А", "Б", "К", "Винт", "Шайба"):
            m.register(x, "Товары")
        for x in ("Винт", "Шайба", "Б"):
            m.include(x, purchase)
        for x in ("У", "А", "Б", "К"):
            m.include(x, build)
        record(m, "Условия расчёта", "С.", {"Деталь": purchase, "Вариант": "Целые"})
        m.prop(P, P, "Целые")
        m.assign("Товары", P, "Условия расчёта")

    generate(m, "Товары", P, "Изделие", calls, "П")
    item, mode = "П.Изделие", "П.Вариант"
    with m.change():
        for attr in (item, mode):
            m.include(attr, "Свойства")
        for name, kind in (("Для обращений", "Категории"), (method, "Способы")):
            m.prop(name, name, kind)
            m.assign("Правила", name)
        for how in (compare, expand):
            m.register(how, "Способы")
        for rule, how in (("Р5", compare), ("Р6", expand),
                          ("Р9", compare), ("Р10", expand)):
            m.register(rule, "Правила")
            m.include(rule, "Владельцы отбора")
            m.put(rule, "Для обращений", calls)
            m.put(rule, method, how)

    f.add_filter_projection(m, "У1")
    create_tables(m, {c: c for c in ("Категории", "Свойства", "Владельцы отбора",
                                     "Виды селекторов", "Условия отбора")})
    f.replace(m, "Р5", [(1, item, f.LIST, members(m, purchase))])
    f.replace(m, "Р6", [(1, item, f.LIST, members(m, build))])
    for rule, v in (("Р9", 1), ("Р10", 2)):
        f.replace(m, rule, [(1, item, f.LIST, ["Б"]), (1, mode, f.LIST, [v])])

    # Сравнение областей четырёх правил

    domain = set(product(members(m, "Товары"), (1, 2)))

    def prepare(rules):
        areas = {}
        for r in rules:
            if m.read(r, "Для обращений") != calls:
                continue
            groups = f.read_groups(m, r)
            fields = {a for tests in groups.values() for a, kind, arg in tests}
            if not fields <= {item, mode}:
                raise ValueError("Нужно пересмотреть набор измерений")
            areas[r] = {(x, v) for x, v in domain
                        if not groups or f.matching_groups(groups, {item: x, mode: v})}
        return areas

    class ChoiceError(ValueError):
        pass

    def choose(areas, point, allowed=domain):
        if point not in allowed:
            raise ValueError("Недопустимое обращение")
        hits = {r for r in areas if point in areas[r]}
        best = {r for r in hits if not any(areas[s] < areas[r] for s in hits)}
        methods = {m.read(r, method) for r in best}
        if None in methods:
            raise ValueError("В правиле не указан способ")
        if not best:
            raise ChoiceError("Нет способа")
        if len(methods) > 1:
            raise ChoiceError("Коллизия", sorted(best))
        return methods.pop()

    basic = prepare(["Р5", "Р6"])
    full = prepare(members(m, "Правила"))
    for areas in (basic, full):
        for v in (1, 2):
            try:
                print(v, choose(areas, ("Б", v)))
            except ChoiceError as e:
                print(v, *e.args)

    # Норма запаса и минимальная партия заказа

    from functools import cache

    parts = {
        "У": {1: ("А", 2), 2: ("Б", 1)},
        "А": {1: ("К", 1), 2: ("Шайба", 1)},
        "Б": {1: ("К", 2)},
        "К": {1: ("Винт", 2)},
    }

    def by_parts(x, d, v):
        if not parts.get(x):
            raise ValueError("Нет состава у " + x)
        return sum(q * need(child, d, v) for child, q in parts[x].values())

    run = {compare: lambda x, d, v: int(x == d), expand: by_parts}

    @cache
    def need(x, d, v):
        if not m.fits(d, purchase):
            raise ValueError("Ожидалась покупная деталь")
        how = choose(full, (x, v))
        return run[how](x, d, v)

    for v in (1, 2):
        print(v, [need("У", d, v) for d in ("Винт", "Шайба", "Б")])

    # Потребность в винтах, шайбах и готовых сборках

    from collections import Counter

    def audit(areas):
        counts = Counter()
        details = len(members(m, purchase))
        for x, v in domain:
            try:
                result = choose(areas, (x, v))
            except ChoiceError as err:
                result = err.args[0]
            counts[result] += details
        print([counts[key] for key in (compare, expand, "Коллизия", "Нет способа")])

    rules = members(m, "Правила")
    audit(basic)
    audit(prepare(["Р5", "Р6", "Р9"]))
    audit(full)
    f.replace(m, "Р9", [(1, item, f.LIST, ["Б"]), (2, mode, f.LIST, [1])])
    audit(prepare(rules))
    f.replace(m, "Р9", [(1, item, f.LIST, ["Б"]), (1, mode, f.LIST, [1])])
    f.replace(m, "Р5", [(1, item, f.LIST, [])])
    audit(prepare(rules))
    f.replace(m, "Р5", [])
    audit(prepare(rules))
    m.db.close()


if __name__ == "__main__":
    main()
