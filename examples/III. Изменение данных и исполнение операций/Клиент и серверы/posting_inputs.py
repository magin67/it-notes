"""Как найти входы проведения и отличить прежнее решение от прежних движений."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Общие" / "МКС"))


def main():
    from self_description import Model
    from storage import add_storage
    from projections import add_projections, record
    from property_calls import add_calls, bind, plan

    m = Model()
    add_storage(m)
    add_projections(m)
    add_calls(m)
    db = m.db
    inputs = ("Версия Ожидали Черновик Попытка Моя БезОтвета НетЗапрета "
              "Столы Стулья Кол1 Кол2 Кол3 Ц1 Ц2 Ц3 СтолД2 СтулД2").split()
    graph = """
    ВерсияОК    Равно      Версия     Ожидали
    ПопыткаОК   Равно      Попытка    Моя
    Расход      Сложить    Кол1       Кол2
    СтолыОК     НеМеньше   Столы      Расход
    СтульяОК    НеМеньше   Стулья     Кол3
    Ц1ОК        Равно      Ц1         СтолД2
    Ц2ОК        Равно      Ц2         СтолД2
    Ц3ОК        Равно      Ц3         СтулД2
    Подсказка   Умножить   Расход     СтолД2
    """
    steps = [line.split() for line in graph.splitlines() if line.strip()]
    changes = ["Н", "М1", "М2", "М3", "К"]
    with m.change():
        m.category("Изменения")
        for x in changes:
            m.register(x, "Изменения")
        m.prop("Вместе", "Вместе", "Целые")
        m.assign("Изменения", "Вместе", "Изменения")
        for x in changes[1:]:
            m.put("Н", "Вместе", 1, x)
        for op in ("Равно", "Сложить", "НеМеньше", "Умножить"):
            m.prop(op, op, "Целые")
            m.assign("Целые", op, "Целые")
        names = inputs + [d for d, *_ in steps]
        record(m, "Контроль", "Т.", dict.fromkeys(names, "Целые"), inputs)
        for d, op, x, y in steps:
            bind(m, "Т."+d, op, "Т."+x, {None: "Т."+y})
        m.prop("Проверить", "Проверить", "Атрибуты")
        m.assign("Изменения", "Проверить", "Строки")
        for x, attrs in {"Н": ["ВерсияОК", "Черновик", "НетЗапрета"],
                         "К": ["ПопыткаОК", "БезОтвета"],
                         "М1": ["СтолыОК"], "М2": ["СтолыОК"],
                         "М3": ["СтульяОК"]}.items():
            for attr in attrs:
                m.put(x, "Проверить", "Т."+attr, attr)
        m.prop("Записать", "Записать", "Атрибуты")
        m.assign("Изменения", "Записать")
        for i in "123":
            m.put("М"+i, "Записать", "Т.Кол"+i)

    # Два обхода

    program = plan(m, "Контроль")
    def roots():
        rows = list(db.execute("""
            WITH RECURSIVE edge(x,y) AS (
                SELECT x,ctx FROM fact WHERE p='Вместе' AND v=1
                UNION SELECT ctx,x FROM fact WHERE p='Вместе' AND v=1
            ), part(x) AS (
                VALUES ('Н') UNION SELECT y FROM part JOIN edge USING(x)
            )
            SELECT DISTINCT p,v FROM part JOIN fact USING(x) WHERE p IN ('Проверить','Записать')
        """))
        return {p: {v for kind,v in rows if kind == p}
                for p in ("Проверить","Записать")}

    def required():
        todo = list(set.union(*roots().values()))
        seen = set()
        while todo:
            x = todo.pop()
            if x in seen:
                continue
            seen.add(x)
            if x in program.calls:
                c = program.calls[x]
                todo.extend([c.owner, *c.context.values()])
        return {x[2:] for x in seen if x in program.inputs}

    advice = roots()
    base = required()
    print(sorted(base))
    with m.change():
        for i in "123":
            m.put("М"+i, "Проверить", "Т.Ц"+i+"ОК", "Цена")
    strict = roots()
    extra = required() - base
    print(sorted(extra))
    assert extra == {"Ц1", "Ц2", "Ц3", "СтолД2", "СтулД2"}

    # Откуда взять отбор движений

    methods = {"Равно": lambda x,y: int(x == y),
               "НеМеньше": lambda x,y: int(x >= y),
               "Сложить": lambda x,y: x+y, "Умножить": lambda x,y: x*y}

    def decide(targets, values):
        row = {"Т."+k: v for k,v in values.items()}
        def get(x):
            if x not in row:
                c = program.calls[x]
                row[x] = methods[c.prop](get(c.owner), get(c.context[None]))
            return row[x]
        checks = targets["Проверить"]
        if not all(get(x) for x in sorted(checks)):
            return None
        return tuple(-get(x) for x in sorted(targets["Записать"]))

    values = dict(Версия=7, Ожидали=7, Черновик=1, Попытка=1, Моя=1,
                  БезОтвета=1, НетЗапрета=1, Столы=6, Стулья=10,
                  Кол1=2, Кол2=2, Кол3=4, Ц1=100, Ц2=100, Ц3=30,
                  СтолД2=100, СтулД2=30)
    assert decide(advice, {k: values[k] for k in base}) == (-2,-2,-4)
    assert decide(strict, values) == (-2,-2,-4)
    for changes, ok in [({"Столы": 4}, True), ({"Столы": 3}, False),
                        ({"НетЗапрета": 0}, False), ({"Версия": 8}, False),
                        ({"Попытка": 2}, False), ({"СтолД2": 120}, False)]:
        assert (decide(strict, values | changes) is not None) == ok
    assert decide(advice, values | {"СтолД2": 120}) == (-2,-2,-4)
    db.close()


if __name__ == "__main__":
    main()
