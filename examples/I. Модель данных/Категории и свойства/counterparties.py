"""Контрагенты. Обе стороны регистра, свойства роли и данные владельца."""

from contextlib import closing
from datetime import date
from pathlib import Path
import sqlite3


class Counterparties:
    """Отдельная база в памяти для одного опыта."""

    def __init__(self):
        if sqlite3.sqlite_version_info < (3, 31, 0):
            raise RuntimeError("Для вычисляемых колонок требуется SQLite 3.31 или новее")
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        script = Path(__file__).with_name("counterparties.sql")
        self.db.executescript(script.read_text(encoding="utf-8-sig"))

    def close(self):
        self.db.close()

    def owners(self):
        return dict(self.db.execute("SELECT Ссылка, Представление FROM Владельцы ORDER BY Ссылка"))

    def firms(self):
        return dict(self.db.execute("""
            SELECT Ссылка, Наименование FROM Организации JOIN Фирмы ON Ссылка = Организация
            ORDER BY Ссылка
        """))

    def lookup(self, owner, firm):
        """Свойство владельца в контексте фирмы. Отсутствие значения не создаёт запись."""
        row = self.db.execute("""
            SELECT Контрагент FROM КонтрагентВладельца WHERE Владелец=? AND Фирма=?
        """, (owner, firm)).fetchone()
        return row[0] if row else None

    def key(self, ref):
        """Обратное обращение по ссылке из пространства значений категории."""
        row = self.db.execute("""
            SELECT Владелец, Фирма FROM ЗначенияКатегории WHERE Контрагент=?
        """, (ref,)).fetchone()
        if row is None:
            raise ValueError(f"Нет контрагента {ref}")
        return tuple(row)

    def register(self, owner, firm):
        """Повторный ввод существующей пары возвращает выданную ей ссылку."""
        existing = self.lookup(owner, firm)
        if existing is not None:
            return existing
        # Один сеанс без удаления карточек. Ссылки выдаём последовательно.
        with self.db:
            self.db.execute("""
                INSERT INTO Контрагенты (Ссылка, Владелец, Фирма)
                SELECT 'К' || (1 + coalesce(max(CAST(substr(Ссылка, 2) AS INTEGER)), 0)), ?, ?
                FROM Контрагенты
            """, (owner, firm))
        return self.lookup(owner, firm)

    def cards(self):
        return self.db.execute("SELECT * FROM Карточки ORDER BY Ссылка").fetchall()

    def counts(self, firm=None):
        """Число ссылок роли и число разных владельцев в том же списке."""
        return tuple(self.db.execute("""
            SELECT count(*), count(DISTINCT Владелец) FROM ЗначенияКатегории
            WHERE :firm IS NULL OR Фирма = :firm
        """, {"firm": firm}).fetchone())

    def fields(self, ref):
        """Поле → (источник значения, значение)."""
        return {name: (source, value) for name, source, value in self.db.execute(
            "SELECT Поле, Источник, Значение FROM Свойства WHERE Контрагент=? ORDER BY Поле", (ref,)
        )}

    def specific(self, ref):
        # В опыте есть по одному дополнительному полю у каждой ветви.
        return dict(self.db.execute("""
            SELECT п.Поле, з.Значение FROM ДопустимыеПоля п
            LEFT JOIN ЗначенияРоли з USING (Контрагент, Поле)
            WHERE п.Контрагент=?
        """, (ref,)))

    def edit_owner(self, owner, name, detail, site=None):
        with self.db:
            self._write_owner(owner, name, detail, site)

    def edit_role(self, ref, presentation, limit, specific=None):
        with self.db:
            self._write_role(ref, presentation, limit, specific)

    def save_card(self, ref, *, name, detail, site, presentation, limit, specific):
        """Изменения обеих частей карточки либо проходят вместе, либо откатываются."""
        owner, _ = self.key(ref)
        with self.db:
            self._write_owner(owner, name, detail, site)
            self._write_role(ref, presentation, limit, specific)

    def _write_owner(self, owner, name, detail, site):
        """Изменение общей карточки владельца видно во всех его ролях."""
        name = name.strip()
        if not name:
            raise ValueError("Заполните имя владельца")
        if owner.startswith("О"):
            cur = self.db.execute("UPDATE Организации SET Наименование=?, Отрасль=? WHERE Ссылка=?",
                                  (name, detail or None, owner))
            if site:
                self.db.execute("INSERT OR REPLACE INTO Сайты VALUES (?, ?)", (owner, site))
            else:
                self.db.execute("DELETE FROM Сайты WHERE Организация=?", (owner,))
        else:
            if detail:
                try:
                    detail = date.fromisoformat(detail).isoformat()
                except ValueError:
                    raise ValueError("Дата рождения вводится в формате ГГГГ-ММ-ДД") from None
            cur = self.db.execute("UPDATE Физлица SET ФИО=?, ДатаРождения=? WHERE Ссылка=?",
                                  (name, detail or None, owner))
        if cur.rowcount != 1:
            raise ValueError(f"Нет владельца {owner}")

    def _write_role(self, ref, presentation, limit, specific):
        """None возвращает представление владельца или снимает назначение лимита."""
        if limit is not None and (type(limit) is not int or not 0 <= limit < 2**63):
            raise ValueError("Укажите целый неотрицательный лимит или оставьте поле пустым")
        cur = self.db.execute("UPDATE Контрагенты SET СвоёПредставление=? WHERE Ссылка=?",
                              (presentation, ref))
        if cur.rowcount != 1:
            raise ValueError(f"Нет контрагента {ref}")
        if limit is None:
            self.db.execute("DELETE FROM Лимиты WHERE Контрагент=?", (ref,))
        else:
            self.db.execute("INSERT OR REPLACE INTO Лимиты VALUES (?, ?)", (ref, limit))
        for field, value in (specific or {}).items():
            if value is None:
                if field not in self.specific(ref):
                    raise ValueError("Свойство неприменимо к этому контрагенту")
                self.db.execute("DELETE FROM ЗначенияРоли WHERE Контрагент=? AND Поле=?", (ref, field))
            else:
                self.db.execute("INSERT OR REPLACE INTO ЗначенияРоли VALUES (?, ?, ?)", (ref, field, value))


