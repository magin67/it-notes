"""Приложение к № 68. Опыт 1. Два бланка и одна подпись.

Запуск — python -X utf8 ticket_labels.py. SQLite в памяти, один писатель.
Используем бланк из № 67 и программу обновления из № 65.
"""

from contextlib import contextmanager
from dataclasses import dataclass

import _module_paths
import module_update as u
import module_delivery as d
import squads as q
import kitchen_orders as k
from check_module_update import snapshot
from self_description import require
from storage import members
from shared_people import TABLE_NO, FOOD, PERSONS, EDITIONS, MODULES
from lunch import BORIS, TODAY, PEOPLE, DAYS

A, B = u.FORM, "Утверждённый талон"
MODE, WARN, ASK = "Реакции бланка", "Предупредить", "Согласовать"
RULE, FIXED = "При изменении подписи", "Собственная подпись"
INITIAL = "Подпись при утверждении бланка"
REV, SIGNER = "Редакция бланка", "Кто утверждает бланк"
MANAGER = "Руководитель пансионата"
RELEASES = (u.PEOPLE2, u.FOOD2)
DECISIONS, USED = "Согласования подписей", "Применено в редакции"
TARGET, OLD, NEW = "Предлагаемая версия", "Было согласовано", "Предлагаемый текст"
CURRENT = "Текст перед обновлением"
FORM, V, FIELD, BASE = "Какой бланк", "Какая редакция бланка", "Какое поле", "Исходная установка"
WHO, WHEN, RESULT = "Кто решил", "Момент решения", "Решение о замене"
YES, NO = "Разрешить", "Отказать"


def prepare(m, *, pin=False, swap=False):
    """В № 67 у бланка в контексте свойства задан порядковый номер поля.
    Та же пара адресует условие для подписи. Для двух вхождений нужно ещё место.
    """
    with m.change():
        q.describe_form(m)
        m.register(B, u.FORMS)
        for p, n in k.values(m, A, q.COLUMNS).items():
            m.put(B, q.COLUMNS, n, p)
        m.put(B, u.EXTRA, m.read(A, u.EXTRA))
        m.category(MODE)
        for action in (WARN, ASK):
            m.register(action, MODE)
        k.properties(m, u.FORMS, [(RULE, MODE, "Свойства"), (FIXED, "Строки", "Свойства"),
                                  (INITIAL, "Строки", "Свойства"),
                                  (REV, "Целые"), (SIGNER, "Строки")])
        if pin:
            m.put(B, FIXED, m.attr(TABLE_NO, "С.Имя"), TABLE_NO)
        for form, action in zip((A, B), (ASK, WARN) if swap else (WARN, ASK)):
            m.put(form, REV, 1)
            m.put(form, RULE, action, TABLE_NO)
            if action == ASK:
                m.put(form, SIGNER, MANAGER)
                # В исходной установке этот текст уже утверждён.
                m.put(form, INITIAL, caption(m, form, TABLE_NO), TABLE_NO)

        # Версии кандидата могут ещё отсутствовать в базе. Храним их внешние коды.
        m.category(DECISIONS)
        k.properties(m, DECISIONS, [
            (FORM, u.FORMS), (V, "Целые"), (FIELD, "Свойства"), (BASE, EDITIONS),
            (TARGET, "Строки", MODULES), (OLD, "Строки"), (NEW, "Строки"),
            (CURRENT, "Строки"), (WHO, "Строки"), (WHEN, "Строки"), (RESULT, "Строки"), (USED, EDITIONS)])


def caption(m, form, prop):
    own = m.read(form, FIXED, prop)
    return m.attr(prop, "С.Имя") if own is None else own


def fields(m, form):
    for p, n in sorted(k.values(m, form, q.COLUMNS).items(), key=lambda t: t[1]):
        yield (m.read(form, p) if p == u.EXTRA else p), n


def ticket(m, form):
    parts = []
    for p, n in fields(m, form):
        value = m.read(BORIS, p) if n == 1 else m.read(BORIS, p, TODAY)
        if value is not None:
            parts.append(str(value) if n == 1 else f"{caption(m, form, p)} {value}")
    return " · ".join(parts)


