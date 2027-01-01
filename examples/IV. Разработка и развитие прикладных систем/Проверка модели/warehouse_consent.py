"""Часть X. Согласование исключения. Учебный реестр на копии МКС в памяти.

Назначения и распоряжения поступают от предприятия отдельно от дополнения.
Лицо и время обращения сообщает среда. Функции установки здесь нет.
"""

from contextlib import closing, contextmanager
from hashlib import sha256
import json

import _supply_paths
from self_description import Model, require
from storage import members
from warehouse_modules import COMMANDS, ORIGIN, PROMISE, RELEASES, TEXT, releases
from warehouse_orders import opened


ORG, PEOPLE = "Предприятия", "Участники согласования"
POSTS, RULES = "Назначения согласующих", "Требования согласования"
CHANGES, GRANTS, DOCS = "Изменения обязательств", "Распоряжения о передаче права", "Согласования"
CURRENT, RULE = "Действующее требование", "По какому требованию"
PARTY, CMD, RELEASE, EDITION = "От имени", "Команда обязательства", "Выпуск команды", "Редакция обязательства"
POST, MANAGER, CHECKER = "Основание назначения", "Кто назначен", "Кому поручено проверить"
SCOPE, CONTENT = "Какое изменение", "Состав изменения"
BY, TO = "Кто передал право", "Кому передано право"
START, END, REVOKED = "Действует с", "Действует до", "Отозвано с"
AUTHOR, AT, BASIS, CANCELLED = "Кто решил", "Когда решил", "По распоряжению", "Отменено с"
NOW = "2026-08-10 11:30"


