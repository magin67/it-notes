"""Повторяем четвёртый этап. Все записи выполняются на учебных копиях."""

from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import _supply_paths
import warehouse_consent as a
import warehouse_preflight as p
from self_description import require
from storage import members
from warehouse import equal
from warehouse_modules import write
from warehouse_orders import BASE, POINT, REDIRECT, load, opened, point
from warehouse_supplies import assemble


@contextmanager
def rejected(reason):
    try:
        yield
    except ValueError as error:
        require(reason in str(error), str(error))
    else:
        raise AssertionError("Ожидался отказ — " + reason)


def compatibility(source, variant):
    original = source.read_bytes()
    expected = [("З1", point("П1"), point("П2"), 7), ("З2", point("П2"), point("П1"), 7)]
    with patch.object(p, "program", side_effect=AssertionError("Запущено дополнение")):
        static = p.review(source, variant, static=True)
    equal(static["пересечение при О1"], [{"Выдан": 0, "Размещён": 1}])
    equal(static["пересечение при О2"], [])
    equal(static["до решения"], "приостановить")
    equal([(w["order"], w["source"], w["destination"], w["number"])
           for w in static["примеры"]], expected)
    require("учебный пример" not in static, "Приписали поставщику право согласования")
    # Поиск изменений поведения должен работать и без обоих файлов четвёртого этапа.
    missing = source.parent / "Нет файла.json"
    with patch.object(p, "RULES", missing), patch.object(p, "DEMO", missing):
        raw = p.review(source, variant, raw=True)
    equal([(r["order"], r["этап"]) for r in raw["новые отказы"]],
          [("З1", "в ячейке"), ("З2", "в ячейке")])
    result = p.review(source, variant, demo=True)
    equal(result["новые отказы"], raw["новые отказы"])
    equal(result["предмет"], static["предмет"])
    require(source.read_bytes() == original, "Изменилась исходная установка")
    rules, ext = load(p.RULES), p.extension(variant)
    with opened(source, readonly=True) as m:
        changed = deepcopy(rules)
        changed["обязательство"]["текст"] += " Только для свободных заказов."
        with rejected("новая формализация"):
            p.inspect(m, variant, changed, ext)
        with patch.object(p.Extension, "contents", return_value={"новые правила": "другие"}):
            with rejected("состав дополнения"):
                p.inspect(m, variant, rules, ext)
        equal(list(p.candidates(m, [])), [])
        with patch.object(p, "candidates", return_value=[]):
            _, states, examples, _ = p.inspect(m, variant, rules, ext)
            equal((states, examples), (static["пересечение при О1"], []))
    old, ban = rules["обязательство"], rules["ограничение"]
    equal(p.overlaps(old, {**ban, "запретить изменение": "Примечание"}), [])
    equal(p.overlaps(old, {**ban, "если": {"Выдан": 1}}), [])
    with rejected("Проверка неполна"):
        p.overlaps(old, {"запретить изменение": POINT, "если": {"Оплачен": 1}})
    print(variant, "— описания, две пробы перенаправления, неполные и изменённые условия проверены.")
    return result["предмет"]


