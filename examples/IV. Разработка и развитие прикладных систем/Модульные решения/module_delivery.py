"""Опыт 64. Четыре решения из одного каталога. Запуск — python module_delivery.py.

Задания и способы описываем свойствами МКС. Поиск читает только описания.
Каждую выбранную поставку собираем в отдельной базе SQLite в памяти.
"""

from collections import defaultdict
from contextlib import contextmanager
from dataclasses import dataclass
from itertools import product
from pathlib import Path

import _module_paths
import camp_lunch as camp
import kitchen_orders as kitchen
from lunch import (ANNA, BORIS, VERA, NAME, DAYS, TODAY, TOMORROW, KITCHEN, HOTEL,
                   LUNCH, INCLUDED, add_rule, register)
from module_boundary import bundle, dependencies, links
from self_description import require
from shared_people import MODULES, assemble, new_person, owners, save_edition
from split_name import install_storage
from storage import members, quote


CATALOG, CAMP = "К1", "Детский лагерь"
CAFE, HOUSE, SPA, CHILDREN = "Кафе", "Пансионат", "Санаторий", "Детский лагерь"

SPECS, METHODS, GOALS = "Задания на сборку", "Способы выполнения требований", "Результаты для кухни"
GOAL, INPUT, BAN = "Требуемый результат", "Нужно свойство", "Исключить модуль"
WHO, WHAT = "Кому готовить", "Какой обед готовить"
BASIS, ARRIVAL, CHOICE = "Кто без заявки", "Обед при позднем заезде", "Как выбирать обед"
NONE, RESIDENTS, SHIFTS = "Никто", "Проживающие", "Участники смен"
YES, NO = "Включить", "Исключить"
REGULAR, PRESCRIBED = "Всем обычный", "Учитывать назначение"

# Для каждого вопроса известны результат и допустимые ответы.
QUESTIONS = {
    BASIS: (WHO, (NONE, RESIDENTS, SHIFTS)),
    ARRIVAL: (WHO, (YES, NO)),
    CHOICE: (WHAT, (REGULAR, PRESCRIBED)),
}

# Здесь заказчик не называет ни одного поставщика.
EXAMPLES = {
    CAFE: {BASIS: NONE, CHOICE: REGULAR},
    HOUSE: {BASIS: RESIDENTS, CHOICE: REGULAR},
    SPA: {BASIS: RESIDENTS, CHOICE: PRESCRIBED},
    CHILDREN: {BASIS: SHIFTS, ARRIVAL: NO, CHOICE: REGULAR},
}

REQUESTS, STAYS = "Только заявки", "Заявки и проживание"
ALL_DAYS, MEAL_DAYS = "Заявки и календарь смен", "Заявки и календарь обедов"
USUAL, DIET = "По обычному меню", "По назначенному рациону"


def describe(m):
    """Способы ссылаются на нужные им свойства. Поставщиков найдём при сборке."""
    for c in (SPECS, METHODS, GOALS):
        m.category(c)
    for g in (WHO, WHAT):
        m.register(g, GOALS)
    kitchen.properties(m, METHODS, [(GOAL, GOALS), (INPUT, "Целые", "Свойства")])
    m.assign("Свойства", GOAL)
    kitchen.properties(m, SPECS, [(BAN, "Целые", MODULES)])
    for question, (goal, answers) in QUESTIONS.items():
        domain = "Ответы. " + question
        m.category(domain)
        for value in answers:
            m.register(value, domain)
        m.prop(question, question, domain)
        m.assign(METHODS, question)
        m.assign(SPECS, question)
        m.put(question, GOAL, goal)

    def offer(method, goal, answers, inputs):
        m.register(method, METHODS)
        m.put(method, GOAL, goal)
        for question, value in answers.items():
            require(m.read(question, GOAL) == goal, f"Чужое условие у «{method}»")
            m.put(method, question, value)
        for prop in inputs:
            m.put(method, INPUT, 1, prop)

    base = (LUNCH, KITCHEN.prop)
    offer(REQUESTS, WHO, {BASIS: NONE}, base)
    offer(STAYS, WHO, {BASIS: RESIDENTS}, (*base, HOTEL.prop))
    for method, include in ((ALL_DAYS, YES), (MEAL_DAYS, NO)):
        offer(method, WHO, {BASIS: SHIFTS, ARRIVAL: include},
              (*base, camp.SHIFT_DAYS, camp.PARTICIPANTS))
    menu = (kitchen.DEFAULT, kitchen.CHOICE, kitchen.PORTIONS)
    offer(USUAL, WHAT, {CHOICE: REGULAR}, menu)
    offer(DIET, WHAT, {CHOICE: PRESCRIBED}, (*menu, kitchen.ACTIVE, kitchen.DIET))


