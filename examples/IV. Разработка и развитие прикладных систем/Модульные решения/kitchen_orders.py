"""Опыт 62. Запуск — python kitchen_orders.py. Одна база SQLite в памяти.

Справочник, меню, назначения и документы кухни записаны свойствами МКС.
Один день — один обед. Все порции одного блюда в этот день взаимозаменяемы.
"""

from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass

import _module_paths
from command_plans import boarding_house
from lunch import BORIS, DAYS, INCLUDED, PEOPLE, RULES, TODAY, recipients
from self_description import require
from shared_people import FOOD, MODULES, PERSONS, owners, save_edition
from split_name import V4, VERIFIED, upgrade
from storage import members


MEDICINE, V5, V6 = "Медицина", "Р5", "Р6"
DISHES, MENUS = "Блюда", "Варианты обеда"
SOUP, CUTLET, BAKE = "Суп", "Котлета", "Запеканка"
FIRST, SECOND = "Обед 1", "Обед 2"
PORTIONS, DEFAULT, CHOICE = "Порций в обеде", "Обычный обед", "Свойство выбора обеда"

SHEETS, BATCHES = "Задания кухне", "Приготовления"
WHEN, NUMBER = "День задания", "Номер задания"
REPLACES, BASE, SIGN = "Взамен задания", "К принятому заданию", "Кто принял"
MENU, NEED = "Обед по заданию", "Потребность на момент расчёта"
ACCEPTED, READY = "Принято к моменту расчёта", "Готово к моменту расчёта"
CHANGE, EXTRA = "Изменить количество", "Излишек при расчёте"
WORK, MADE = "По какому заданию", "Приготовлено порций"

DIETS, ORDERS = "Рационы", "Назначения рационов"
A, B = "Рацион А", "Рацион Б"
ACTIVE, PATIENT, DATE = "Назначение на обед", "Кому назначено", "День назначения"
DIET, PRIOR = "Назначенный рацион", "Прежнее назначение"
MATCH, BY_DIET, REASON = "Обед для рациона", "Обед по назначению", "Основание выбора обеда"


def properties(m, category, fields):
    for prop, domain, *ctx in fields:
        m.prop(prop, prop, domain)
        m.assign(category, prop, *ctx)
    return [p for p, *_ in fields]


def add_kitchen(m):
    """Р5. «Питание» умеет работать без назначений."""
    with m.change():
        items = [DISHES, MENUS, SHEETS, BATCHES]
        for c in items:
            m.category(c)
        items += properties(m, MENUS, [(PORTIONS, "Целые", DISHES)])
        items += properties(m, RULES, [(DEFAULT, MENUS), (CHOICE, "Свойства")])
        items += properties(m, SHEETS, [
            (WHEN, DAYS), (NUMBER, "Целые"), (REPLACES, SHEETS), (BASE, SHEETS),
            (SIGN, "Строки"), (MENU, MENUS, PEOPLE),
            *((p, "Целые", DISHES) for p in (NEED, ACCEPTED, READY, CHANGE, EXTRA))])
        items += properties(m, BATCHES, [(WORK, SHEETS), (MADE, "Целые", DISHES)])
        save_edition(m, V5, V4, dict.fromkeys(items, FOOD),
                     "Разработчик питания", "2026-06-10 10:00")
        for dish in (SOUP, CUTLET, BAKE):
            m.register(dish, DISHES)
        for menu, main in ((FIRST, CUTLET), (SECOND, BAKE)):
            m.register(menu, MENUS)
            m.put(menu, PORTIONS, 1, SOUP)
            m.put(menu, PORTIONS, 1, main)
        m.put(INCLUDED, DEFAULT, FIRST)


def attach_medicine(m):
    """Р6. Описания «Медицины» ссылаются на людей и дни. Кухни здесь нет."""
    with m.change():
        require(owners(m, V5).get(PEOPLE) == PERSONS, "Нужен общий справочник")
        m.register(MEDICINE, MODULES)
        items = [DIETS, ORDERS]
        for c in items:
            m.category(c)
        items += properties(m, PEOPLE, [(ACTIVE, ORDERS, DAYS)])
        items += properties(m, ORDERS, [(PATIENT, PEOPLE), (DATE, DAYS), (DIET, DIETS),
                                       (PRIOR, ORDERS)])
        save_edition(m, V6, V5, dict.fromkeys(items, MEDICINE),
                     "Разработчик медицины", "2026-06-12 09:00")
        for diet in (A, B):
            m.register(diet, DIETS)


