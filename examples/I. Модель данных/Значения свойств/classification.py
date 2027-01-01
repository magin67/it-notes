"""Опыт 12. Два способа получить группу гостя. По группе находим скидку услуги."""

from collections import defaultdict
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import _value_paths
from team import Team

AGE, LIST = "По возрасту", "По списку"
DAYS = ("2026-06-30", "2026-07-01", "2026-07-02")


@dataclass(frozen=True)
class Result:
    person: str
    years: int | None
    by_age: str | None
    draft: tuple[str, ...]
    band: str | None
    rule: str | None
    pct: int | None
    problem: str = ""

    @property
    def discount(self):
        return "—" if self.pct is None else f"{self.pct} %"


class Classification:
    def __init__(self):
        # Свой экземпляр той же учебной базы, что и в заметках 5 и 6.
        self.team = Team()
        self.db = self.team.db
        self.db.executescript(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))

    def close(self):
        self.team.close()

    def bands(self):
        return dict(self.db.execute("SELECT id, label FROM age_band ORDER BY lower_bound"))

    def services(self):
        return [r[0] for r in self.db.execute("SELECT id FROM service ORDER BY id")]

    def assign(self, person, bands):
        """Заменить строки одного гостя в черновике. Пустой список снимает назначения."""
        with self.db:
            if not self.db.execute("SELECT 1 FROM person WHERE id=?", (person,)).fetchone():
                raise ValueError("Нет такой анкеты")
            self.db.execute("DELETE FROM draft WHERE person=?", (person,))
            self.db.executemany("INSERT INTO draft VALUES (?,?)", [(person, b) for b in bands])

    def report(self, day, source, service):
        if source not in (AGE, LIST):
            raise ValueError("Выберите способ определения группы")
        if service not in self.services():
            raise ValueError("Нет такой услуги")
        assigned = defaultdict(list)
        for person, band in self.db.execute("SELECT person, band FROM draft ORDER BY person, band"):
            assigned[person].append(band)
        rates = {b: (r, p) for b, r, p in self.db.execute(
            "SELECT band, rule, pct FROM rates WHERE service=?", (service,))}
        result = []
        # Начинаем со всех анкет, включая отсутствующих в черновике.
        for row in self.team.report(day):
            draft = tuple(assigned[row["id"]])
            band = rule = pct = None
            problem = ""
            if row["birth"] and row["birth"] > day:
                problem = "До рождения"
            elif source == AGE:
                band = row["band_id"]
                if band is None:
                    problem = "Нет даты рождения" if row["birth"] is None else "Нет границы"
            elif len(draft) == 1:
                band = draft[0]
            else:
                problem = "Две группы" if draft else "Нет в списке"
            if band is not None:
                rule, pct = rates[band]
                if rule is None:
                    problem = "Нет правила скидки"
            result.append(Result(row["id"], row["years"], row["band_id"], draft,
                                 band, rule, pct, problem))
        return result

    def rules(self, service):
        return self.db.execute("""
            SELECT d.rule, d.pct, COALESCE(b.label, 'Все группы') AS label
            FROM discount d LEFT JOIN age_band b ON b.id=d.band
            WHERE service=? ORDER BY d.rule
        """, (service,)).fetchall()

    def banks(self):
        return self.db.execute("SELECT * FROM bank_check ORDER BY id").fetchall()

    def set_bank(self, owner, code):
        """Карточка остаётся в списке даже после очистки кода."""
        with self.db:
            self.db.execute("""
                INSERT INTO bank_card VALUES (?,?)
                ON CONFLICT(owner) DO UPDATE SET code=excluded.code
            """, (owner, (code or "").strip() or None))

    def remove_bank(self, owner):
        with self.db:
            self.db.execute("DELETE FROM bank_card WHERE owner=?", (owner,))


if __name__ == "__main__":
    with closing(Classification()) as model:
        names = model.bands()
        for day, source, service in ((DAYS[0], AGE, "У1"), (DAYS[1], AGE, "У1"),
                                     (DAYS[1], LIST, "У2"), (DAYS[1], AGE, "У3")):
            print(day, source, service)
            for x in model.report(day, source, service):
                print(x.person, names.get(x.band, "—"), x.discount, x.rule or x.problem)
        print("Банки без кода", [r["id"] for r in model.banks() if r["missing"]])
