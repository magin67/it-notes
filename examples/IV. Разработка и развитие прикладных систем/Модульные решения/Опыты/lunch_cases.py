"""Список на обед и общий справочник физических лиц."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def one_guest():
    """Как проверить оба правила на одном Борисе."""
    from lunch import (BORIS, VERA, HOTEL, KITCHEN, TODAY, BY_REQUEST, INCLUDED,
                       add_rule, installation, recipients, register)

    with installation(HOTEL, KITCHEN) as m:
        add_rule(m, BY_REQUEST, KITCHEN.prop)
        add_rule(m, INCLUDED, KITCHEN.prop, HOTEL.prop)
        register(m, HOTEL, TODAY, BORIS)
        register(m, KITCHEN, TODAY, BORIS)
        for rule in (BY_REQUEST, INCLUDED):
            print(rule, recipients(m, TODAY, rule))


def shifts():
    """Три основания для одного обеда."""
    from camp_lunch import PEOPLE_IN_EXAMPLE, S1, S2, DAILY, add_camp, add_daily, fill
    from lunch import (BORIS, TODAY, TOMORROW, KITCHEN, INCLUDED, installation,
                       add_rule, cancel, recipients)

    with installation(KITCHEN, people=PEOPLE_IN_EXAMPLE) as m:
        add_camp(m)
        fill(m)
        add_daily(m)
        add_rule(m, INCLUDED, KITCHEN.prop, DAILY)
        cancel(m, KITCHEN, TODAY, BORIS)
        for shift in (S1, S2):
            with m.db:
                m.db.execute('DELETE FROM "Состав смен" WHERE Смена=? AND Человек=?',
                             (shift, BORIS))
            print(shift, recipients(m, TODAY, INCLUDED), recipients(m, TOMORROW, INCLUDED))


def separate_hotel():
    """Что останется в отдельной гостинице."""
    from lunch import BORIS, PEOPLE, NAME, KITCHEN, HOTEL, TODAY
    from shared_people import (cafe, extract, attach_hotel, settle, assemble, V3,
                               PERSONS, LODGING, FULL_NAME, TABLE_NO)
    from storage import members

    with cafe() as m:
        extract(m)
        attach_hotel(m)
        settle(m)
        print(members(m, PEOPLE), m.read(BORIS, TABLE_NO, TODAY))
        with assemble(m, V3, PERSONS, LODGING) as hotel:
            print(members(hotel, PEOPLE))
            for prop in (FULL_NAME, TABLE_NO, HOTEL.prop, KITCHEN.prop):
                print(prop, hotel.fits(prop, "Свойства"))


def hotel_rule():
    """Кому нужна гостиница."""
    from lunch import KITCHEN, HOTEL, BY_REQUEST, INCLUDED, RULES, add_rule
    from shared_people import cafe, extract, attach_hotel, settle, assemble, V3
    from shared_people import PERSONS, FOOD, LODGING, owners
    from storage import members

    with cafe() as source:
        extract(source)
        attach_hotel(source)
        settle(source)
        catalog = owners(source, V3)
        print("Кто поставляет свойство", catalog[HOTEL.prop])
        print("Кто поставляет правило", catalog.get(INCLUDED, "В составе Р3 не указано"))
        print("В пансионате", members(source, RULES))
        for modules in ((PERSONS, FOOD), (PERSONS, FOOD, LODGING)):
            with assemble(source, V3, *modules) as new:
                print(modules, "до настройки", members(new, RULES))
                add_rule(new, BY_REQUEST, KITCHEN.prop)
                try:
                    add_rule(new, INCLUDED, KITCHEN.prop, HOTEL.prop)
                except ValueError as error:
                    print(error)
                print("После настройки", members(new, RULES))


if __name__ == "__main__":
    one_guest()
    shifts()
    separate_hotel()
    hotel_rule()
