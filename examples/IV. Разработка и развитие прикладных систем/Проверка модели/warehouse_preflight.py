"""Часть X. Сопоставить обязательство и запрет без установки дополнения.

python -B warehouse_preflight.py --static
python -B warehouse_preflight.py --demo
"""

import argparse
from dataclasses import asdict, dataclass
from itertools import product
import json
from pathlib import Path
from shutil import copyfile, copytree, ignore_patterns
import sqlite3
from tempfile import TemporaryDirectory

import _supply_paths
from check_warehouse_cells import ADDITIONS, program
from self_description import require
from storage import members
import warehouse_consent as consent
from warehouse_modules import (COMMANDS, EXPECTED, MODULE, NUMBER, ORIGIN, PROMISE, REFUSAL,
                               RELEASES, SUPPLIER, TARGET, TEST, TEXT, execute, releases, signature)
from warehouse_orders import BASE, ISSUED, ORDERS, POINT, POINTS, load, opened, point
from warehouse_supplies import PROGRAMS, assemble, source_file


DATA = Path(__file__).resolve().parent / "Проверка обязательства"
RULES = DATA / "Условия.json"
DEMO = DATA / "Учебные полномочия.json"
STORED = "Размещён"
TEMP = "Проба.sqlite"


def overlaps(promise, restriction):
    """Гарантия относится к смене значения на другое действующее значение."""
    grant, deny = promise["если"], restriction["если"]
    for condition in (grant, deny):
        require(condition.keys() <= {ISSUED, STORED} and
                all(type(v) is int and v in (0, 1) for v in condition.values()),
                "Неизвестное условие. Проверка неполна")
    if promise["разрешить изменение"] != restriction["запретить изменение"]:
        return []
    result = []
    for issued, stored in product((0, 1), repeat=2):
        state = {ISSUED: issued, STORED: stored}
        if grant.items() <= state.items() and deny.items() <= state.items():
            result.append(state)
    return result


@dataclass(frozen=True)
class Witness:
    order: str
    source: str
    destination: str
    number: int
    issued: int


@dataclass(frozen=True)
class Extension:
    folder: Path
    packet: dict
    slot: str
    site: str
    number: str
    addresses: tuple
    worker: tuple
    setup: tuple

    def contents(self):
        """Выпуск одного номера с изменёнными правилами уже другой предмет решения."""
        return {p.name: p.read_text(encoding="utf-8-sig")
                for p in self.folder.iterdir() if p.suffix in (".json", ".py", ".sql")}


def extension(variant):
    # Два способа запуска и два формата перечня ячеек из третьего опыта.
    if variant == "А":
        folder = ADDITIONS / variant / "cells_a"
        addresses = load(folder / "Ячейки.json")
        worker, setup = ("-m", "cells_a"), ("--new", TEMP)
    else:
        folder = ADDITIONS / variant / "Ячейки"
        addresses = load(folder / "проба.json")["ячейки"]
        worker, setup = ("Ячейки/cells.py",), ("--db", TEMP, "--setup")
    files = [load(path) for path in folder.glob("*.json")]
    packet, = [x for x in files if isinstance(x, dict) and "выпуск" in x]
    category, = packet["категории"]
    props = packet["свойства"]
    slot, = [p for p, types in props.items() if types == [ORDERS, category]]
    site, = [p for p, types in props.items() if types == [category, POINTS]]
    number, = [p for p, types in props.items() if types == [category, "Целые"]]
    return Extension(folder, packet, slot, site, number, tuple((point(k), n) for k, n in addresses),
                     worker, setup)


def candidates(m, addresses):
    """В этом опыте все пункты действуют. Размещение пока только предполагается."""
    points = members(m, POINTS)
    require(all(site in points and type(n) is int for site, n in addresses),
            "В дополнении указан неизвестный адрес")
    for order in members(m, ORDERS):
        old, issued = m.read(order, POINT), m.read(order, ISSUED)
        require(old in points and issued in (0, 1), "Неясны пункт или состояние заказа")
        for (site, number), new in product(addresses, points):
            if old == site and new != old:
                yield Witness(order, old, new, number, issued)


