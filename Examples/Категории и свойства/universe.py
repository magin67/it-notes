"""Универсум, общее значение и исключения. Все данные живут в памяти."""

from dataclasses import dataclass
from itertools import groupby
from pathlib import Path
import sqlite3

from analytics import day_iso

ANY = "*"
EMPTY = object()
FIRST = "2026-06-01"
NORM, LOT, COPIES = "Норма", "Партия", "Копии"
PRODUCTS = "Товары"
NO_PRIORITY, WEIGHTS, ORDER = "Без приоритета", "По весам", "По порядку"
STORE, METHOD = "Склад", "Способ"


@dataclass(frozen=True)
class Policy:
    """Способ выбора между правилами, оставшимися после сравнения областей."""
    mode: str = NO_PRIORITY
    store_weight: int = 5
    method_weight: int = 3
    first: str = STORE

    def __post_init__(self):
        if self.mode not in (NO_PRIORITY, WEIGHTS, ORDER) or self.first not in (STORE, METHOD):
            raise ValueError("Проверьте способ выбора и порядок атрибутов")
        for weight in (self.store_weight, self.method_weight):
            if type(weight) is not int or not 0 <= weight <= 999:
                raise ValueError("Вес должен быть целым числом от 0 до 999")

    def rank(self, rule):
        store = int(rule["Где"] not in (ANY, ""))
        method = int(rule["Как"] not in (ANY, ""))
        if self.mode == WEIGHTS:
            return (store * self.store_weight + method * self.method_weight,)
        if self.mode == ORDER:
            return (store, method) if self.first == STORE else (method, store)
        return ()


DEFAULT_POLICY = Policy()


def check_day(day):
    if day_iso(day) < FIRST:
        raise ValueError("Начало опыта — 1 июня 2026 года")
    return day


def owner_code(owner):
    if owner is None:
        return ""
    if owner not in ("Т1", "Т2"):
        raise ValueError("Укажите товар или отсутствие владельца")
    return owner


@dataclass(frozen=True)
class Answer:
    owner: str | None
    prop: str
    warehouse: str | None
    method: str | None
    matches: tuple[int, ...]
    scores: tuple[tuple[int, tuple[int, ...]], ...]
    winners: tuple[tuple[int, int | None], ...]

    @property
    def comparison(self):
        def label(code, rank):
            return f"Р{code} ({', '.join(map(str, rank))})" if rank else f"Р{code}"
        return ", ".join(label(code, rank) for code, rank in self.scores) or "—"

    @property
    def status(self):
        if not self.winners:
            return "Нет правила"
        if len({v for _, v in self.winners}) > 1:
            return "Коллизия"
        return "Пусто" if self.winners[0][1] is None else "Задано"

    @property
    def value(self):
        return self.winners[0][1] if self.status == "Задано" else None

    @property
    def result(self):
        if self.status == "Коллизия":
            return "Коллизия"
        return str(self.value) if self.status == "Задано" else self.status

    @property
    def sources(self):
        return ", ".join(f"Р{k}" for k, _ in self.winners) or "—"


def narrower(a, b):
    """Точное условие уточняет ANY. Все переданные строки подходят одному входу."""
    dims = ("Где", "Как")
    return (all(a[k] == b[k] or b[k] == ANY for k in dims)
            and any(a[k] != b[k] for k in dims))


def resolve(key, group, policy):
    owner, prop, warehouse, method = key
    rules = [r for r in group if r["Код"] is not None]
    maximal = [r for r in rules if not any(narrower(other, r) for other in rules)]
    # Даже нулевой вес не отменяет исключение. Сравниваем только оставшиеся правила.
    scores = tuple((r["Код"], policy.rank(r)) for r in maximal)
    best = max((rank for _, rank in scores), default=())
    winners = tuple((r["Код"], r["Значение"]) for r, (_, rank) in zip(maximal, scores)
                    if rank == best)
    return Answer(owner or None, prop, warehouse or None, method or None,
                  tuple(r["Код"] for r in rules), scores, winners)


