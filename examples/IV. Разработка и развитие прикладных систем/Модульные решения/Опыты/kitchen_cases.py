"""Анкета гостя, выдача талона и задание кухне."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def guest_name():
    """Что изменила последняя анкета."""
    from lunch import BORIS, TODAY
    from shared_people import FULL_NAME
    from split_name import (STATUS, FAMILY, VERIFIED, client, upgrade, ticket,
                            import_name, revision, set_parts, by_family)

    with client() as m:
        upgrade(m, VERIFIED)
        seen = revision(m, BORIS)
        text = m.read(BORIS, FULL_NAME)
        print(ticket(m, BORIS, TODAY), m.read(BORIS, STATUS))
        import_name(m, BORIS, "Белов Б. И.")
        import_name(m, BORIS, text)
        print(ticket(m, BORIS, TODAY), m.read(BORIS, STATUS))
        print("Совпала строка", text == m.read(BORIS, FULL_NAME))
        print("Совпала запись", seen == revision(m, BORIS))
        try:
            set_parts(m, BORIS, seen, *VERIFIED[BORIS])
        except ValueError as error:
            print(error)
        print("Фамилия", m.read(BORIS, FAMILY))
        print("Надо уточнить", by_family(m)[1])


def ticket_plan():
    """Что поменялось в бланке."""
    from command_plans import (boarding_house, graph, affected, plan, run, select_field,
                               describe_command, ISSUE, CODE, DAY, PERSON)
    from lunch import BORIS, TOMORROW
    from split_name import ISSUED, V4, VERIFIED, upgrade

    def show(g):
        print(sorted({cmd for cmd, access in affected(g)}))

    with boarding_house() as m:
        show(graph(m))
        with m.change():
            describe_command(m, "Показать надпись", "Надпись")
        g = graph(m)
        show(g)
        old = plan(g, ISSUE, V4)
        upgrade(m, VERIFIED)
        select_field(m, CODE)
        show(graph(m))
        args = {PERSON: BORIS, DAY: TOMORROW}
        try:
            print("По прежнему плану", run(m, old, args))
        except ValueError as error:
            print(error)
        print("Что сохранено", m.read(BORIS, ISSUED, TOMORROW))
        new = plan(graph(m), ISSUE, V4)
        print("По новому плану", run(m, new, args))


def kitchen_order():
    """Куда делась лишняя котлета."""
    import kitchen_orders as k
    from lunch import BORIS, TODAY

    with k.sanatorium() as m:
        first, second = k.scenario(m, 3)
        k.accept(m, second)
        print("Излишек при расчёте ЗК2", k.values(m, second, k.EXTRA))
        k.prescribe(m, BORIS, TODAY, k.A)
        print("Пересмотреть", k.to_review(m))
        third = k.prepare(m, TODAY)
        print("К какому заданию поправка", m.read(third, k.BASE))
        print("Изменить", k.values(m, third, k.CHANGE))
        print("Излишек при расчёте ЗК3", k.values(m, third, k.EXTRA))
        k.accept(m, third)
        accepted, ready = k.totals(m, TODAY)
        print("Готово", dict(ready))
        print("Осталось приготовить", dict(accepted - ready))


if __name__ == "__main__":
    guest_name()
    ticket_plan()
    kitchen_order()