def connect(m):
    """Местное дополнение пансионата. Оно знает оба словаря."""
    with m.change():
        require(m.fits(DIETS, "Категории") and m.fits(MENUS, "Категории"),
                "Нужны рационы и варианты обеда")
        properties(m, DIETS, [(MATCH, MENUS)])
        properties(m, PEOPLE, [(BY_DIET, MENUS, DAYS)])
        properties(m, SHEETS, [(REASON, ORDERS, PEOPLE)])
        m.put(A, MATCH, FIRST)
        m.put(B, MATCH, SECOND)
        m.put(INCLUDED, CHOICE, BY_DIET)


@contextmanager
def sanatorium():
    with boarding_house() as m:
        upgrade(m, VERIFIED)
        add_kitchen(m)
        attach_medicine(m)
        connect(m)
        yield m


def prescribe(m, person, day, diet):
    """Врач меняет назначение. Сохраняем связь с прежним документом."""
    with transaction(m):
        previous = m.read(person, ACTIVE, day)
        ref = f"НЗ{len(members(m, ORDERS)) + 1}"
        m.register(ref, ORDERS)
        m.put(ref, PATIENT, person)
        m.put(ref, DATE, day)
        m.put(ref, DIET, diet)
        if previous:
            m.put(ref, PRIOR, previous)
            m.db.execute("UPDATE fact SET v=? WHERE x=? AND p=? AND ctx=?",
                         (ref, person, ACTIVE, day))
        else:
            m.put(person, ACTIVE, ref, day)
        return ref


def select_menu(m, person, day, rule):
    method = m.read(rule, CHOICE)
    if method:
        require(method == BY_DIET, f"Нет способа для «{method}»")
        m.check_context(person, method, day)
        ref = m.read(person, ACTIVE, day)
        if ref:
            diet = m.read(ref, DIET)
            menu = m.read(diet, MATCH)
            require(menu, f"Не указан обед для «{diet}»")
            return menu, ref
    menu = m.read(rule, DEFAULT)
    require(menu, "Не указан обычный обед")
    return menu, None


def values(m, doc, prop):
    return dict(m.rows("SELECT ctx, v FROM fact WHERE x=? AND p=?", doc, prop))


def demand(m, day):
    """Для каждого обедающего ровно один вариант. Сохраняем основание выбора."""
    menus, reasons, need = {}, {}, Counter()
    for x in recipients(m, day, INCLUDED):
        menu, reason = select_menu(m, x, day, INCLUDED)
        menus[x] = menu
        if reason:
            reasons[x] = reason
        dishes = values(m, menu, PORTIONS)
        require(dishes and min(dishes.values()) > 0, f"Проверьте состав «{menu}»")
        need.update(dishes)
    return menus, reasons, need


def sheets(m, day):
    return [x for (x,) in m.rows("""
        SELECT d.x FROM fact d JOIN fact n ON n.x = d.x
        WHERE d.p = ? AND d.v = ? AND n.p = ? ORDER BY n.v
    """, WHEN, day, NUMBER)]


def totals(m, day):
    """Только принятые изменения. Готовые порции сохраняются и после поправок."""
    accepted, ready = Counter(), Counter()
    signed = [s for s in sheets(m, day) if m.read(s, SIGN)]
    for s in signed:
        accepted.update(values(m, s, CHANGE))
    for batch in members(m, BATCHES):
        if m.read(batch, WORK) in signed:
            ready.update(values(m, batch, MADE))
    return accepted, ready


@dataclass(frozen=True)
class Line:
    need: int
    accepted: int
    ready: int

    @property
    def change(self):
        unfinished = self.accepted - self.ready
        require(unfinished >= 0, "Приготовили сверх принятого задания")
        return max(0, self.need - self.ready) - unfinished

    @property
    def extra(self):
        return max(0, self.ready - self.need)


@contextmanager
def transaction(m):
    require(not m.db.in_transaction, "Завершите предыдущую команду")
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        yield


def matches(m, sheet, menus, need):
    # Повторное назначение того же меню не требует нового задания.
    return (values(m, sheet, MENU) == menus
            and Counter(values(m, sheet, NEED)) == need)