@contextmanager
def catalog():
    """В К1 к четырём модулям Р6 добавлены исходные описания лагеря из № 57."""
    def definitions():
        return {x for x, c in m.rows("SELECT id, issuer FROM ref")
                if c in ("Категории", "Атрибуты", "Свойства")}

    with kitchen.sanatorium() as m:
        previous = definitions()
        camp.add_camp(m)
        with m.change():
            m.register(CAMP, MODULES)
            save_edition(m, CATALOG, kitchen.V6, dict.fromkeys(definitions() - previous, CAMP),
                         "Разработчик лагеря", "2026-07-01 10:00")
            describe(m)
        yield m


def request(m, name, answers, exclude=()):
    name = "Задание. " + name
    with m.change():
        m.register(name, SPECS)
        for question, value in answers.items():
            require(question in QUESTIONS, f"Неизвестное условие «{question}»")
            m.put(name, question, value)
        for module in exclude:
            m.put(name, BAN, 1, module)
        return name


@dataclass(frozen=True)
class Plan:
    who: str
    what: str
    modules: tuple
    # Для объяснения оставляем все прямые обращения и связи их поставщиков.
    inputs: tuple
    edges: tuple


def plans(m, spec):
    """Составляем все допустимые пары. Совпадение модулей не объединяет планы."""
    require(m.fits(spec, SPECS), "Нет задания на сборку")
    sql = Path(__file__).with_suffix(".sql").read_text(encoding="utf8")
    candidates = defaultdict(list)
    for goal, method, prop, module in m.rows(sql, spec, CATALOG):
        candidates[goal, method].append((method, prop, module))
    excluded = {x for x, v in kitchen.values(m, spec, BAN).items() if v == 1}
    deps = dependencies(owners(m, CATALOG), links(m))
    valid, reasons = defaultdict(list), defaultdict(list)
    for (goal, method), entries in candidates.items():
        for _, prop, module in entries:
            if prop is None:
                reasons[goal].append(f"У «{method}» не указаны входы")
                break
            if not module:
                reasons[goal].append(f"«{method}» — нет поставщика для «{prop}»")
                break
            blocked = excluded.intersection(bundle(module, deps))
            if blocked:
                reasons[goal].append(f"«{method}» → «{prop}» → «{module}», "
                                     f"исключён модуль «{min(blocked)}»")
                break
        else:
            valid[goal].append(method)

    for goal in (WHO, WHAT):
        if valid[goal]:
            continue
        conditions = [f"{q} — {m.read(spec, q)}" for q, (g, _) in QUESTIONS.items()
                      if g == goal and m.read(spec, q) is not None]
        why = ". ".join(reasons[goal] or conditions)
        raise ValueError(f"Нет способа «{goal}». {why}")

    result = []
    for who, what in product(valid[WHO], valid[WHAT]):
        inputs = candidates[WHO, who] + candidates[WHAT, what]
        modules = {x for _, _, module in inputs for x in bundle(module, deps)}
        edges = [(a, e.source, e.target, b) for (a, b), paths in deps.items()
                 if a in modules for e in paths]
        result.append(Plan(who, what, tuple(sorted(modules)), tuple(inputs), tuple(sorted(edges))))
    return result


def choose(m, spec):
    options = plans(m, spec)
    if len(options) != 1:
        variants = " или ".join(f"«{p.who}» + «{p.what}»" for p in options)
        raise ValueError(f"Уточните требования. Подходят {variants}")
    return options[0]


