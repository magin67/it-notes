"""Часть X. Установка описаний в базу первой версии склада.

Ссылки на категории, свойства и команды общие для всех выпусков.
Поддержаны хранимые свойства с пустым контекстом и команды, которые
по равенству одного целого показателя изменяют одно свойство владельца.
"""

import json

import _warehouse_paths
from self_description import require
from storage import members


RELEASES = "Выпуски"
COMMANDS = "Прикладные команды"
ORIGIN = "Выпуск описания"
SUPPLIER = "Поставщик выпуска"
MODULE = "Модуль выпуска"
TEXT = "Текст выпуска"
NUMBER = "Очередь установки"
VIA = "Через свойство"
INITIAL = "Источник при заполнении"
TARGET = "Изменяемое свойство"
TEST = "Проверяемое свойство"
EXPECTED = "Требуемое значение"
REFUSAL = "Причина отказа"
PROMISE = "Обязательство"


def setup(m):
    """Эти средства одинаковы у поставщика, службы и следующего разработчика."""
    with m.change():
        m.category(RELEASES)
        m.category(COMMANDS)
        for prop, result, owners in (
            (MODULE, "Строки", [RELEASES]), (SUPPLIER, "Строки", [RELEASES]),
            (TEXT, "Строки", [RELEASES]), (NUMBER, "Целые", [RELEASES]),
            (ORIGIN, RELEASES, ["Категории", "Свойства", COMMANDS]),
            (VIA, "Свойства", ["Свойства"]), (INITIAL, "Свойства", ["Свойства"]),
            (TARGET, "Свойства", [COMMANDS]), (TEST, "Свойства", [COMMANDS]),
            (EXPECTED, "Целые", [COMMANDS]), (REFUSAL, "Строки", [COMMANDS]),
            (PROMISE, "Строки", [COMMANDS]),
        ):
            m.prop(prop, prop, result)
            for category in owners:
                m.assign(category, prop)


def releases(m):
    return sorted(members(m, RELEASES), key=lambda r: m.read(r, NUMBER))


def signature(m, prop):
    """В этом формате у свойства ровно одно назначение с пустым контекстом."""
    owners = m.rows("SELECT c, ctx_type FROM assignment WHERE p=?", prop)
    require(len(owners) == 1 and owners[0][1] == "Пустой контекст",
            f"Проверьте назначение свойства «{prop}»")
    return owners[0][0], m.attr(prop, "С.Тип")


def install(m, packet):
    """Один выпуск за транзакцию. Нельзя подменить им уже принятое описание."""
    fields = {"выпуск", "модуль", "поставщик", "требует", "категории", "свойства"}
    require(fields <= packet.keys() <= fields | {"заполнение", "команды"},
            "Проверьте состав выпуска")
    version, module = packet["выпуск"], packet["модуль"]
    text = json.dumps(packet, sort_keys=True, ensure_ascii=False)
    with m.change():
        m.db.execute("BEGIN IMMEDIATE")
        current = releases(m)
        if version in current:
            require(m.read(version, TEXT) == text, f"Изменён текст принятого выпуска {version}")
            return False
        require(all(m.read(r, MODULE) != module for r in current),
                f"Для модуля «{module}» нужен переход между версиями")
        for other in packet["требует"]:
            require(other in current, f"Для {version} нужен выпуск {other}")

        def check_input(item):
            source = m.read(item, ORIGIN)
            require(not source or source == version or source in packet["требует"],
                    f"Не указана зависимость от {source} для «{item}»")

        def free(item):
            require(isinstance(item, str) and item.strip(), "Пустая ссылка")
            require(not m.rows("SELECT 1 FROM ref WHERE id=?", item), f"Ссылка «{item}» уже занята")

        free(version)
        m.register(version, RELEASES)
        m.put(version, MODULE, module)
        m.put(version, SUPPLIER, packet["поставщик"])
        m.put(version, NUMBER, len(current) + 1)
        m.put(version, TEXT, text)
        for category in packet["категории"]:
            free(category)
            m.category(category)
            m.put(category, ORIGIN, version)
        for prop, (owner, result) in packet["свойства"].items():
            free(prop)
            for category in (owner, result):
                require(m.fits(category, "Категории"), f"Нет категории «{category}»")
                check_input(category)
            m.prop(prop, prop, result)
            m.assign(owner, prop)
            m.put(prop, ORIGIN, version)

        for prop, (via, source) in packet.get("заполнение", {}).items():
            require(prop in packet["свойства"], "Менять чужое заполнение нельзя")
            owner, result = signature(m, prop)
            check_input(via)
            check_input(source)
            middle, output = signature(m, via)
            require(middle == owner and signature(m, source) == (output, result),
                    f"Не согласованы типы при заполнении «{prop}»")
            m.put(prop, VIA, via)
            m.put(prop, INITIAL, source)

        for cmd, spec in packet.get("команды", {}).items():
            free(cmd)
            require(spec.keys() == {"изменить", "условие", "отказ", "обязательство"},
                    f"Проверьте описание команды «{cmd}»")
            target = spec["изменить"]
            test, expected = spec["условие"]
            check_input(target)
            check_input(test)
            owner, _ = signature(m, target)
            require(signature(m, test) == (owner, "Целые"), "Проверьте тип условия команды")
            m.register(cmd, COMMANDS)
            for prop, value in ((TARGET, target), (TEST, test), (EXPECTED, expected),
                                (PROMISE, spec["обязательство"]), (REFUSAL, spec["отказ"]),
                                (ORIGIN, version)):
                m.put(cmd, prop, value)
    return True


def write(m, ref, prop, value):
    """Запись внутри транзакции вызывающей стороны."""
    m.check_context(ref, prop, "()")
    require(m.fits(value, m.attr(prop, "С.Тип")), f"Недопустимое значение «{value}» для «{prop}»")
    m.db.execute("""INSERT INTO fact (x,p,ctx,v) VALUES (?,?,'()',?)
                    ON CONFLICT(x,p,ctx) DO UPDATE SET v=excluded.v""", (ref, prop, value))


def add(m, ref, category, values):
    """Копируем предложенные значения только при создании объекта."""
    m.register(ref, category)
    for prop, value in values.items():
        write(m, ref, prop, value)
    for (prop,) in m.rows("""SELECT a.p FROM assignment a JOIN fact f ON f.x=a.p
                             WHERE a.c=? AND f.p=?""", category, VIA):
        if prop not in values:
            source = m.read(ref, m.read(prop, VIA))
            if source is not None:
                value = m.read(source, m.read(prop, INITIAL))
                if value is not None:
                    write(m, ref, prop, value)


def execute(m, command, ref, value):
    """Условие и запись выполняем под одной блокировкой записи."""
    with m.db:
        m.db.execute("BEGIN IMMEDIATE")
        require(m.fits(command, COMMANDS), f"Не установлена команда «{command}»")
        target = m.read(command, TARGET)
        require(m.fits(ref, signature(m, target)[0]), f"Неизвестный владелец «{ref}»")
        actual = m.read(ref, m.read(command, TEST))
        require(actual is not None, "Нет сведений для проверки условия")
        require(actual == m.read(command, EXPECTED), m.read(command, REFUSAL))
        write(m, ref, target, value)
