"""№ 81. Какие изменения куратора могут помешать рассмотрению работы?

В базе из № 79 оставляем описания и условных субъектов. Дела и поручения
не вводим. Перебираем дни мая, пока сданная работа ещё ждёт решения.
"""

from contextlib import closing
from itertools import product
from typing import NamedTuple

import _authority_paths
import property_roles as p
from self_description import require
from storage import members


FIRST, LAST = 14, 16
A, B = p.c.IVANOV, p.c.PETROV
APPOINT, REMOVE = "Назначить", "Снять"
NEVER, SAME_DAY, ADVANCE = "Запрещено", "В день действия", "Заранее"
MODES = (NEVER, SAME_DAY, ADVANCE)
ON_SUBMISSION, CURRENT = "День сдачи", "Текущий день"
DATES = (ON_SUBMISSION, CURRENT)
OPERATIONS, CANDIDATES = "Операции", "Кандидаты в кураторы"
REGISTER, NEED = "Когда регистрировать", "Необходимое действие"
RESPONSIBLE, AUTHORIZED = "Дата для обязанности", "Дата для права"


def configure(m, appoint, remove, duty_date, right_date):
    p.prepare(m, (), with_roles=False, allow_author=False)
    with m.change():
        for category, values in ((OPERATIONS, (APPOINT, REMOVE)),
                                 ("Режимы регистрации", MODES), ("Выбор даты", DATES)):
            m.category(category)
            for value in values:
                m.register(value, category)
        m.category(CANDIDATES)
        for subject in (A, B):
            m.include(subject, CANDIDATES)
        for owner, field, kind, context in (
            (p.PROPS, REGISTER, "Режимы регистрации", OPERATIONS),
            (p.PROPS, RESPONSIBLE, "Выбор даты", p.STATES),
            (p.PROPS, AUTHORIZED, "Выбор даты", p.STATES),
            (p.DUTIES, NEED, "Строки", p.ACTIONS),
        ):
            m.prop(field, field, kind)
            m.assign(owner, field, context)
        m.put(p.CURATOR, REGISTER, appoint, APPOINT)
        m.put(p.CURATOR, REGISTER, remove, REMOVE)
        m.put(p.CURATOR, RESPONSIBLE, duty_date, p.SENT)
        m.put(p.CURATOR, AUTHORIZED, right_date, p.SENT)
        # Требования к рассмотрению задаём независимо от выданного набора прав.
        for action in (p.ACCEPT, p.RETURN):
            m.put(p.REVIEW, NEED, "Да", action)


class Step(NamedTuple):
    day: int
    curator: str | None
    operation: str = ""
    registered: int | None = None


def histories(m):
    """На день действия допускается не более одного изменения. Приказов задним числом нет."""
    require(m.rows("SELECT ctx_type FROM assignment WHERE c=? AND p=?", p.CASES, p.CURATOR)
            == [(p.DAYS,)], "Ожидали свойство дела с датой в контексте")
    candidates = members(m, CANDIDATES)
    kind = m.attr(p.CURATOR, "С.Тип")
    require(all(m.fits(x, kind) for x in candidates), "Неверный тип значения свойства")
    rules = {op: m.read(p.CURATOR, REGISTER, op) for op in members(m, OPERATIONS)}
    require(set(rules) == {APPOINT, REMOVE} and set(rules.values()) <= set(MODES),
            "Проверка неполна. Не все операции описаны")
    # При сдаче куратор обязателен. Начинаем с каждого возможного назначения.
    paths = [(Step(FIRST, x),) for x in candidates]
    require(paths, "Работу некому сдать")
    for day in range(FIRST + 1, LAST + 1):
        following = []
        for path in paths:
            current = path[-1].curator
            following.append(path + (Step(day, current),))
            for op, mode in rules.items():
                if mode == NEVER:
                    continue
                registered = FIRST - 1 if mode == ADVANCE else day
                values = candidates if op == APPOINT else (None,)
                for value in values:
                    if value != current:
                        following.append(path + (Step(day, value, op, registered),))
        paths = following
    return paths


def violations(m, paths):
    """Ищем первый день нарушения, даже если прежний куратор потом вернулся."""
    duty = m.read(p.CURATOR, p.DUTY, p.SENT)
    bundle = m.read(p.CURATOR, p.RIGHTS, p.SENT)
    by_duty = m.read(p.CURATOR, RESPONSIBLE, p.SENT)
    by_right = m.read(p.CURATOR, AUTHORIZED, p.SENT)
    require(duty == p.REVIEW and by_duty in DATES and by_right in DATES,
            "Проверка неполна. Не задано правило рассмотрения")
    actions = members(m, p.ACTIONS)
    required = {a for a in actions if m.read(duty, NEED, a) == "Да"}
    require(required, "Не описаны действия для исполнения обязанности")
    allowed = {a for a in actions if bundle and m.read(bundle, "Входит действие", a) == "Да"}
    for path in paths:
        for i, step in enumerate(path):
            curator = {ON_SUBMISSION: path[0].curator, CURRENT: step.curator}
            who, holder = curator[by_duty], curator[by_right]
            missing = required - allowed if who == holder else required
            if who is None or missing:
                yield path[:i + 1], who, holder, sorted(missing)
                break


def check(*settings):
    m = p.WorkModel()
    with closing(m.db):
        configure(m, *settings)
        errors = list(violations(m, histories(m)))
        require(not members(m, p.CASES) and not members(m, p.JOBS), "Появились рабочие данные")
        return errors


def run():
    count = 0
    for appoint, remove in product(MODES, repeat=2):
        found = 0
        for duty, right in product(DATES, repeat=2):
            errors = check(appoint, remove, duty, right)
            # Независимая проверка для двух субъектов и полного набора команд.
            expected = ((appoint != NEVER and duty != right)
                        or (remove != NEVER and CURRENT in (duty, right)))
            require(bool(errors) == expected, "Не совпал результат проверки")
            found += bool(errors)
        count += found
        print("Назначить —", appoint, "  Снять —", remove, "  С ошибкой", found, "из 4")
    print("С нарушением", count, "из 36. Без нарушения", 36 - count)
    require(count == 22, "Изменилось число настроек с ошибкой")

    errors = check(ADVANCE, NEVER, ON_SUBMISSION, CURRENT)
    path, who, holder, missing = min(errors, key=lambda error: len(error[0]))
    change = path[-1]
    require((change.registered, change.day, who, holder) == (13, 15, A, B),
            "Пропущено заранее назначенное изменение")
    print("Приказ от", change.registered, "мая действует с", change.day, "мая.")
    print(f"Обязан рассмотреть {who}, принять или вернуть вправе {holder}.")
    print("Ответственному недоступны", " и ".join(f"«{action}»" for action in missing))

    m = p.WorkModel()
    with closing(m.db):
        configure(m, SAME_DAY, NEVER, ON_SUBMISSION, CURRENT)
        back = [path for path in histories(m) if [s.curator for s in path] == [A, B, A]]
        require(any(path[-1].day == 15 for path, *_ in violations(m, back)),
                "Пропущена временная замена")
    vacant = check(NEVER, SAME_DAY, CURRENT, CURRENT)
    require(any(who is None and holder is None for _, who, holder, _ in vacant),
            "Пустые ссылки ошибочно приняты за согласованные назначения")


if __name__ == "__main__":
    run()
