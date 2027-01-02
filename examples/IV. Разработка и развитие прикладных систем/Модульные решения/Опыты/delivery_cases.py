"""Состав модуля «Лица» и сборка четырёх решений."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def boundary():
    """Две пробы на одной базе."""
    from lunch import PEOPLE, BORIS, TODAY
    from shared_people import cafe, V1, V2, FULL_NAME, TABLE_NO, PERSONS, SUPPLIER
    from module_boundary import Reading, propose, apply, report

    with cafe() as m:
        first = propose(m, V1, PEOPLE, PERSONS)
        request = Reading(FULL_NAME, "Строки")
        second = propose(m, V1, PEOPLE, PERSONS, [request])
        print("Первая проба", sorted(first.moved))
        print("Добавилось", sorted(second.moved - first.moved))
        print("Осталось", sorted(second.kept))
        report(second.deps)
        apply(m, second, V2)
        print("Кто поставляет ФИО", m.read(FULL_NAME, SUPPLIER, V1),
              m.read(FULL_NAME, SUPPLIER, V2))
        print("Стол Бориса", m.read(BORIS, TABLE_NO, TODAY))


def select_modules():
    """Что меняет один ответ."""
    import module_delivery as d
    from lunch import NAME, TODAY
    from kitchen_orders import demand

    with d.catalog() as source:
        answers = {d.BASIS: d.SHIFTS, d.CHOICE: d.REGULAR}
        spec = d.request(source, "До уточнения", answers)
        for p in d.plans(source, spec):
            print(p.who, p.modules)

        for answer in (d.YES, d.NO):
            spec = d.request(source, answer, answers | {d.ARRIVAL: answer})
            with d.build(source, spec) as (p, m):
                d.sample(m)
                meals, _, _ = demand(m, TODAY)
                print(p.who, [m.attr(x, NAME) for x in meals])


if __name__ == "__main__":
    boundary()
    select_modules()
