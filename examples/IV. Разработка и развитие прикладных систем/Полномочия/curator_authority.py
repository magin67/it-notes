"""№ 82. Изменение полномочий куратора в одной учебной организации.

Один писатель, один срез на 15 мая. В каждом опыте своя база в памяти.
Личность отправителя и подтверждённые предложения даёт среда исполнения.
Здесь проверяем, кто вправе утвердить и зарегистрировать изменения в УД.
"""

from contextlib import closing
from typing import NamedTuple

import _authority_paths
import property_roles as p
from self_description import require


DIRECTOR, ADMIN = "Руководитель", "Соколов"
POSITION, POSITIONS = "Администратор", "Позиции"
DECISIONS, GROUNDS = "Решения", "Основания"
INITIAL = "Р0"
SOURCE = "Решение об изменении"
REGISTER, APPOINT = "Зарегистрировать решение", "Назначить куратора"
REG, EXTENDED = "Регистрация", "Регистрация и назначение"
REVIEW, BOTH = "Рассмотрение", "Рассмотрение и назначение"
DAY = "2026-05-15"
CASE = (p.c.FAIR, p.CURATOR, DAY)
BY_POSITION = (POSITION, p.RIGHTS, "()")
BY_PROPERTY = (p.CURATOR, p.RIGHTS, p.SENT)


class Change(NamedTuple):
    target: tuple[str, str, str]
    before: str
    after: str


petrov = Change(CASE, p.c.IVANOV, p.c.PETROV)
sokolov = Change(CASE, p.c.IVANOV, ADMIN)
position = Change(BY_POSITION, REG, EXTENDED)
property_set = Change(BY_PROPERTY, REVIEW, BOTH)

# Внешние сведения для разных прогонов. Установлены автор и точное
# содержание. Было ли у автора право на это изменение, ещё предстоит выяснить.
CONFIRMED = {
    "Р1": (DIRECTOR, petrov),
    "Р2": (ADMIN, sokolov),
    "Р3": (DIRECTOR, sokolov),
    "Р4": (ADMIN, position),
    "Р5": (DIRECTOR, position),
    "Р6": (ADMIN, property_set),
    "Р7": (DIRECTOR, property_set),
    "Р8": (p.c.IVANOV, petrov),
    "Р9": (ADMIN, petrov),
}


def prepare(m, forbid_self=False):
    p.prepare(m, (), with_roles=False, allow_author=False)
    with m.change():
        for category in (POSITIONS, DECISIONS, GROUNDS):
            m.category(category)
        for subject in (ADMIN, DIRECTOR):
            m.register(subject, p.SUBJECTS)
        for action in (REGISTER, APPOINT):
            m.register(action, p.ACTIONS)
        for bundle, actions in ((REG, (REGISTER,)), (EXTENDED, (REGISTER, APPOINT)),
                                (BOTH, (p.ACCEPT, p.RETURN, APPOINT))):
            m.register(bundle, p.SETS)
            for action in actions:
                m.put(bundle, "Входит действие", "Да", action)
            m.include(bundle, GROUNDS)
        m.assign(POSITIONS, p.RIGHTS)
        m.prop(SOURCE, SOURCE, DECISIONS)
        m.assign(p.CASES, SOURCE, p.DAYS)
        m.assign(p.PROPS, SOURCE, p.STATES)
        m.assign(POSITIONS, SOURCE)
        m.assign(DECISIONS, "Кто решил")  # Свойство из опыта № 79.
        for owner, field, kind in (
            (POSITIONS, "Занимает позицию", p.SUBJECTS),
            (p.CASES, "Запрет самоназначения", "Строки"),
            (DECISIONS, "Назначен руководителем", p.SUBJECTS),
            (DECISIONS, "Кто зарегистрировал", p.SUBJECTS),
            (DECISIONS, "На каком основании", GROUNDS),
            (DECISIONS, "Набор регистратора", p.SETS),
        ):
            m.prop(field, field, kind)
            m.assign(owner, field)
        m.register(INITIAL, DECISIONS)
        m.include(INITIAL, GROUNDS)
        m.put(INITIAL, "Назначен руководителем", DIRECTOR)
        m.register(POSITION, POSITIONS)
        m.put(POSITION, "Занимает позицию", ADMIN)
        m.put(POSITION, p.RIGHTS, REG)
        m.register(DAY, p.DAYS)
        m.register(p.c.FAIR, p.CASES)
        m.put(p.c.FAIR, p.CURATOR, p.c.IVANOV, DAY)
        m.put(p.c.FAIR, "Запрет самоназначения", "Да" if forbid_self else "Нет")


def allows(m, bundle, action):
    return m.read(bundle, "Входит действие", action) == "Да"


def position_basis(m, actor, action):
    bundle = m.read(*BY_POSITION)
    if actor == m.read(POSITION, "Занимает позицию") and allows(m, bundle, action):
        return bundle


def decision_basis(m, author, change):
    if change.target == CASE:
        if author == change.after and m.read(p.c.FAIR, "Запрет самоназначения") == "Да":
            return None
    elif change.target not in (BY_POSITION, BY_PROPERTY):
        return None
    if author == m.read(INITIAL, "Назначен руководителем"):
        return INITIAL
    if change.target == CASE:
        bundle = m.read(*BY_PROPERTY)
        if author == m.read(*CASE) and allows(m, bundle, APPOINT):
            return bundle
        return position_basis(m, author, APPOINT)


