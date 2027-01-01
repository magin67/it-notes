"""Время в контексте свойства. Два самостоятельных опыта, обе базы в памяти."""

from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import _value_paths
from classification import Classification
from team import iso_day
from universe import ANY, NORM, Universe

AS_OF = ("2026-06-27 12:00", "2026-07-01 12:00", "2026-07-03 09:59", "2026-07-03 10:00")
STOCK_DAYS = ("2026-06-30", "2026-07-01", "2026-07-14", "2026-07-15")
GUEST_MODES = ("Редакция целиком", "История границ", "Ошибка без снятия")


def minute(value):
    """Фиксированная точность и одна местная шкала во всём примере."""
    try:
        if len(value) == 16 and datetime.fromisoformat(value).isoformat(" ", "minutes") == value:
            return value
    except (ValueError, TypeError):
        pass
    raise ValueError("Укажите местное время в формате ГГГГ-ММ-ДД ЧЧ:ММ")


@dataclass(frozen=True)
class Group:
    bounds: tuple[int, ...]
    floor: int | None
    band: str | None
    pct: int | None
    rule: str | None

    @property
    def discount(self):
        return "—" if self.pct is None else f"{self.pct} %"


@dataclass(frozen=True)
class Guest:
    years: int | None
    edition: str | None
    full: Group
    changes: Group
    mistake: Group
    problem: str

    def variants(self):
        return zip(GUEST_MODES, (self.full, self.changes, self.mistake))


@dataclass(frozen=True)
class Stock:
    day: str
    common: int | None
    private: int | None
    active: tuple[int, ...]
    by_assignment: int | None
    by_activity: int | None
    chosen: int | None


class Temporal:
    def __init__(self):
        self.guests = Classification()
        self.db = self.guests.db
        self.db.executescript(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))
        self.stock = Universe()

    def close(self):
        self.guests.close()
        self.stock.close()

    def thresholds(self, rule_day, known):
        """Сначала ограничиваем видимость по обеим датам, потом ищем последнее."""
        params = dict(day=iso_day(rule_day), known=minute(known))
        row = self.db.execute("""
            SELECT id FROM edition WHERE effective <= :day AND recorded <= :known
            ORDER BY effective DESC, recorded DESC LIMIT 1
        """, params).fetchone()
        edition = row[0] if row else None
        full = dict(self.db.execute("""
            SELECT years, band FROM edition_bound WHERE edition=? ORDER BY years
        """, (edition,)))

        def snapshot(skip_removals):
            # В ошибочном варианте выбрасываем снятия ДО выбора последней записи.
            return dict(self.db.execute("""
                WITH ranked AS (
                    SELECT years, band, ROW_NUMBER() OVER (
                        PARTITION BY years ORDER BY effective DESC, recorded DESC
                    ) AS n
                    FROM bound_change
                    WHERE effective <= :day AND recorded <= :known
                      AND (:skip = 0 OR band IS NOT NULL)
                )
                SELECT years, band FROM ranked WHERE n=1 AND band IS NOT NULL ORDER BY years
            """, dict(params, skip=skip_removals)))

        return edition, full, snapshot(False), snapshot(True)

    def guest(self, person, age_day, rule_day, known):
        """Возраст берём из анкеты. Группу для У1 определяем по выбранной редакции."""
        if not person:
            raise ValueError("Укажите гостя")
        row = self.guests.team.report(age_day, person)[0]
        age = row["years"]
        edition, full, changes, mistake = self.thresholds(rule_day, known)
        rates = {b: (r, p) for b, r, p in self.db.execute(
            "SELECT band, rule, pct FROM rates WHERE service='У1'")}

        def choose(bounds):
            floor = max((x for x in bounds if age is not None and x <= age), default=None)
            band = bounds.get(floor)
            rule, pct = rates.get(band, (None, None))
            return Group(tuple(bounds), floor, band, pct, rule)

        actual = choose(full)
        if age is None:
            problem = "Нет даты рождения" if not row["birth"] else "До рождения"
        elif not edition:
            problem = "Нет редакции"
        elif actual.floor is None:
            problem = "Нет границы"
        elif actual.rule is None:
            problem = "Нет правила скидки"
        else:
            problem = ""
        return Guest(age, edition, actual, choose(changes), choose(mistake), problem)

    def set_common(self, qty):
        """Изменить июльскую общую норму в опыте 11. Историю ввода здесь не ведём."""
        if qty is None:
            raise ValueError("Нужна числовая норма")
        self.stock.set_rule("2026-07-01", "Т1", NORM, ANY, None, qty)

    def warehouse(self, day):
        """Сравниваем назначения и накопление единиц активности по номеру правила."""
        answer = self.stock.one(day, "Т1", NORM, "Северный")
        rows = self.stock.db.execute("""
            WITH rules AS (
                SELECT Код, Склад, Значение, Начало, Конец FROM Сроки
                WHERE Владелец='Т1' AND Свойство='Норма'
                  AND Склад IN ('*', 'Северный') AND Действует=1
            ), events AS (
                SELECT Код, Начало AS День, 1 AS Изменение FROM rules
                UNION ALL
                SELECT Код, Конец, -1 FROM rules WHERE Конец IS NOT NULL
            ), balances AS (
                SELECT Код, SUM(Изменение) AS Активность FROM events
                WHERE День<=? GROUP BY Код
            )
            SELECT Код, Склад, Значение FROM rules JOIN balances USING (Код)
            WHERE Активность=1 ORDER BY Код
        """, (day,)).fetchall()
        by_store = {r["Склад"]: r for r in rows}
        common = by_store[ANY]["Значение"] if ANY in by_store else None
        exact = by_store.get("Северный")
        selected = exact or by_store.get(ANY)
        return Stock(day, common, exact["Значение"] if exact else None,
                     tuple(r["Код"] for r in rows), answer.value,
                     selected["Значение"] if selected else None, selected["Код"] if selected else None)


if __name__ == "__main__":
    with closing(Temporal()) as model:
        names = model.guests.bands()
        for known in AS_OF[2:]:
            g = model.guest("Ф1", "2026-07-01", "2026-07-01", known)
            print("Ф1, 1 июля, записи по", known, "редакция", g.edition)
            for mode, value in g.variants():
                print(mode, value.bounds, "→", value.floor, names.get(value.band, "—"), value.discount)
        for day in STOCK_DAYS:
            item = model.warehouse(day)
            print(day, item.active, "→", item.by_assignment, item.by_activity, f"Р{item.chosen}")