def to_review(m):
    """Проверяем только дни с заданиями. Сравниваем меню каждого гостя и итоги кухни."""
    result = []
    for day in members(m, DAYS):
        history = sheets(m, day)
        if history:
            menus, _, need = demand(m, day)
            if not matches(m, history[-1], menus, need):
                result.append(history[-1])
    return result


def prepare(m, day):
    """Полная замена до принятия. Затем только разница с тем, что уже приняли."""
    with transaction(m):
        menus, reasons, need = demand(m, day)
        history = sheets(m, day)
        if history and matches(m, history[-1], menus, need):
            return history[-1]
        signed = [s for s in history if m.read(s, SIGN)]
        accepted, ready = totals(m, day)
        number = len(members(m, SHEETS)) + 1
        doc = f"ЗК{number}"
        m.register(doc, SHEETS)
        m.put(doc, WHEN, day)
        m.put(doc, NUMBER, number)
        if history and not m.read(history[-1], SIGN):
            m.put(doc, REPLACES, history[-1])
        if signed:
            m.put(doc, BASE, signed[-1])
        for x, menu in menus.items():
            m.put(doc, MENU, menu, x)
            if x in reasons:
                m.put(doc, REASON, reasons[x], x)
        for dish in members(m, DISHES):
            line = Line(need[dish], accepted[dish], ready[dish])
            m.put(doc, NEED, line.need, dish)
            m.put(doc, ACCEPTED, line.accepted, dish)
            m.put(doc, READY, line.ready, dish)
            if line.change:
                m.put(doc, CHANGE, line.change, dish)
            if line.extra:
                m.put(doc, EXTRA, line.extra, dish)
        return doc


def check_current(m, doc):
    day = m.read(doc, WHEN)
    require(sheets(m, day)[-1] == doc, "Появилось более новое задание")
    menus, _, need = demand(m, day)
    require(matches(m, doc, menus, need), "Обеды изменились. Пересчитайте задание")
    return day


def accept(m, doc):
    with transaction(m):
        if m.read(doc, SIGN):
            return False
        day = check_current(m, doc)
        accepted, ready = totals(m, day)
        require(Counter(values(m, doc, ACCEPTED)) == accepted
                and Counter(values(m, doc, READY)) == ready,
                "Исполнение изменилось. Пересчитайте задание")
        m.put(doc, SIGN, "Кухня")
        after, _ = totals(m, day)
        for dish in members(m, DISHES):
            require(after[dish] == max(m.read(doc, NEED, dish), ready[dish]),
                    "После принятия количество не сходится")
        return True


def cook(m, doc, dish, count):
    """Одна команда целиком готовит партию. Позднюю регистрацию здесь не моделируем."""
    with transaction(m):
        require(m.read(doc, SIGN), "Кухня ещё не приняла задание")
        day = check_current(m, doc)
        accepted, ready = totals(m, day)
        require(type(count) is int and 0 < count <= accepted[dish] - ready[dish],
                "Количество должно быть положительным и не превышать остаток задания")
        batch = f"ГП{len(members(m, BATCHES)) + 1}"
        m.register(batch, BATCHES)
        m.put(batch, WORK, doc)
        m.put(batch, MADE, count, dish)
        return batch


def scenario(m, cooked):
    prescribe(m, BORIS, TODAY, A)
    first = prepare(m, TODAY)
    if cooked is not None:
        accept(m, first)
        if cooked:
            cook(m, first, CUTLET, cooked)
    prescribe(m, BORIS, TODAY, B)
    require(to_review(m) == [first], "Не обнаружено изменение обеда")
    second = prepare(m, TODAY)
    return first, second


def show(data):
    return ", ".join(f"{k} {data[k]:+d}" for k in (SOUP, CUTLET, BAKE) if data.get(k)) or "нет"


def main():
    for cooked in (None, 0, 2, 3):
        with sanatorium() as m:
            first, second = scenario(m, cooked)
            print("Не приняли" if cooked is None else f"Приняли. Готово котлет — {cooked}")
            print(" ", first, show(values(m, first, CHANGE)))
            relation = "поправка к" if m.read(second, BASE) else "взамен"
            print(" ", second, relation, first, "·", show(values(m, second, CHANGE)))
            print("  Излишек —", show(values(m, second, EXTRA)))
            accept(m, second)
            accepted, ready = totals(m, TODAY)
            print("  Осталось приготовить —", show(accepted - ready))


if __name__ == "__main__":
    main()