def show(model):
    print("Контрагент  Владелец  Фирма     Представление        Источник  Лимит")
    for row in model.cards():
        print(f"{row['Ссылка']:<11} {row['Владелец']:<9} {row['ИмяФирмы']:<9} "
              f"{row['Представление']:<20} {row['Источник']:<9} "
              f"{row['Лимит'] if row['Лимит'] is not None else '—'}")
    refs, owners = model.counts()
    print(f"Контрагентов — {refs}. Разных владельцев в списке — {owners}.")


if __name__ == "__main__":
    with closing(Counterparties()) as model:
        show(model)
        for firm, title in model.firms().items():
            refs, owners = model.counts(firm)
            print(f"Только «{title}» — контрагентов {refs}, разных владельцев {owners}.")
        ref = model.lookup("О17", "О1")
        print("\nСобственные свойства по категориям владельцев")
        for card in model.cards():
            for field, value in model.specific(card["Ссылка"]).items():
                print(card["Ссылка"], field, "—", value or "не задано")
        print(f"\nО17, О1 → {ref}     {ref} → {', '.join(model.key(ref))}")
        model.edit_role("К2", "Вектор для Беты", 250)
        model.edit_owner("О17", "Вектор Плюс", "Торговля", "vector.example")
        model.edit_role("К1", None, 120)
        print("\nПосле переименования владельца, задания своего представления К2 и смены лимита К1")
        show(model)
        for ref in ("К1", "К2"):
            print(ref, "получает отрасль от", *model.fields(ref)["Отрасль"])
        model.edit_role("К2", None, 250)
        print("\nК2 снова берёт представление у владельца. Ищем контрагента Ф17 для Беты")
        print("До регистрации —", model.lookup("Ф17", "О2") or "нет значения")
        print("Выдана ссылка", model.register("Ф17", "О2"))
        show(model)
