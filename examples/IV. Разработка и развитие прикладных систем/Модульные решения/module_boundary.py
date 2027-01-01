"""Опыт 63. Запуск — python module_boundary.py.

Р1 и пробные установки берём из опыта 58. Состав выделяемого модуля
выводим из определений. До проверки в чистых базах всё можно отменить.
"""

from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path

import _module_paths
from lunch import BORIS, DAYS, PEOPLE, TODAY
from projections import EMPTY
from self_description import require
from shared_people import (FOOD, FULL_NAME, LODGING, MODULES, PERSONS, TABLE_NO, V1, V2, V3,
                           assemble, attach_hotel, cafe, owners, save_edition)


# В чистой установке № 58 эти типы уже есть до выбора прикладных модулей.
PLATFORM = frozenset((DAYS, "Строки", "Целые", EMPTY, "Категории", "Атрибуты", "Свойства"))


@dataclass(frozen=True)
class Reading:
    """Требование потребителя к свойству выбранной категории."""
    prop: str
    result: str
    context: str = EMPTY

    def check(self, m, category):
        require(m.fits(self.prop, "Свойства"), f"Нет свойства «{self.prop}»")
        require(m.attr(self.prop, "С.Тип") == self.result, f"Неверный тип результата «{self.prop}»")
        require(m.rows("SELECT ctx_type FROM assignment WHERE c=? AND p=?", category, self.prop)
                == [(self.context,)], f"Проверьте назначение и контекст «{self.prop}» у «{category}»")


@dataclass(frozen=True, order=True)
class Link:
    source: str
    target: str
    reason: str


def links(m):
    sql = Path(__file__).with_suffix(".sql").read_text(encoding="utf8")
    return tuple(Link(*row) for row in m.rows(sql))


def dependencies(catalog, edges):
    """У каждой прямой зависимости сохраняем все основания."""
    result = defaultdict(list)
    for edge in edges:
        if edge.source not in catalog or edge.target in PLATFORM:
            continue
        require(edge.target in catalog,
                f"Для «{edge.source}» нужен поставщик «{edge.target}» ({edge.reason})")
        a, b = catalog[edge.source], catalog[edge.target]
        if a != b:
            result[a, b].append(edge)
    return dict(result)


def bundle(module, deps):
    """Все модули, необходимые для установки выбранного, включая его самого."""
    needed, pending = {module}, [module]
    while pending:
        x = pending.pop()
        for a, b in deps:
            if a == x and b not in needed:
                needed.add(b)
                pending.append(b)
    return sorted(needed)


@dataclass(frozen=True)
class Proposal:
    edition: str
    category: str
    module: str
    readings: tuple
    original: dict
    paths: dict
    deps: dict
    local: tuple

    @property
    def moved(self):
        return frozenset(self.paths)

    @property
    def kept(self):
        donor = self.original[self.category]
        return {x for x, owner in self.original.items() if owner == donor} - self.moved


def propose(m, edition, category, module, readings=()):
    """Нужно иметь возможность установить новый модуль без прежнего поставщика."""
    catalog = owners(m, edition)
    require(category in catalog and m.fits(category, "Категории"), "Нужна категория из поставки")
    require(module not in catalog.values(), "Такой модуль уже входит в поставку")
    donor = catalog[category]
    edges = links(m)
    outgoing = defaultdict(list)
    for edge in edges:
        outgoing[edge.source].append(edge)

    paths = {category: ("Выбрана категория", category)}
    readings = tuple(readings)
    for reading in readings:
        reading.check(m, category)
        require(catalog.get(reading.prop) == donor,
                f"Нельзя передать чужое или местное свойство «{reading.prop}»")
        paths[reading.prop] = ("Нужно читать", reading.prop)

    # Один раз ставим в очередь каждое описание. У атрибута и категории
    # встречные ссылки. Возвращаться по ним второй раз не требуется.
    pending = deque(paths)
    while pending:
        item = pending.popleft()
        for edge in outgoing[item]:
            other = edge.target
            if other not in paths and catalog.get(other) == donor:
                paths[other] = paths[item] + (edge.reason, other)
                pending.append(other)

    proposed = catalog | dict.fromkeys(paths, module)
    deps = dependencies(proposed, edges)
    require(donor not in bundle(module, deps),
            f"«{module}» по-прежнему требует «{donor}» через другой модуль")
    local = tuple(e for e in edges if e.source not in catalog and e.target in paths)
    return Proposal(edition, category, module, readings, catalog, paths, deps, local)