def approved(m, form, p):
    """Решение вступает в силу только вместе с успешным обновлением."""
    accepted = {}
    for code in members(m, DECISIONS):
        edition = m.read(code, USED)
        if (edition and m.read(code, FORM) == form and m.read(code, FIELD) == p
                and m.read(code, V) == m.read(form, REV) and m.read(code, RESULT) == YES):
            require(edition not in accepted, "Неоднозначное согласование")
            accepted[edition] = m.read(code, NEW)
    edition = u.current(m)
    while edition:
        if edition in accepted:
            return accepted[edition]
        edition = m.read(edition, u.PREVIOUS)
    text = m.read(form, INITIAL, p)
    require(text is not None, f"Нет исходной утверждённой подписи у «{form}»")
    return text


def uses(m):
    """Состав берём из описаний печати. У имени по № 67 подписи нет."""
    result = {}
    for form in members(m, u.FORMS):
        for p, n in fields(m, form):
            if n == 1:
                continue
            if p == TABLE_NO:
                u.Reading(p, "Целые", DAYS).check(m, PEOPLE)
            pair = (form, p)
            require(pair not in result, "Нужна ссылка на конкретное вхождение поля")
            mode = m.read(form, RULE, p)
            visible = caption(m, form, p)
            baseline = approved(m, form, p) if mode == ASK else visible
            result[pair] = (m.read(form, REV), visible, mode, m.read(form, SIGNER), baseline)
    return result


@dataclass(frozen=True)
class Change:
    base: str
    target: tuple
    form: str
    revision: int
    prop: str
    old: str       # Для ASK — утверждённый текст, для WARN — текущий.
    visible: str   # Что фактически печаталось перед обновлением.
    new: str
    mode: str
    signer: str | None


def diff(base, before, m):
    if base == u.current(m):
        return []
    after = uses(m)
    require(before.keys() == after.keys(), "Изменён состав полей, нужна отдельная проверка")
    target = tuple(sorted(u.versions(m).items()))
    result = []
    for (form, prop), (rev, visible, mode, signer, old) in sorted(before.items()):
        rev2, new, mode2, signer2, _ = after[form, prop]
        require((rev, mode, signer) == (rev2, mode2, signer), "Изменены условия самого бланка")
        if new != old:
            require(mode in (WARN, ASK), f"Нет условия для {form} / {prop}")
            if mode == ASK:
                require(signer, "Не определено, кто согласует")
            result.append(Change(base, target, form, rev, prop, old, visible, new, mode, signer))
    return result


def checked_update(m, transition, examine, accept):
    """Выполнить проверки до фиксации перехода. При accept=None отменить пробу.

    Программа обновления из № 65 открывает транзакцию внутри m.change().
    Передадим ей ту же модель с одной добавочной проверкой при выходе
    из change(). Возврат из transition() был бы уже после фиксации.
    """
    initial = u.current(m)
    state = snapshot(m) if accept is None else None

    class Preview(Exception):
        pass

    class Checked:
        def __getattr__(self, name):
            return getattr(m, name)

        @contextmanager
        def change(self):
            with m.change():
                yield
                if u.current(m) == initial:
                    return
                require(m.db.in_transaction, "Проверка должна предшествовать фиксации")
                examine()
                if accept is None:
                    m.validate()
                    raise Preview()
                accept()

    try:
        transition(Checked())
    except Preview:
        pass
    finally:
        if accept is None:
            require(not m.db.in_transaction and snapshot(m) == state,
                    "Проба изменила схему или данные установки")


def decide(m, code, row, author, time, verdict):
    """Одно решение по одному предложению. Автор задан для учебного опыта."""
    require(row.mode == ASK and row.signer == author, "Не тот согласующий")
    require(verdict in (YES, NO), "Нет решения")
    with m.change():
        m.register(code, DECISIONS)
        for p, value in [(BASE, row.base), (FORM, row.form), (V, row.revision),
                         (FIELD, row.prop), (OLD, row.old), (CURRENT, row.visible), (NEW, row.new),
                         (WHO, author), (WHEN, time), (RESULT, verdict)]:
            m.put(code, p, value)
        for module, version in row.target:
            m.put(code, TARGET, version, module)


def matches(m, code, row):
    return (m.read(code, RESULT) == YES and m.read(code, USED) is None
            and m.read(code, WHEN) and m.read(code, WHO) == row.signer
            and k.values(m, code, TARGET) == dict(row.target)
            and all(m.read(code, p) == v for p, v in [
                (BASE, row.base), (FORM, row.form), (V, row.revision),
                (FIELD, row.prop), (OLD, row.old), (CURRENT, row.visible), (NEW, row.new)]))


