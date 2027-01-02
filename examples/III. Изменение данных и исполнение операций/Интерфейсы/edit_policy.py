"""Выбор договора, правила ввода, порядок вычислений и отложенное чтение."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Общие" / "МКС"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "I. Модель данных" / "Регистры правил"))


def contracts():
    """Какие договоры подходят «Клубу»."""
    contracts = {
        "Д1": ("Мебель", "Школа", "RUB"),
        "Д2": ("Мебель", "Клуб", "RUB"),
        "Д3": ("Мебель", "Клуб", "RUB"),
        "Д4": ("Мебель", "Клуб", "EUR"),
        "Д5": ("Фабрика", "Клуб", "RUB"),
    }
    base = {"Д1", "Д2", "Д4", "Д5"}

    def options(buyer, pool, fixed=None):
        return {d for d in pool
                if (fixed is None or d == fixed)
                and contracts[d] == ("Мебель", buyer, "RUB")}

    def buyers(pool):
        return {b for b in ("Школа", "Клуб", "Секция") if options(b, pool)}

    assert buyers({"Д1"}) == {"Школа"}
    assert buyers(base) == {"Школа", "Клуб"}
    assert options("Клуб", base) == {"Д2"}
    assert options("Клуб", base - {"Д2"}) == set()
    assert options("Клуб", base | {"Д3"}) == {"Д2", "Д3"}
    assert options("Клуб", base, fixed="Д1") == set()
    assert options("Клуб", base | {"Д3"}, fixed="Д3") == {"Д3"}


def policies():
    """Двенадцать решений до и после изменения правил."""
    from itertools import product
    from check_rules import maximal

    counts = ("Нет", "Одно", "Несколько")
    origins = ("Расчёт", "Вручную")
    channels = ("Диалог", "Загрузка")
    actions = ("Отказ", "Подставить", "Выбор", "Подтверждение")

    def prepare(axes, rows):
        domain = set(product(*axes))
        areas = [{p for p in domain if all(s == "*" or s == x
                  for s, x in zip(row[:-1], p, strict=True))} for row in rows]
        def ask(*point):
            best = maximal(areas, point)
            answers = {rows[i][-1] for i in best}
            if len(answers) != 1:
                raise ValueError(point, sorted(best))
            return answers.pop()
        return ask

    need = prepare((counts, origins), [
        ("*", "*", "Отказ"),
        ("Одно", "*", "Подставить"),
        ("Несколько", "*", "Выбор"),
        ("Одно", "Вручную", "Подтверждение"),
    ])
    routes = [("*", "*", "Отказ")] + [(a, "Диалог", a) for a in actions[1:]]

    def audit(rows):
        execute = prepare((actions, channels), rows)
        return {(n, h, c): execute(need(n, h), c)
                for n, h, c in product(counts, origins, channels)}

    before = audit(routes)
    after = audit(routes + [("Подставить", "Загрузка", "Подставить")])
    assert len(before) == len(after) == 12
    changed = [p for p in before if before[p] != after[p]]
    assert changed == [("Одно", "Расчёт", "Загрузка")]
    for p in changed:
        print(p, before[p], "→", after[p])


def calls():
    """Порядок шести обращений."""
    from self_description import Model
    from storage import add_storage
    from projections import add_projections, record
    from property_calls import add_calls, bind, plan

    m = Model()
    add_storage(m)
    add_projections(m)
    add_calls(m)
    inputs = {"Правка": "Правки", "Канал": "Каналы", "История": "Источники"}
    # Результат, его тип, свойство, владелец, контекст.
    rows = [
        ("Ответ", "Действия", "Исполнить", "Требование", "Канал"),
        ("Требование", "Действия", "Запросить", "Число", "История"),
        ("Число", "Классы", "Классифицировать", "Набор", None),
        ("Набор", "Наборы", "Подобрать", "Правка", "Допуск"),
        ("Допуск", "Допуски", "Допустить", "Правка", "Проверка"),
        ("Проверка", "Проверки", "Проверить", "Правка", None),
    ]
    types = inputs | {name: t for name, t, *_ in rows}
    with m.change():
        for t in sorted(set(types.values())):
            m.category(t)
        record(m, "Обработка", "А.", types, inputs)
        for name, t, prop, owner, ctx in rows:
            m.prop(prop, prop, t)
            m.assign(types[owner], prop, types[ctx] if ctx else "Пустой контекст")
        for name, t, prop, owner, ctx in rows:
            args = {None: "А." + ctx} if ctx else {}
            bind(m, "А." + name, prop, "А." + owner, args)

    order = [x.removeprefix("А.") for x in plan(m, "Обработка").calls]
    assert order == ["Проверка", "Допуск", "Набор", "Число", "Требование", "Ответ"]
    print(order)
    m.db.close()


def short_circuit():
    """Когда можно не читать допуск."""
    from itertools import product

    answers = {
        (True, True): "Принять пару",
        (True, False): "Принять пару",
        (False, True): "Восстановить",
        (False, False): "Вернуть конфликт",
    }

    def choose(ok, read_free):
        possible = {answers[ok, f] for f in (True, False)}
        if len(possible) == 1:
            return possible.pop()
        return answers[ok, read_free()]

    def unavailable():
        raise AssertionError("Допуск запрошен зря")

    assert choose(True, unavailable) == "Принять пару"
    for ok, free in product((False, True), repeat=2):
        assert choose(ok, lambda: free) == answers[ok, free]


if __name__ == "__main__":
    contracts()
    policies()
    calls()
    short_circuit()