def authority(source, subject, policy):
    variant = subject["предприятие"]
    chief, deputy, party = (policy[x] for x in ("согласующий", "проверяющий", "от имени"))
    with a.registry(source, subject, policy) as (m, change):
        expected = {chief: (policy["назначение"], None)}
        if variant == "Б":
            expected[deputy] = ("Н-Б", "Р-Б")
        equal(a.principals(m, change, a.NOW), expected)
        for actor in (subject["автор команды"], "Диспетчер", "Администратор", "Заведующий"):
            with rejected("Нет полномочия"):
                a.approve(m, change, subject, actor, party, a.NOW)
        with rejected("Другое предприятие"):
            a.approve(m, change, subject, chief, "Другое", a.NOW)
        substitute = deepcopy(subject)
        substitute["предложение"]["текст"] = "Любое исключение допустимо."
        with rejected("Другое предложение"):
            a.approve(m, change, substitute, chief, party, a.NOW)
        if variant == "А":
            with rejected("Нет полномочия"):
                a.approve(m, change, subject, deputy, party, a.NOW)
        equal(members(m, a.DOCS), [])
        doc = a.approve(m, change, subject, chief, party, a.NOW)
        saved = a.verify(m, doc, subject, a.NOW)
        equal((saved[a.POST], saved[a.RULE], saved[a.BASIS]),
              (policy["назначение"], policy["требование"], None))
        for mismatch in (substitute, {**subject, "содержание дополнения": "другой SQL"}):
            with rejected("Изменилось предложение"):
                a.verify(m, doc, mismatch, a.NOW)
        # Старая запись решения сохраняется, но её нельзя предъявить по другой редакции.
        with m.change():
            a.record(m, "Т2", a.RULES, {key: m.read(policy["требование"], key)
                                       for key in (a.PARTY, a.POST, a.CMD, a.RELEASE, a.EDITION)})
            write(m, REDIRECT, a.CURRENT, "Т2")
        with rejected("Повторите проверку"):
            a.verify(m, doc, subject, a.NOW)
        equal(m.read(doc, a.RULE), policy["требование"])
    with a.registry(source, subject, policy) as (m, change):
        doc = a.approve(m, change, subject, chief, party, a.NOW)
        with m.change():
            write(m, REDIRECT, a.PROMISE, subject["предложение"]["текст"])
        with rejected("Изменились исходные условия"):
            a.verify(m, doc, subject, a.NOW)
    print(variant, "— проверены назначение, участник, предприятие, содержание и редакция.")


def delegation(source, subject, policy):
    chief, deputy, party = (policy[x] for x in ("согласующий", "проверяющий", "от имени"))

    def fresh():
        return a.registry(source, subject, policy)

    with fresh() as (m, change):
        equal(a.principals(m, change, "2026-08-09 23:59"), {chief: ("Н-Б", None)})
        equal(a.principals(m, change, "2026-08-10 00:00")[deputy], ("Н-Б", "Р-Б"))
        with rejected("Нет полномочия"):
            a.approve(m, change, subject, deputy, party, "2026-08-17 00:00")
        with m.change():
            m.put("Р-Б", a.REVOKED, "2026-08-10 11:29")
        with rejected("Нет полномочия"):
            a.approve(m, change, subject, deputy, party, a.NOW)
        equal(members(m, a.DOCS), [])
    with fresh() as (m, change):
        doc = a.approve(m, change, subject, deputy, party, a.NOW)
        with m.change():
            m.put("Р-Б", a.REVOKED, "2026-08-10 11:31")
        later = "2026-08-10 12:00"
        equal(a.principals(m, change, later), {chief: ("Н-Б", None)})
        equal(a.verify(m, doc, subject, later)[a.BASIS], "Р-Б")
        with m.change():
            m.put(doc, a.CANCELLED, "2026-08-10 11:40")
        with rejected("Нет действующего решения"):
            a.verify(m, doc, subject, later)
    with fresh() as (m, change):
        with m.change():
            write(m, "Р-Б", a.BY, "Администратор")
        with rejected("Нет полномочия"):
            a.approve(m, change, subject, deputy, party, a.NOW)
    changed = {**subject, "содержание дополнения": "другое"}
    with rejected("другому изменению"), a.registry(source, changed, policy):
        raise AssertionError("Распоряжение подменено")
    print("Б — проверены срок, предмет, лицо, передавшее право, отзыв и отмена решения.")


if __name__ == "__main__":
    policies = load(p.DEMO)
    with TemporaryDirectory() as tmp:
        for v in ("А", "Б"):
            folder = Path(tmp) / v
            assemble(folder, v)
            path = folder / BASE
            offer = compatibility(path, v)
            authority(path, offer, policies[v])
            if v == "Б":
                delegation(path, offer, policies[v])
            with rejected("Чужое требование"), a.registry(path, offer, policies["А" if v == "Б" else "Б"]):
                raise AssertionError("Чужой регламент принят")
    print("Обе поставки проверены. Рабочие установки не изменялись.")
