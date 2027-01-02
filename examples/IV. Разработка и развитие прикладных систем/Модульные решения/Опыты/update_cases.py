"""Обновление поставок, отключение «Медицины» и выпуск «Отрядов»."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def camp_ticket():
    """Как разрешить разногласие с лагерем."""
    import module_delivery as d
    import module_update as u
    from lunch import BORIS, TODAY
    from shared_people import TABLE_NO

    with d.catalog() as source, u.client(source, d.CHILDREN) as m:
        try:
            u.update(m, [u.FOOD2])
        except ValueError as error:
            print(error, u.versions(m))

        try:
            u.update(m)
        except u.Conflict as error:
            print(error, u.current(m))
            choice = error.choice
        edition = u.update(m, keep=choice, author="Разработчик лагеря")
        print(edition, u.versions(m))
        print(m.read(TABLE_NO, u.CAPTION, "П2"), m.attr(TABLE_NO, "С.Имя"))
        print(m.read(BORIS, u.COPY, TODAY))
        print(u.local_ticket(m, BORIS, TODAY))


def prescription():
    """Два ответа за Д2."""
    import medicine_history as h
    import module_delivery as d
    import kitchen_orders as k
    from lunch import BORIS

    with h.base() as (source, m):
        h.switch(source, m, d.PRESCRIBED, h.CONNECT)
        k.prescribe(m, BORIS, h.D2, k.B)
        future = k.prescribe(m, BORIS, h.D4, k.B)
        sheet = h.serve(m, h.D2)
        try:
            h.switch(source, m, d.REGULAR, h.DISCONNECT)
        except ValueError as error:
            print(error)

        h.withdraw(m, future, "Врач отозвал назначение на Д4")
        h.switch(source, m, d.REGULAR, h.DISCONNECT, exclude=[k.MEDICINE])
        print("Пересчёт", k.demand(m, h.D2)[0][BORIS])
        print("Задание", h.history(m, sheet, BORIS))
        print("К пересмотру", h.open_reviews(m))

        h.serve(m, h.D3)
        h.switch(source, m, d.PRESCRIBED, h.RETURN)
        print("До нового назначения", k.demand(m, h.D4)[0][BORIS])
        k.prescribe(m, BORIS, h.D4, k.B)
        print("Новое задание", h.history(m, h.serve(m, h.D4), BORIS))
        print("Старое задание", h.history(m, sheet, BORIS))


def squads():
    """Как посмотреть выпуск."""
    import json
    import squads as q
    import module_update as u
    from lunch import BORIS, TODAY

    with q.camps() as (a, b):
        text = q.publish(a, q.V1, "2026-07-10 09:00")
        packet = json.loads(text)
        for section in ("items", "settings", "needs"):
            print(section, packet[section])

        q.install(b, text, "2026-07-12 10:00")
        prop = b.read(u.FORM, u.EXTRA)
        print(BORIS, a.read(BORIS, prop, TODAY))
        print(q.LENA, b.read(q.LENA, prop, TODAY))
        q.customize(b)
        print(q.ticket(b, q.LENA, TODAY))
        print(q.roster(b, "Маяк", TODAY))


if __name__ == "__main__":
    camp_ticket()
    prescription()
    squads()