class Universe:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))

    def close(self):
        self.db.close()

    def policies(self, day):
        """Настройка общая для всех значений категории, которой назначено свойство."""
        rows = self.db.execute("""
            SELECT Категория, Свойство, Режим, ВесСклада, ВесСпособа, Первый
            FROM СрокиВыбора WHERE Начало<=? AND (Конец IS NULL OR Конец>?)
        """, (check_day(day), day))
        return {(r[0], r[1]): Policy(*r[2:]) for r in rows}

    def set_policy(self, day, category, prop, policy):
        if (category, prop) != (PRODUCTS, LOT):
            raise ValueError("В этом опыте две аналитики есть только у партии товара")
        with self.db:
            self.db.execute("""
                INSERT INTO НастройкиВыбора VALUES (?,?,?,?,?,?,?)
                ON CONFLICT (Категория, Свойство, Начало) DO UPDATE SET
                    Режим=excluded.Режим, ВесСклада=excluded.ВесСклада,
                    ВесСпособа=excluded.ВесСпособа, Первый=excluded.Первый
            """, (category, prop, check_day(day), policy.mode, policy.store_weight,
                  policy.method_weight, policy.first))

    def open_store(self, name, day):
        if not isinstance(name, str) or not name.strip() or name.strip() == ANY:
            raise ValueError("Нужно название конкретного склада")
        with self.db:
            self.db.execute("INSERT INTO Склады VALUES (?,?)", (name.strip(), check_day(day)))

    def stores(self, day):
        return [r[0] for r in self.db.execute(
            "SELECT Склад FROM Склады WHERE Открыт<=? ORDER BY rowid", (check_day(day),))]

    def methods(self):
        return [r[0] for r in self.db.execute("SELECT Способ FROM Способы ORDER BY rowid")]

    def active(self, day, owner, prop):
        return self.db.execute("""
            SELECT * FROM Сроки WHERE Владелец=? AND Свойство=? AND Действует=1
            AND Начало<=? AND (Конец IS NULL OR Конец>?) ORDER BY Код
        """, (owner_code(owner), prop, check_day(day), day)).fetchall()

    def _conditions(self, day, owner, prop, warehouse, method, *, rule):
        code = owner_code(owner)
        if not self.db.execute("SELECT 1 FROM Назначения WHERE Владелец=? AND Свойство=?",
                               (code, prop)).fetchone():
            raise ValueError("Свойство неприменимо к владельцу")
        for field, value, used, allowed in (
                ("Склад", warehouse, prop != COPIES, self.stores(day)),
                ("Способ", method, prop == LOT, self.methods())):
            if not used and value is not None:
                raise ValueError(f"{field} здесь неприменим")
            if used and value not in allowed and not (rule and value == ANY):
                raise ValueError(f"Проверьте поле «{field}»")
        return code, prop, warehouse or "", method or ""

    def set_rule(self, day, owner, prop, warehouse, method, value, *, stop=False):
        """None при активном правиле — явно выбранное пустое значение."""
        key = self._conditions(check_day(day), owner, prop, warehouse, method, rule=True)
        if value is not None and (type(value) is not int or not 0 <= value <= 999999):
            raise ValueError("Введите целое число от 0 до 999 999")
        if stop and value is not None:
            raise ValueError("При прекращении значение не вводится")
        with self.db:
            self.db.execute("""
                INSERT INTO Правила (Владелец, Свойство, Склад, Способ, Начало, Действует, Значение)
                VALUES (?,?,?,?,?,?,?)
                ON CONFLICT (Владелец, Свойство, Склад, Способ, Начало)
                DO UPDATE SET Действует=excluded.Действует, Значение=excluded.Значение
            """, (*key, day, int(not stop), value))

    def report(self, day, owner=None, prop=ANY, *, warehouse=ANY, method=ANY):
        """Селекторы относятся к отчёту. ANY по владельцу перечисляет только товары."""
        check_day(day)
        if EMPTY in (owner, prop, warehouse, method):
            return []
        policies = self.policies(day)
        rows = self.db.execute("""
            SELECT к.Владелец, к.Свойство, к.Склад, к.Способ, к.Категория, п.Код,
                   п.Склад AS Где, п.Способ AS Как, п.Значение
            FROM Ключи к LEFT JOIN Сроки п ON к.Владелец=п.Владелец AND к.Свойство=п.Свойство
              AND п.Склад IN (к.Склад, '*') AND п.Способ IN (к.Способ, '*')
              AND п.Действует=1 AND п.Начало<=:day AND (п.Конец IS NULL OR :day<п.Конец)
            WHERE к.СДаты<=:day
              AND (к.Владелец=:owner OR (:owner='*' AND к.Владелец<>''))
              AND (:prop='*' OR к.Свойство=:prop)
              AND (:warehouse='*' OR к.Склад=:warehouse)
              AND (:method='*' OR к.Способ=:method)
            ORDER BY к.Владелец, к.Свойство, к.Склад, к.Способ, п.Код
        """, {"day": day, "owner": ANY if owner == ANY else owner_code(owner),
              "prop": prop, "warehouse": warehouse, "method": method})
        answers = []
        for key, group in groupby(rows, lambda r: r[:5]):
            owner, prop, store, channel, category = key
            policy = policies.get((category, prop), DEFAULT_POLICY)
            answers.append(resolve((owner, prop, store, channel), group, policy))
        return answers

    def one(self, day, owner, prop, warehouse=None, method=None):
        """Для одного ответа требуются все применимые конкретные значения."""
        _, _, store, channel = self._conditions(check_day(day), owner, prop, warehouse, method,
                                                rule=False)
        return self.report(day, owner, prop, warehouse=store, method=channel)[0]


if __name__ == "__main__":
    demo = Universe()
    try:
        for day in ("2026-06-30", "2026-07-01", "2026-07-15"):
            print("На дату", day)
            for row in demo.report(day, "Т1", NORM):
                print(row.warehouse, row.result, row.sources)
        day = "2026-07-01"
        demo.open_store("Речной", day)
        for owner in ("Т1", "Т2"):
            answer = demo.one(day, owner, NORM, "Речной")
            print(owner, "Речной", answer.result, answer.sources)
        for action in ("Исходно", "Исключение", "Отмена"):
            if action == "Исключение":
                demo.set_rule(day, "Т1", LOT, "Северный", "Самовывоз", 20)
            elif action == "Отмена":
                demo.set_rule(day, "Т1", LOT, "Северный", "Самовывоз", None, stop=True)
            answer = demo.one(day, "Т1", LOT, "Северный", "Самовывоз")
            print(action, answer.result, answer.sources)
        print("Товары · Партия · Северный · Самовывоз")
        for policy in (DEFAULT_POLICY, Policy(WEIGHTS, 5, 3), Policy(WEIGHTS, 3, 5),
                       Policy(WEIGHTS, 5, 5), Policy(ORDER, first=STORE), Policy(ORDER, first=METHOD)):
            demo.set_policy(day, PRODUCTS, LOT, policy)
            answer = demo.one(day, "Т1", LOT, "Северный", "Самовывоз")
            detail = {WEIGHTS: f"{policy.store_weight} и {policy.method_weight}",
                      ORDER: f"сначала «{policy.first}»"}.get(policy.mode, "")
            print(policy.mode, detail, "·", answer.comparison, "→", answer.result, answer.sources)
    finally:
        demo.close()