def inspect(m, variant, rules, ext):
    """Только чтение. Изменение О1 → О2 пока предложение."""
    binding = rules["поставки"][variant]
    old, ban, new = (rules[k] for k in ("обязательство", "ограничение", "предложение"))
    cmd = rules["команда"]
    versions = releases(m)
    require(m.fits(cmd, COMMANDS) and signature(m, POINT) == (ORDERS, POINTS),
            "Нет ожидаемой команды или назначения пункта")
    release = m.read(cmd, ORIGIN)
    require(release == binding["источник"] and release in versions and
            set(ext.packet["требует"]) <= set(versions) and binding["дополнение"] not in versions,
            "Проверьте исходный состав поставки и зависимости")
    require(m.read(cmd, TARGET) == old["разрешить изменение"] == POINT and
            m.read(cmd, PROMISE) == old["текст"] and
            old["если"] == {m.read(cmd, TEST): m.read(cmd, EXPECTED)} == {ISSUED: 0},
            "Действующая команда или текст обещания изменились. Нужна новая формализация")
    require(ext.slot == binding["место"] and ext.packet["выпуск"] == binding["дополнение"],
            "Ограничение описано для другого дополнения")
    affected = [c for c in members(m, COMMANDS) if m.read(c, TARGET) == ban["запретить изменение"]]
    require(affected == [cmd], "Изменился состав затронутых команд. Проверка неполна")
    require(new["разрешить изменение"] == POINT and new["редакция"] != old["редакция"],
            "Не указано изменение именно этого обязательства")
    fingerprint = consent.digest(ext.contents())
    require(fingerprint == binding["содержание"],
            "Изменился состав дополнения. Перепроверьте описание ограничения")
    subject = {
        "предприятие": variant, "команда": cmd, "источник": release,
        "автор команды": m.read(release, SUPPLIER), "состав": versions,
        "исходные выпуски": consent.digest([m.read(r, TEXT) for r in versions]),
        "дополнение": ext.packet["выпуск"], "содержание дополнения": fingerprint,
        "кому": rules["кому"], "обязательство": old, "предложение": new,
        "ограничение": ban, "место": ext.slot,
    }
    states = overlaps(old, ban)
    cases = list(candidates(m, ext.addresses))
    examples = [w for w in cases if {ISSUED: w.issued, STORED: 1} in states]
    return subject, states, examples, overlaps(new, ban)


def check_original_fields(m):
    """Известный формат исходной поставки. У нового формата надо выяснить смысл полей."""
    for category, expected in (
        (COMMANDS, {ORIGIN, TARGET, TEST, EXPECTED, REFUSAL, PROMISE}),
        (RELEASES, {MODULE, SUPPLIER, TEXT, NUMBER}),
    ):
        actual = {p for p, in m.rows("SELECT p FROM assignment WHERE c=?", category)}
        require(actual == expected, f"Изменились свойства категории «{category}»")


def command(path, cmd, w, ext, placed):
    """Отказ триггера отличаем от ошибки запуска. Временную копию можно менять."""
    with opened(path) as m:
        require(m.read(w.order, POINT) == w.source and m.read(w.order, ISSUED) == w.issued,
                "Иные начальные данные")
        if ext:
            cell = m.read(w.order, ext.slot)
            if placed:
                require(cell and (m.read(cell, ext.site), m.read(cell, ext.number))
                        == (w.source, w.number), "Размещение не воспроизведено")
            else:
                require(not cell, "Размещение осталось")
        before = tuple(m.db.iterdump())
        try:
            execute(m, cmd, w.order, w.destination)
        except sqlite3.IntegrityError as error:
            require(tuple(m.db.iterdump()) == before, "После отказа изменились данные")
            return str(error)
        require(m.read(w.order, POINT) == w.destination, "Команда не изменила пункт")
        return None


def replay(folder, source, ext, cmd, cases):
    """Проверяем фактическую потерю возможности независимо от списка найденных пересечений."""
    for name in PROGRAMS:
        copyfile(source_file(name), folder / name)
    copyfile(source, folder / BASE)
    copytree(ext.folder, folder / ext.folder.name, ignore=ignore_patterns("__pycache__"))
    program(folder, *ext.worker, *ext.setup)
    work = folder / "Вызов.sqlite"
    lost = []
    for w in cases:
        if w.issued:
            continue
        copyfile(folder / BASE, work)
        require(command(work, cmd, w, None, False) is None, "Отказ ещё до дополнения")
        args = (w.order, w.source.removeprefix("Пункт."), str(w.number))
        for step in ("до", "в ячейке", "после"):
            copyfile(folder / TEMP, work)
            if step != "до":
                program(folder, *ext.worker, "--db", work, "--place", *args)
            if step == "после":
                program(folder, *ext.worker, "--db", work, "--extract", *args)
            error = command(work, cmd, w, ext, step == "в ячейке")
            if error is not None:
                lost.append((w, step, error))
    return lost


def observe(source, variant):
    """Два известных интерфейса кладовщика. Условия О1, О2 и описание запрета не используем."""
    ext = extension(variant)
    with opened(source, readonly=True) as m:
        cmd, = [c for c in members(m, COMMANDS) if m.read(c, TARGET) == POINT]
        require((m.read(cmd, TEST), m.read(cmd, EXPECTED)) == (ISSUED, 0),
                "Другая область исходной команды")
        cases = list(candidates(m, ext.addresses))
        text = m.read(cmd, PROMISE)
    with TemporaryDirectory() as tmp:
        lost = replay(Path(tmp), source, ext, cmd, cases)
    return {"текст из поставки": text, "команда": cmd,
            "новые отказы": [dict(asdict(w), этап=stage, причина=msg) for w, stage, msg in lost]}


def explain_demo(source, subject, policy):
    with consent.registry(source, subject, policy) as (m, change):
        eligible = consent.principals(m, change, consent.NOW)
        checker = m.read(change, consent.CHECKER)
        actor = checker if checker in eligible else policy["согласующий"]
        doc = consent.approve(m, change, subject, actor, policy["от имени"], consent.NOW)
        proof = consent.verify(m, doc, subject, "2026-08-10 12:00")
        return {"вправе": eligible, "поручено проверить": checker, "код решения": doc,
                "учебное решение": proof, "основания": policy}