def register(m, actor, *requests):
    """Проверяем весь пакет до первой записи. Одну строку меняем не более раза."""
    with m.change():
        via = position_basis(m, actor, REGISTER)
        if not via or not requests:
            return False
        checked = {}
        for key, proposal in requests:
            if key not in CONFIRMED or m.fits(key, DECISIONS):
                return False
            author, change = CONFIRMED[key]
            if proposal != change or change.target in checked:
                return False
            basis = decision_basis(m, author, change)
            if not basis or m.read(*change.target) != change.before:
                return False
            checked[change.target] = (key, author, basis, change.after)

        for target, (key, author, basis, new_value) in checked.items():
            m.register(key, DECISIONS)
            m.put(key, "Кто решил", author)
            m.put(key, "Кто зарегистрировал", actor)
            m.put(key, "На каком основании", basis)
            m.put(key, "Набор регистратора", via)
            owner, _, context = target
            m.put(owner, SOURCE, key, context)
            m.db.execute("UPDATE fact SET v=? WHERE x=? AND p=? AND ctx=?", (new_value, *target))
    return True


def can_review(m, actor):
    return m.read(*CASE) == actor and all(
        allows(m, m.read(*BY_PROPERTY), action) for action in (p.ACCEPT, p.RETURN))


def run():
    m = p.WorkModel()
    with closing(m.db):
        prepare(m)
        for key, proposal in (("Р4", position), ("Р6", property_set), ("Р2", sokolov),
                              ("Р1", sokolov), ("Р1", petrov._replace(target=(*CASE[:2], p.TODAY)))):
            require(not register(m, ADMIN, (key, proposal)), "Лишнее полномочие или подмена")
            require(not m.fits(key, DECISIONS), "Записано отклонённое решение")
        require(not register(m, p.c.PETROV, ("Р1", petrov)), "Нет права регистрации")
        require(can_review(m, p.c.IVANOV) and m.read(*BY_POSITION) == REG
                and m.read(*BY_PROPERTY) == REVIEW, "Изменилось исходное состояние")
        require(register(m, ADMIN, ("Р1", petrov)), "Р1 отклонено")
        require(can_review(m, p.c.PETROV) and not can_review(m, ADMIN), "Работу принимает Петров")
        key = m.read(p.c.FAIR, SOURCE, DAY)
        require(key == "Р1" and m.read(key, "Кто решил") == DIRECTOR
                and m.read(key, "На каком основании") == INITIAL
                and m.read(key, "Кто зарегистрировал") == ADMIN
                and m.read(key, "Набор регистратора") == REG, "Утрачено основание назначения")
        print("Р1 утвердил руководитель, зарегистрировал Соколов. Рассматривает", m.read(*CASE))

    m = p.WorkModel()
    with closing(m.db):
        prepare(m, forbid_self=True)
        require(register(m, ADMIN, ("Р3", sokolov)) and can_review(m, ADMIN),
                "Руководитель вправе назначить Соколова")
        print("Запрет самоназначения действует. По Р3 куратор — Соколов. Основание решения", m.read("Р3", "На каком основании"))

    m = p.WorkModel()
    with closing(m.db):
        prepare(m)
        require(not register(m, ADMIN, ("Р8", petrov)), "Приёмка не даёт права назначать")
        require(register(m, ADMIN, ("Р7", property_set)), "Не утверждён набор куратора")
        require(register(m, ADMIN, ("Р8", petrov)) and can_review(m, p.c.PETROV)
                and m.read("Р8", "На каком основании") == BOTH, "Не учтён новый набор куратора")
        print("После Р7 куратор может назначить преемника. По Р8 куратор", m.read(*CASE))

    for forbid in (False, True):
        m = p.WorkModel()
        with closing(m.db):
            prepare(m, forbid)
            grant, appoint = ("Р5", position), ("Р2", sokolov)
            for packet in ((grant, appoint), (appoint, grant)):
                require(not register(m, ADMIN, *packet), "Использованы права из той же транзакции")
                require(m.read(*BY_POSITION) == REG and can_review(m, p.c.IVANOV)
                        and not any(m.fits(k, DECISIONS) for k in ("Р2", "Р5")), "Частичная запись")
            require(register(m, ADMIN, grant), "Р5 отклонено")
            require(register(m, ADMIN, appoint) == (not forbid), "Ошибка проверки самоназначения")
            require(can_review(m, ADMIN) == (not forbid), "Неверные полномочия на рассмотрение")
            if forbid:
                require(not m.fits("Р2", DECISIONS) and can_review(m, p.c.IVANOV),
                        "Записано запрещённое назначение")
            else:
                require(m.read("Р2", "На каком основании") == EXTENDED,
                        "Назначение не связано с новым набором позиции")
            print("Самоназначение", "запрещено" if forbid else "разрешено",
                  "— вместе отказ, по отдельности куратор", m.read(*CASE))
            if forbid:
                require(register(m, ADMIN, ("Р9", petrov)) and can_review(m, p.c.PETROV),
                        "Запрет самоназначения помешал назначить другого")
                print("При том же запрете Соколов назначил Петрова по Р9.")


if __name__ == "__main__":
    run()