def encode(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


def digest(value):
    return sha256(encode(value).encode("utf-8")).hexdigest()


def schema(m):
    for category in (ORG, PEOPLE, POSTS, RULES, CHANGES, GRANTS, DOCS):
        m.category(category)
    for field, kind, *owners in (
        (CURRENT, RULES, COMMANDS), (RULE, RULES, CHANGES, DOCS),
        (PARTY, ORG, POSTS, RULES, GRANTS, DOCS), (CMD, COMMANDS, RULES),
        (RELEASE, RELEASES, RULES), (EDITION, "Строки", RULES),
        (POST, POSTS, RULES, DOCS), (MANAGER, PEOPLE, POSTS), (CHECKER, PEOPLE, CHANGES),
        (SCOPE, CHANGES, GRANTS, DOCS), (CONTENT, "Строки", CHANGES),
        (BY, PEOPLE, GRANTS), (TO, PEOPLE, GRANTS), (START, "Строки", GRANTS),
        (END, "Строки", GRANTS), (REVOKED, "Строки", GRANTS), (AUTHOR, PEOPLE, DOCS),
        (AT, "Строки", DOCS), (BASIS, GRANTS, DOCS), (CANCELLED, "Строки", DOCS),
    ):
        m.prop(field, field, kind)
        for owner in owners:
            m.assign(owner, field)


def record(m, ref, category, fields):
    m.register(ref, category)
    for field, value in fields.items():
        m.put(ref, field, value)


@contextmanager
def registry(source, subject, policy):
    """Вводим исходные, уже проверенные за пределами опыта назначения. Одно предприятие."""
    m = Model()
    with closing(m.db):
        with opened(source, readonly=True) as original:
            original.db.backup(m.db)
        cmd, party = subject["команда"], policy["от имени"]
        rule, post = policy["требование"], policy["назначение"]
        manager, checker = policy["согласующий"], policy["проверяющий"]
        change = "И-" + subject["предприятие"]
        require((policy["команда"], policy["источник"], policy["обязательство"]) ==
                (cmd, m.read(cmd, ORIGIN), subject["обязательство"]["редакция"]) and
                m.read(cmd, PROMISE) == subject["обязательство"]["текст"] and
                policy["предприятие"] == subject["предприятие"], "Чужое требование")
        with m.change():
            schema(m)
            m.register(party, ORG)
            for actor in {manager, checker, subject["автор команды"], "Диспетчер",
                          "Заведующий", "Администратор"}:
                m.register(actor, PEOPLE)
            record(m, post, POSTS, {PARTY: party, MANAGER: manager})
            record(m, rule, RULES, {PARTY: party, CMD: cmd, POST: post,
                                     RELEASE: policy["источник"], EDITION: policy["обязательство"]})
            m.put(cmd, CURRENT, rule)
            record(m, change, CHANGES, {RULE: rule, CONTENT: encode(subject), CHECKER: checker})
            if grant := policy.get("распоряжение"):
                require(grant["изменение"] == change and grant["предмет"] == digest(subject),
                        "Распоряжение относится к другому изменению")
                record(m, grant["код"], GRANTS, {
                    PARTY: grant["от имени"], BY: grant["кто"], TO: grant["кому"],
                    SCOPE: grant["изменение"], START: grant["с"], END: grant["до"]})
        yield m, change


def principals(m, change, at):
    """Кто вправе дать согласие и на каком основании. Одно исходное назначение."""
    rule = m.read(change, RULE)
    post, cmd, party = (m.read(rule, p) for p in (POST, CMD, PARTY))
    require(m.read(cmd, CURRENT) == rule and m.read(cmd, ORIGIN) == m.read(rule, RELEASE),
            "Требование или выпуск сменились. Повторите проверку")
    require(m.read(post, PARTY) == party, "Назначение другого предприятия")
    manager = m.read(post, MANAGER)
    result = {manager: (post, None)}
    for ref in members(m, GRANTS):
        if (m.read(ref, SCOPE) == change and m.read(ref, PARTY) == party and
                m.read(ref, BY) == manager and m.read(ref, START) <= at < m.read(ref, END) and
                (not m.read(ref, REVOKED) or at < m.read(ref, REVOKED))):
            who = m.read(ref, TO)
            require(who not in result, "В опыте нужно одно основание на участника")
            result[who] = (post, ref)
    return result


def check_subject(m, subject):
    versions = releases(m)
    require(versions == subject["состав"] and
            digest([m.read(v, TEXT) for v in versions]) == subject["исходные выпуски"] and
            m.read(subject["команда"], PROMISE) == subject["обязательство"]["текст"],
            "Изменились исходные условия. Повторите проверку")


def approve(m, change, subject, actor, party, at):
    """Решение о точном предложении, а не о праве устанавливать любые дополнения."""
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        require(m.read(change, CONTENT) == encode(subject), "Другое предложение")
        check_subject(m, subject)
        rule = m.read(change, RULE)
        require(m.read(rule, PARTY) == party, "Другое предприятие")
        rights = principals(m, change, at)
        require(actor in rights, "Нет полномочия на согласование")
        post, grant = rights[actor]
        doc = "Решение-" + subject["предприятие"]
        record(m, doc, DOCS, {SCOPE: change, RULE: rule, AUTHOR: actor, PARTY: party,
                              AT: at, POST: post})
        if grant:
            m.put(doc, BASIS, grant)
    return doc


def verify(m, doc, subject, at):
    """Повторная проверка до установки. Само дополнение здесь не применяется."""
    change, rule, when = (m.read(doc, p) for p in (SCOPE, RULE, AT))
    require(m.read(change, CONTENT) == encode(subject), "Изменилось предложение")
    check_subject(m, subject)
    require(when <= at and (not m.read(doc, CANCELLED) or at < m.read(doc, CANCELLED)),
            "Нет действующего решения")
    require(m.read(change, RULE) == rule and m.read(doc, PARTY) == m.read(rule, PARTY),
            "Решение по другому требованию")
    rights = principals(m, change, when)
    require(rights.get(m.read(doc, AUTHOR)) == (m.read(doc, POST), m.read(doc, BASIS)),
            "Не подтверждено основание на момент решения")
    return {field: m.read(doc, field) for field in (SCOPE, RULE, PARTY, AUTHOR, AT, POST, BASIS)}