def install(m, releases=RELEASES, *, decisions=(), keep=None, trial=False):
    base, before = u.current(m), uses(m)
    report = []

    def transition(model):
        u.update(model, releases, keep=keep, moment="2026-08-10 12:00")

    def examine():
        report.extend(diff(base, before, m))

    def accept():
        for row in report:
            if row.mode == WARN:
                continue
            valid = [x for x in decisions if matches(m, x, row)]
            require(len(valid) == 1, f"Нет согласования для «{row.form}»")
            m.put(valid[0], USED, u.current(m))

    checked_update(m, transition, examine, None if trial else accept)
    return report


def preview(m, releases=RELEASES, keep=None):
    return install(m, releases, keep=keep, trial=True)


@contextmanager
def example(name=d.HOUSE, **options):
    with d.catalog() as source, u.client(source, name) as m:
        prepare(m, **options)
        require(ticket(m, A) == ticket(m, B) == q.ticket(m, BORIS, TODAY)
                == m.read(BORIS, u.COPY, TODAY), "Не совпали исходные талоны")
        yield m


def blocked(m, call, fragment):
    old = snapshot(m)
    try:
        call()
    except ValueError as exc:
        require(fragment in str(exc), f"Не та причина отказа: {exc}")
        require(snapshot(m) == old and not m.db.in_transaction,
                "Изменились данные или схема после отказа")
        return str(exc)
    raise AssertionError("Ожидался отказ: " + fragment)


def consent(m, row, code="С1", verdict=YES, who=MANAGER):
    decide(m, code, row, who, "2026-08-10 11:00", verdict)


def test_pair():
    with example() as m:
        state = snapshot(m)
        print("Пансионат. Сохранённый талон:", ticket(m, A))
        changes = preview(m)
        require(state == snapshot(m), "Проба изменила установку")
        require({x.form: x.mode for x in changes} == {A: WARN, B: ASK}, "Режимы полей")
        for x in changes:
            print(f"  {x.form}: «{x.old}» → «{x.new}». {x.mode}")
        print(blocked(m, lambda: install(m), "Нет согласования"))
        require(u.versions(m)[FOOD] == "П1" and u.versions(m)[PERSONS] == "Л1", "Откат")
        row, = [x for x in changes if x.mode == ASK]
        blocked(m, lambda: consent(m, row, who="Повар"), "Не тот согласующий")
        consent(m, row)
        require(install(m, decisions=["С1"]) == changes, "При применении условия изменились")
        require(approved(m, B, TABLE_NO) == u.NEW_LABEL, "Новое утверждение не найдено")
        require(m.read("С1", USED) == u.current(m), "Нет связи решения с редакцией")
        require(u.versions(m)[FOOD] == "П2" and u.versions(m)[PERSONS] == "Л2", "Нет П2/Л2")
        copy = m.read(BORIS, u.COPY, TODAY)
        require(ticket(m, A) == ticket(m, B) == copy.replace("Номер стола", u.NEW_LABEL),
                "Неверная подпись")
        require("Номер стола 7" in copy, "Копия изменена")
        print("После С1:", ticket(m, A), "/", ticket(m, B))
        print("Старый талон:", copy)
        require(not m.rows("PRAGMA foreign_key_check"), "Нарушены ссылки")
        old = snapshot(m)
        require(not install(m) and old == snapshot(m), "Повтор изменил базу")


def test_no_and_wrong_version():
    with example() as m:
        row, = [x for x in preview(m) if x.mode == ASK]
        consent(m, row, verdict=NO)
        blocked(m, lambda: install(m, decisions=["С1"]), "Нет согласования")
        blocked(m, lambda: install(m, [u.FOOD2]), "из Л2")
    with example() as m:
        row, = [x for x in preview(m) if x.mode == ASK]
        consent(m, row)
        blocked(m, lambda: install(m, [*RELEASES, u.HOTEL2], decisions=["С1"]),
                "Нет согласования")
        require(not install(m, [u.PEOPLE2]), "Обновление только Лиц не меняет подпись")
        blocked(m, lambda: install(m, decisions=["С1"]), "Нет согласования")
        print("Отказ, отсутствие Л2, другой состав и устаревшее согласование проверены.")


