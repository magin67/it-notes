"""Пакет цен. Как выбрать обращения, у которых уже есть все входные данные."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Общие" / "МКС"))


def main():
    from self_description import Model
    from storage import add_storage
    from projections import add_projections, record
    from property_calls import add_calls, bind, plan

    sources = {"Запуски": "js", "Текущие": "s", "Завершены": "j",
               "Входы": "ja", "Известны": "ja", "Источники": "jabrt",
               "Ответы": "brtv", "ВПути": "brt"}
    graph = """
    Живые         Соединить Запуски    Текущие
    Кандидаты     Оставить  Живые      j
    Активны       Вычесть   Кандидаты  Завершены
    Требуются     Соединить Активны    Входы
    Ждут          Вычесть   Требуются  Известны
    Связи         Соединить Ждут       Источники
    Получены      Соединить Связи      Ответы
    Доставка      Оставить  Получены   jav
    Заполнены     Оставить  Доставка   ja
    НеХватает     Вычесть   Ждут       Заполнены
    Остановлены   Оставить  НеХватает  j
    Готовы        Вычесть   Активны    Остановлены
    КПолучению    Соединить НеХватает  Связи
    Нужны         Оставить  КПолучению brt
    Пакет         Вычесть   Нужны      ВПути
    Назначены     Оставить  КПолучению ja
    БезИсточника  Вычесть   НеХватает  Назначены
    """
    m = Model()
    add_storage(m)
    add_projections(m)
    add_calls(m)
    steps = [line.split() for line in graph.splitlines() if line.strip()]
    rel = "Отношения"
    inputs = dict.fromkeys(sources, rel)
    inputs.update({x: "Строки" for _, op, _, x in steps if op == "Оставить"})
    fields = {**inputs, **{d: rel for d, *_ in steps}}
    with m.change():
        m.category(rel)
        for op in ("Соединить", "Вычесть", "Оставить"):
            m.prop(op, op, rel)
            m.assign(rel, op, "Строки" if op == "Оставить" else rel)
        record(m, "Планирование", "В.", fields, inputs)
        for d, op, owner, arg in reversed(steps):
            bind(m, "В." + d, op, "В." + owner, {None: "В." + arg})
    program = plan(m, "Планирование")

    # Три операции в SQL

    def translate(program):
        tables = {"В." + name: (name, cols) for name, cols in sources.items()}
        clauses = []
        for i, (dest, call) in enumerate(program.calls.items()):
            left, cols = tables[call.owner]
            arg = call.context[None]
            if call.prop == "Оставить":
                keep = arg[2:]
                assert set(keep) <= set(cols)
                cols = keep
                sql = f"SELECT DISTINCT {','.join(cols)} FROM {left}"
            else:
                right, other = tables[arg]
                sql = f"SELECT * FROM {left}"
                if call.prop == "Соединить":
                    sql += f" NATURAL JOIN {right}"
                    cols += "".join(c for c in other if c not in cols)
                else:
                    assert call.prop == "Вычесть" and cols == other
                    sql += f" EXCEPT SELECT * FROM {right}"
            name = f"t{i}"
            clauses.append(f"{name}({','.join(cols)}) AS ({sql})")
            tables[dest] = name, cols
        return "WITH " + ",\n".join(clauses), tables

    prefix, tables = translate(program)
    db = m.db

    def result(name):
        table, _ = tables["В." + name]
        return set(db.execute(f"{prefix} SELECT * FROM {table}"))

    def put(name, *rows):
        marks = ",".join("?" * len(sources[name]))
        db.executemany(f"INSERT INTO {name} VALUES ({marks})", rows)

    keys = {"Запуски": "j", "Источники": "ja", "Ответы": "brt"}
    for name, cols in sources.items():
        fields = ", ".join(c + " NOT NULL" for c in cols)
        key = ",".join(keys.get(name, cols))
        db.execute(f"CREATE TABLE {name} ({fields}, PRIMARY KEY ({key}))")

    # Сначала пришла цена стола

    put("Текущие", ("Ф1.7.1",))
    for j, item in enumerate(("Стол", "Стол", "Стул"), 1):
        put("Запуски", (j, "Ф1.7.1"))
        put("Входы", (j, "Строка"), (j, "Цена договора"))
        put("Известны", (j, "Строка"))
        put("Источники", (j, "Цена договора", "С1", "Р4", item))

    desk = ("С1", "Р4", "Стол")
    chair = ("С1", "Р4", "Стул")
    assert result("Пакет") == {desk, chair}
    assert not result("Готовы")
    put("ВПути", desk, chair)
    assert not result("Пакет") and not result("Готовы")

    def receive(key, value):
        db.execute("DELETE FROM ВПути WHERE b=? AND r=? AND t=?", key)
        put("Ответы", (*key, value))

    receive(desk, 120)
    assert result("Доставка") == {(1, "Цена договора", 120), (2, "Цена договора", 120)}
    assert result("Готовы") == {(1,), (2,)}
    assert not result("Пакет")
    put("Завершены", (1,), (2,))
    receive(chair, 45)
    assert result("Готовы") == {(3,)}
    put("Завершены", (3,))
    assert not result("Готовы") and not result("НеХватает")
    print("Проверены", len(program.calls), "обращений")


if __name__ == "__main__":
    main()