def review(source, variant, *, static=False, demo=False, raw=False):
    before = source.read_bytes()
    if raw:
        report = observe(source, variant)
        require(before == source.read_bytes(), "Изменилась исходная установка")
        return {"склад": variant, **report}
    rules = load(RULES)
    ext = extension(variant)
    with opened(source, readonly=True) as m:
        subject, states, examples, proposed = inspect(m, variant, rules, ext)
        check_original_fields(m)
    report = {
        "предмет": subject, "идентификатор предмета": consent.digest(subject),
        "пересечение при О1": states, "примеры": [asdict(w) for w in examples],
        "пересечение при О2": proposed,
        "полномочия в исходной поставке": "нет сведений о согласующем",
        "до решения": "приостановить" if states else "нет пересечения в проверенной области",
    }
    if not static:
        observed = observe(source, variant)
        actual = observed["новые отказы"]
        require([{k: v for k, v in row.items() if k != "причина"} for row in actual] ==
                [dict(asdict(w), этап="в ячейке") for w in examples] and
                all("подтвердите извлечение" in row["причина"].lower() for row in actual) and
                consent.digest(ext.contents()) == subject["содержание дополнения"],
                "Описание и фактический результат расходятся. Проверка остановлена")
        report["новые отказы"] = actual
    if demo and states and not proposed:
        report["учебный пример"] = explain_demo(source, subject, load(DEMO)[variant])
    require(before == source.read_bytes(), "Исходная установка изменилась. Повторите проверку")
    return report


def describe(states):
    return " или ".join(", ".join(f"{p} = {v}" for p, v in row.items()) for row in states) or "нет"


def show(report):
    if "предмет" not in report:
        print(f'Склад {report["склад"]}. {report["текст из поставки"]}')
        for row in report["новые отказы"]:
            print(f'  {row["order"]}, {row["этап"]}. Прежде выполнено. Теперь — {row["причина"]}')
        return
    s = report["предмет"]
    print(f'Склад {s["предприятие"]}. {s["источник"]} → {s["дополнение"]}. '
          f'Поставщик команды «{s["команда"]}» — {s["автор команды"]}.')
    print("  Пересечение условий при О1 —", describe(report["пересечение при О1"]))
    for w in report["примеры"]:
        start, end = (w[key].removeprefix("Пункт.") for key in ("source", "destination"))
        print(f'  {w["order"]}, {start} № {w["number"]} → {end}. '
              'Обещано выполнить, требуется отказать.')
    if "новые отказы" in report:
        print("  Подтверждено на копиях —", len(report["новые отказы"]))
    print("  Пересечение при предложенной О2 —", describe(report["пересечение при О2"]))
    print("  По данным поставки —", report["полномочия в исходной поставке"])
    print("  Установка —", report["до решения"])
    if example := report.get("учебный пример"):
        print("  Учебные назначения. Вправе согласовать —", ", ".join(example["вправе"]))
        doc = example["учебное решение"]
        basis = [doc[consent.RULE], doc[consent.POST], doc[consent.BASIS]]
        print(f'  {doc[consent.AT]}, {doc[consent.AUTHOR]} от имени «{doc[consent.PARTY]}». '
              f'{doc[consent.SCOPE]} — ' + " → ".join(filter(None, basis)))


def run(supplies=None, *, static=False, demo=False, raw=False):
    results = []
    with TemporaryDirectory() as tmp:
        for variant in ("А", "Б"):
            folder = (supplies or Path(tmp)) / ("Склад " + variant)
            if not supplies:
                assemble(folder, variant)
            else:
                for name in PROGRAMS:
                    require((folder / name).read_text(encoding="utf-8-sig") ==
                            (source_file(name)).read_text(encoding="utf-8-sig"),
                            f"Другая программа в поставке {variant} — {name}")
            report = review(folder / BASE, variant, static=static, demo=demo, raw=raw)
            show(report)
            results.append(report)
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Проверить обязательство перед диспетчером")
    parser.add_argument("--supplies", type=Path, help="каталог с обеими исходными поставками")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--raw", action="store_true", help="только пробы на копиях без новых описаний")
    mode.add_argument("--static", action="store_true", help="не исполнять дополнения даже на копиях")
    parser.add_argument("--demo", action="store_true", help="отдельно разыграть учебные согласования")
    parser.add_argument("--report", type=Path, help="новый файл JSON для протокола")
    args = parser.parse_args()
    if args.raw and args.demo:
        parser.error("В режиме --raw не используем учебные назначения")
    try:
        reports = run(args.supplies, static=args.static, demo=args.demo, raw=args.raw)
    except (OSError, ValueError, KeyError, sqlite3.Error) as error:
        parser.error(f"Проверка остановлена — {error}")
    if args.report:
        with args.report.open("x", encoding="utf-8") as output:
            json.dump(reports, output, ensure_ascii=False, indent=2)
            output.write("\n")