def apply(m, proposal, edition):
    """Меняем только поставщика описаний. В рабочих таблицах ничего не переписываем."""
    p = proposal
    require(not m.db.in_transaction, "Завершите предыдущую транзакцию")
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        require(propose(m, p.edition, p.category, p.module, p.readings) == p,
                "Состав или зависимости изменились. Повторите расчёт")
        m.register(p.module, MODULES)
        save_edition(m, edition, p.edition, dict.fromkeys(sorted(p.moved), p.module),
                     "Разработчик Б", "2026-04-10 09:00")
        # Действующая установка содержит все описания и может скрыть пропуск.
        for module in sorted(set(owners(m, edition).values())):
            with assemble(m, edition, *bundle(module, p.deps)) as clean:
                if module == p.module:
                    for reading in p.readings:
                        reading.check(clean, p.category)


# Дальше только условия и вывод опыта. Сам поиск не знает кодов общей части.
HOTEL_NEEDS = (Reading(FULL_NAME, "Строки"),)

CLASSIFIERS, COUNTRIES, RESIDENCE = "Классификаторы", "Страны", "Страна проживания"
EXTENDED = "Р1а"


def add_countries(m):
    """Вариант исходной поставки. Страны уже поставляются другим разработчиком."""
    with m.change():
        m.register(CLASSIFIERS, MODULES)
        m.category(COUNTRIES)
        m.prop(RESIDENCE, RESIDENCE, COUNTRIES)
        m.assign(PEOPLE, RESIDENCE)
        save_edition(m, EXTENDED, V1, {COUNTRIES: CLASSIFIERS, RESIDENCE: FOOD},
                     "Разработчик А", "2026-03-15 10:00")


def report(deps):
    for (a, b), reasons in sorted(deps.items()):
        print(f"«{a}» требует «{b}»")
        for edge in reasons:
            print(" ", edge.source, "→", edge.target, "·", edge.reason)


def main():
    with cafe() as m:
        simple = propose(m, V1, PEOPLE, PERSONS)
        print("Только категория с сохранением структуры —", ", ".join(sorted(simple.moved)))
        p = propose(m, V1, PEOPLE, PERSONS, HOTEL_NEEDS)
        print("С требованием гостиницы")
        for path in p.paths.values():
            print(" ", " → ".join(path))
        print("В «Питании» остаются —", ", ".join(sorted(p.kept)))
        apply(m, p, V2)
        print("Редакция", V2)
        report(p.deps)
        print("Стол Бориса —", m.read(BORIS, TABLE_NO, TODAY))
        attach_hotel(m)
        print("Редакция", V3)
        deps = dependencies(owners(m, V3), links(m))
        report(deps)
        for name in (PERSONS, FOOD, LODGING):
            print("Для установки", name, "—", ", ".join(bundle(name, deps)))

    with cafe() as m:
        add_countries(m)
        requested = (*HOTEL_NEEDS, Reading(RESIDENCE, COUNTRIES))
        p = propose(m, EXTENDED, PEOPLE, PERSONS, requested)
        apply(m, p, V2)
        print("Если нужно узнать также страну проживания")
        report(p.deps)
        print("Для установки «Питания» —", ", ".join(bundle(FOOD, p.deps)))


if __name__ == "__main__":
    main()
