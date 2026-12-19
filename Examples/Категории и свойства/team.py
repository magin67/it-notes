"""Состав команды. SQLite в памяти, весь пример заново создаётся при запуске.

python team.py                         # два дня рядом
python team.py --day 2026-07-01 --limit 15
python team_window.py                  # интерактивный вариант
"""

import argparse
from contextlib import closing
from datetime import date
from pathlib import Path
import sqlite3

QUERY = Path(__file__).with_name("membership.sql").read_text(encoding="utf-8-sig")
START = "2026-06-30"
SEXES = ("Мужской", "Женский")
FILTERS = {
    "male": "Мужской пол по анкете",
    "in_city": "Живут в Ижевске",
    "junior": "Младшая группа",
    "listed": "В заявке",
    "daily": "Состав по возрасту на день",
    "recorded": "Состав по сроку",
    "fixed": "Состав по возрасту на старте",
    "violation": "Нарушение условия возраста",
}


def iso_day(value):
    """Единственный формат для сравнения дат в SQL."""
    try:
        if date.fromisoformat(value).isoformat() == value:
            return value
    except (TypeError, ValueError):
        pass
    raise ValueError("Нужна существующая дата в формате ГГГГ-ММ-ДД")


def yes_no(value):
    return {1: "да", 0: "нет", None: "?"}[value]


class Team:
    """Один турнир. Заявка относится ко всему турниру, интервал хранится отдельно от возраста."""

    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            PRAGMA foreign_keys = ON;
            CREATE TABLE person (
                id TEXT PRIMARY KEY NOT NULL,
                birth TEXT,
                sex TEXT CHECK (sex IN ('Мужской', 'Женский'))
            );
            CREATE TABLE residence (
                person TEXT NOT NULL REFERENCES person(id),
                since TEXT NOT NULL,
                city TEXT,
                PRIMARY KEY (person, since)
            );
            CREATE TABLE age_band (
                id TEXT PRIMARY KEY NOT NULL,
                label TEXT NOT NULL,
                lower_bound INTEGER UNIQUE NOT NULL CHECK (lower_bound >= 0)
            );
            CREATE TABLE application (
                person TEXT PRIMARY KEY NOT NULL REFERENCES person(id),
                until_day TEXT
            );
            INSERT INTO person VALUES
                ('Ф1', '2012-07-01', 'Мужской'),
                ('Ф2', '2013-04-15', 'Женский'),
                ('Ф3', NULL, NULL),
                ('Ф4', '2012-07-02', 'Мужской');
            INSERT INTO residence VALUES
                ('Ф1', '2026-06-01', 'Ижевск'),
                ('Ф2', '2026-06-01', 'Ижевск'),
                ('Ф2', '2026-07-01', 'Сарапул'),
                ('Ф4', '2026-06-01', 'Сарапул');
            INSERT INTO age_band VALUES
                ('junior', 'Младшая', 0), ('senior', 'Старшая', 14);
            INSERT INTO application(person) VALUES ('Ф1'), ('Ф3'), ('Ф4');
        """)
        self.issue_terms()

    def close(self):
        self.db.close()

    @property
    def limit(self):
        return self.db.execute("SELECT lower_bound FROM age_band WHERE id='senior'").fetchone()[0]

    def set_limit(self, years):
        if type(years) is not int or not 1 <= years <= 99:
            raise ValueError("Возрастная граница должна быть целым числом от 1 до 99")
        with self.db:
            self.db.execute("UPDATE age_band SET lower_bound=? WHERE id='senior'", (years,))

    def report(self, day, person=None):
        """Срез без записи. Все карточки или один указанный владелец."""
        params = dict(day=iso_day(day), start=START, person=person)
        rows = self.db.execute(QUERY, params).fetchall()
        if person is not None and not rows:
            raise ValueError(f"Нет карточки {person}")
        return rows

    def members(self, field, day):
        """Подтверждённые участники и отдельно те, по кому не хватает сведений."""
        if field not in FILTERS:
            raise ValueError("Неизвестный способ отбора")
        rows = self.report(day)
        return ([r["id"] for r in rows if r[field] == 1],
                [r["id"] for r in rows if r[field] is None])

    def edit(self, person, *, birth, sex, listed):
        """Исправление анкеты и состава заявки. Исправление даты не переоформляет срок."""
        if birth is not None:
            iso_day(birth)
        if sex is not None and sex not in SEXES:
            raise ValueError("Используйте значение из списка или оставьте поле пустым")
        with self.db:
            cur = self.db.execute("UPDATE person SET birth=?, sex=? WHERE id=?", (birth, sex, person))
            if not cur.rowcount:
                raise ValueError(f"Нет карточки {person}")
            if listed:
                self.db.execute("INSERT OR IGNORE INTO application(person) VALUES (?)", (person,))
            else:
                self.db.execute("DELETE FROM application WHERE person=?", (person,))

    def move(self, person, day, city):
        """Смена города с указанного дня. Пустое значение означает, что город неизвестен."""
        with self.db:
            self.db.execute("""
                INSERT INTO residence VALUES (?, ?, ?)
                ON CONFLICT(person, since) DO UPDATE SET city=excluded.city
            """, (person, iso_day(day), city or None))

    def issue_terms(self):
        """Явное решение на начало турнира. В учебной базе заменяет все прежние сроки."""
        limit = self.limit
        with self.db:
            for r in self.report(START):
                if not r["listed"]:
                    continue
                until = None
                if r["junior_at_start"]:
                    born = date.fromisoformat(r["birth"])
                    year = born.year + limit
                    try:
                        until = born.replace(year=year)
                    except ValueError:
                        # В невисокосном году считаем годовщиной 29 февраля первое марта.
                        until = date(year, 3, 1)
                    until = until.isoformat()
                self.db.execute("UPDATE application SET until_day=? WHERE person=?", (until, r["id"]))


def print_report(model, day):
    print(f"\n{day}   Младшая группа до {model.limit} лет   Начало {START}")
    print("Кто  Лет  Группа    Город      Заявка   На день   По сроку   На старте   Срок до")
    for r in model.report(day):
        age = r["years"] if r["years"] is not None else ("—" if r["birth"] else "?")
        print(f"{r['id']:<4} {age!s:>3}  {r['band'] or '—':<9} {r['city'] or '—':<10} "
              f"{yes_no(r['listed']):<8} {yes_no(r['daily']):<9} {yes_no(r['recorded']):<10} "
              f"{yes_no(r['fixed']):<11} {r['until_day'] or '—'}")
    for field in ("male", "in_city", "junior", "violation"):
        included, unknown = model.members(field, day)
        print(f"  {FILTERS[field]} — {', '.join(included) or 'никого'}"
              + (f"   Нет данных по {', '.join(unknown)}" if unknown else ""))


def main():
    parser = argparse.ArgumentParser(description="Сравнить три способа определения состава команды.")
    parser.add_argument("--day", type=iso_day, action="append", help="ГГГГ-ММ-ДД, можно повторять")
    parser.add_argument("--limit", type=int, default=14, help="Новая граница возраста")
    parser.add_argument("--issue", action="store_true", help="Переоформить сроки после изменения границы")
    args = parser.parse_args()
    with closing(Team()) as team:
        try:
            team.set_limit(args.limit)
        except ValueError as exc:
            parser.error(str(exc))
        if args.issue:
            team.issue_terms()
        for day in args.day or [START, "2026-07-01"]:
            print_report(team, day)
        note = "Сроки рассчитаны заново." if args.issue else "Сохранены исходные сроки."
        print(f"\n? — ответ неизвестен. День окончания в срок не входит. {note}")


if __name__ == "__main__":
    main()