def test_changes_to_template():
    with example(swap=True) as m:
        row, = [x for x in preview(m) if x.mode == ASK]
        require(row.form == A, "Проверка привязана к имени бланка")
        consent(m, row)
        with m.change():
            m.db.execute("UPDATE fact SET v=2 WHERE x=? AND p=?", (A, REV))
        blocked(m, lambda: install(m, decisions=["С1"]), "Нет согласования")
    with example(pin=True) as m:
        change, = install(m)
        require(change.form == A and change.mode == WARN, "Неверная реакция")
        require("Обеденный стол 7" in ticket(m, A) and "Номер стола 7" in ticket(m, B),
                "Собственная подпись пропала")
        print("Своя подпись у второго бланка:", ticket(m, A), "/", ticket(m, B))


def test_baseline():
    with example() as m:
        # Оператор заранее изменил С.Имя, но согласования ещё нет.
        with m.change():
            u.set_caption(m, u.NEW_LABEL)
        request, = preview(m)
        require(request.form == B and request.mode == ASK
                and request.visible == request.new == u.NEW_LABEL
                and request.old == "Номер стола", "Местная правка скрыла изменение")
        blocked(m, lambda: install(m), "Нет согласования")
        print("Уже печатается «Обеденный стол», но было утверждено «Номер стола».")
        consent(m, request)
        require(approved(m, B, TABLE_NO) == "Номер стола", "Слишком ранняя смена подписи")
        install(m, decisions=["С1"])
        require(approved(m, B, TABLE_NO) == u.NEW_LABEL, "Не принято решение")
        require(not install(m, [u.HOTEL2]), "Уже принятый текст согласуют повторно")
    with example() as m:
        # При тех же номерах версий имитируем подмену предлагаемого текста.
        row, = [x for x in preview(m) if x.mode == ASK]
        consent(m, row)
        m.db.execute("""CREATE TRIGGER different_label AFTER UPDATE OF v ON field
            WHEN NEW.x='Номер стола' AND NEW.a='С.Имя' AND NEW.v='Обеденный стол'
            BEGIN UPDATE field SET v='Столик' WHERE x=NEW.x AND a='С.Имя'; END""")
        blocked(m, lambda: install(m, decisions=["С1"]), "Нет согласования")
        print("Согласие на «Обеденный стол» не подошло к тексту «Столик».")
    with example() as m:
        row, = [x for x in preview(m) if x.mode == ASK]
        consent(m, row)
        # Автор утвердил подпись, а не значение свойства у Бориса.
        with m.change():
            m.db.execute("UPDATE fact SET v=9 WHERE x=? AND p=? AND ctx=?", (BORIS, TABLE_NO, TODAY))
        install(m, decisions=["С1"])
        require("Обеденный стол 9" in ticket(m, B) and "Номер стола 7" in m.read(BORIS, u.COPY, TODAY),
                "Нельзя смешивать подпись, значение и старую копию")
        print("После пересадки Бориса:", ticket(m, B))


def test_local_and_type():
    with example(d.CHILDREN) as m:
        try:
            preview(m)
        except u.Conflict as ex:
            keep = ex.choice
        else:
            raise AssertionError("Ожидался конфликт местной правки с поставщиком")
        require(not install(m, keep=keep), "Фактическая подпись не менялась")
        require(m.read(TABLE_NO, u.CAPTION, "П2") == u.NEW_LABEL, "Утерян исходник")
        require("Стол отряда 7" in ticket(m, A) == ticket(m, B), "Местная подпись")
        print("Лагерь оставил свою подпись:", ticket(m, B))
    with example() as m:
        row, = [x for x in preview(m) if x.mode == ASK]
        consent(m, row)
        # Воспроизводим дефект перехода в памяти. Изменяем тип вслед за именем.
        m.db.execute("""CREATE TRIGGER wrong_type AFTER UPDATE OF v ON field
            WHEN NEW.x='Номер стола' AND NEW.a='С.Имя'
            BEGIN UPDATE field SET v='Строки' WHERE x=NEW.x AND a='С.Тип'; END""")
        blocked(m, lambda: install(m, decisions=["С1"]), "Неверный тип")
        require(m.read("С1", USED) is None, "Неудачное обновление погасило решение")
        print("Согласие на подпись не разрешило заменить число строкой.")


if __name__ == "__main__":
    test_pair()
    test_no_and_wrong_version()
    test_changes_to_template()
    test_baseline()
    test_local_and_type()
    print("Проверки пройдены.")