def configure(source, m, plan):
    """Включаем только выбранные дополнения. Имена заказчиков здесь неизвестны."""
    with m.change():
        install_storage(m.db)  # Способ хранения ФИО из № 60.
        for c in (kitchen.DISHES, kitchen.MENUS, kitchen.DIETS):
            if m.fits(c, "Категории"):
                for x in members(source, c):
                    m.register(x, c)
        for menu in members(m, kitchen.MENUS):
            for dish, count in kitchen.values(source, menu, kitchen.PORTIONS).items():
                m.put(menu, kitchen.PORTIONS, count, dish)

    sources = [KITCHEN.prop]
    if plan.who == STAYS:
        sources.append(HOTEL.prop)
    elif plan.who in (ALL_DAYS, MEAL_DAYS):
        if plan.who == MEAL_DAYS:
            camp.add_meal_calendar(m)
        camp.add_daily(m, first=camp.AT_LUNCH if plan.who == MEAL_DAYS else camp.ON_DAY)
        sources.append(camp.DAILY)
    else:
        require(plan.who == REQUESTS, "Неизвестный способ получения списка")
    # Функция demand из № 62 обращается к одному правилу по ссылке INCLUDED.
    add_rule(m, INCLUDED, *sources)
    with m.change():
        m.put(INCLUDED, kitchen.DEFAULT, kitchen.FIRST)
    if plan.what == DIET:
        kitchen.connect(m)
    else:
        require(plan.what == USUAL, "Неизвестный способ выбора обеда")


@contextmanager
def build(source, spec):
    """До однозначного выбора не открываем базу получателя."""
    plan = choose(source, spec)
    with assemble(source, CATALOG, *plan.modules) as m:
        configure(source, m, plan)
        yield plan, m


def sample(m):
    """Контрольные данные из № 56, 57 и 62. Вносим только после установки."""
    shifts = m.fits(camp.SHIFTS, "Категории")
    with m.change():
        for c, refs in ((DAYS, (TODAY, TOMORROW)), (camp.SHIFTS, (camp.S1, camp.S2))):
            if m.fits(c, "Категории"):
                for x in refs:
                    m.register(x, c)
                    m.db.execute(f"INSERT INTO {quote(c)} (Ссылка) VALUES (?)", (x,))
    for x, name in camp.PEOPLE_IN_EXAMPLE:
        new_person(m, x, name, name)
    if shifts:
        camp.fill(m)
        if m.fits(camp.AT_LUNCH, "Проекции"):
            with m.db:
                m.db.execute('INSERT INTO "Без обеда" VALUES (?, ?)', (camp.S2, TODAY))
    else:
        register(m, KITCHEN, TODAY, BORIS, VERA)
    if m.fits(HOTEL.prop, "Проекции"):
        register(m, HOTEL, TODAY, ANNA, BORIS)
    if m.fits(kitchen.DIETS, "Категории"):
        kitchen.prescribe(m, BORIS, TODAY, kitchen.B)


def main():
    with catalog() as source:
        for name, answers in EXAMPLES.items():
            spec = request(source, name, answers)
            with build(source, spec) as (plan, m):
                print(name, "—", ", ".join(plan.modules))
                print(" ", plan.who, "·", plan.what)
                sample(m)
                meals, _, _ = kitchen.demand(m, TODAY)
                print(" ", ", ".join(f"{m.attr(x, NAME)} — {meal}" for x, meal in meals.items()))

        spec = request(source, "До уточнения", {BASIS: SHIFTS, CHOICE: REGULAR})
        try:
            choose(source, spec)
        except ValueError as error:
            print(error)
        for answer in (YES, NO):
            spec = request(source, "Заезд. " + answer, EXAMPLES[CHILDREN] | {ARRIVAL: answer})
            with build(source, spec) as (plan, m):
                sample(m)
                meals, _, _ = kitchen.demand(m, TODAY)
                print(" ", plan.who, "—", ", ".join(m.attr(x, NAME) for x in meals))


if __name__ == "__main__":
    main()
