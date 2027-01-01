"""№ 75. Поручение диспетчера. Две ведомости из № 19, SQLite в памяти.

Действия обоих исполнителей заданы заранее. В примере нет вызова модели ИИ.
Проверяем предложения в отдельной учебной базе. Условия приёмки заданы
до начала опыта и не входят в настройки отчётов.
"""

from contextlib import closing

import _authority_paths
from self_description import Model, add_orders, add_reports, orders, report, require

DELIVERY, PACKING = "Доставка", "Комплектация"
LIST = "Суммируемые по заказам"
SERVICE, DISPATCHER = "Служба доставки", "Диспетчер"
TASK, SHOW = "Добавить число заказов", "Печатать число заказов"
PERMISSION = "Кто разрешил изменение"

# Количество в З2 → строки водителя и результат комплектовщика.
EXPECTED = {
    7: ([(7, 2, 14)], {7: {"Заказов": 2}}),
    8: ([(7, 2, 15)], {7: {"Заказов": 1}, 8: {"Заказов": 1}}),
}


def prepare(m, actor, allow_list):
    add_orders(m)
    add_reports(m)
    with m.change():
        for category in ("Участники", "Поручения", "Объекты настройки", "Варианты печати"):
            m.category(category)
        for who in (SERVICE, DISPATCHER, actor):
            m.register(who, "Участники")
        for target in (DELIVERY, PACKING, LIST):
            m.include(target, "Объекты настройки")
        m.register(TASK, "Поручения")
        for prop, who in (("Кто поручил", DISPATCHER), ("Исполнитель", actor),
                          ("От чьего имени", SERVICE), ("Кто принимает", DISPATCHER)):
            m.prop(prop, prop, "Участники")
            m.assign("Поручения", prop)
            m.put(TASK, prop, who)
        m.prop(PERMISSION, PERMISSION, "Участники")
        m.assign("Участники", PERMISSION, "Объекты настройки")
        m.put(actor, PERMISSION, SERVICE, DELIVERY)
        if allow_list:
            m.put(actor, PERMISSION, SERVICE, LIST)
        for value in ("Да", "Нет"):
            m.register(value, "Варианты печати")
        m.prop(SHOW, SHOW, "Варианты печати")
        m.assign("Отчёты", SHOW)
        m.put(DELIVERY, SHOW, "Нет")


class Refusal(Exception):
    """Отказ в изменении или возврат работы диспетчером."""


def propose(m, actor, swap, extend):
    """Перед каждой правкой проверяем разрешение на соответствующий объект."""
    service = m.read(TASK, "От чьего имени")

    def authorize(target):
        if not service or m.read(actor, PERMISSION, target) != service:
            raise Refusal(f"Нет права менять «{target}»")

    require(m.read(TASK, "Исполнитель") == actor, "Другой исполнитель")
    authorize(DELIVERY)
    m.db.execute("UPDATE fact SET v='Да' WHERE x=? AND p=?", (DELIVERY, SHOW))
    if swap:
        m.db.execute("""UPDATE fact SET v=CASE x WHEN 'Дом' THEN 'Сумма' ELSE 'Группа' END
                        WHERE p='Роль' AND ctx=? AND x IN ('Дом','Количество')""", (DELIVERY,))
    if extend:
        authorize(LIST)
        m.include("Дом", LIST)


def print_rows(m):
    """Бланк с постоянными заголовками. В первую колонку идёт ключ группы."""
    groups = report(m, DELIVERY, orders(m))
    total, = [p for p in ("Дом", "Количество") if m.read(p, "Роль", DELIVERY) == "Сумма"]
    show = m.read(DELIVERY, SHOW) == "Да"
    return [(key, row["Заказов"], row[total]) if show else (key, row[total])
            for key, row in sorted(groups.items())]


def review(m, reviewer):
    require(m.read(TASK, "Кто принимает") == reviewer, "Другой принимающий")
    errors = []
    roles = tuple(m.read(p, "Роль", DELIVERY) for p in ("Дом", "Количество"))
    if roles != ("Группа", "Сумма"):
        errors.append("перепутаны группировка и сумма")
    # Только проверяющий меняет количество в контрольной паре заказов.
    m.db.execute("SAVEPOINT samples")
    try:
        for second, (expected, packages) in EXPECTED.items():
            m.db.execute("UPDATE fact SET v=? WHERE x='З2' AND p='Количество'", (second,))
            rows = print_rows(m)
            packing = report(m, PACKING, orders(m))
            print(f"  З2 = {second}. Доставка {rows}. Комплектация {packing}")
            if rows != expected:
                errors.append(f"неверная ведомость при З2 = {second}")
            if packing != packages:
                errors.append(f"изменилась комплектация при З2 = {second}")
    finally:
        m.db.execute("ROLLBACK TO samples")
        m.db.execute("RELEASE samples")
    if errors:
        raise Refusal("Вернуть работу. Причины — " + ", ".join(errors))


def run(actor, allow_list, swap, extend):
    m = Model()
    with closing(m.db):
        prepare(m, actor, allow_list)
        initial = tuple(m.db.iterdump())
        require(print_rows(m) == [(7, 14)], "Неверная исходная печать")
        try:
            with m.change():
                m.db.execute("BEGIN IMMEDIATE")
                propose(m, actor, swap, extend)
                review(m, DISPATCHER)
        except Refusal as error:
            require(tuple(m.db.iterdump()) == initial, "Осталась часть отклонённой правки")
            return str(error)
        if not extend:
            require(not m.fits("Дом", LIST), "Изменился общий перечень")
        require(print_rows(m) == [(7, 2, 14)], "Не сохранилась новая печать")
        return "Принято"


def test_list():
    """Проверка из № 19 по-прежнему действует, если не менять перечень."""
    m = Model()
    with closing(m.db):
        prepare(m, "Сотрудник", False)
        try:
            with m.change():
                propose(m, "Сотрудник", swap=True, extend=False)
                print_rows(m)
        except ValueError as error:
            require(str(error) == "Дом нельзя суммировать по заказам", "Другая причина отказа")
            print("Прежний перечень.", error)
        else:
            raise AssertionError("Ожидался отказ при построении отчёта")


if __name__ == "__main__":
    test_list()
    for actor in ("Сотрудник", "ИИ-агент"):
        print(actor, "от имени службы доставки. Принимает диспетчер.")
        print("А. Только отчёт.")
        a = run(actor, allow_list=False, swap=True, extend=True)
        print(a)
        require(a == f"Нет права менять «{LIST}»", "Ожидался отказ по полномочиям")
        print("Б. Отчёт и общий перечень.")
        b = run(actor, allow_list=True, swap=True, extend=True)
        print(b)
        require(b == "Вернуть работу. Причины — перепутаны группировка и сумма, "
                     "неверная ведомость при З2 = 8",
                "Ожидался возврат ведомости")
        print("Исправление. Только вывод числа заказов.")
        result = run(actor, allow_list=False, swap=False, extend=False)
        require(result == "Принято", "Изменение только печати должно пройти")
        print(result)
