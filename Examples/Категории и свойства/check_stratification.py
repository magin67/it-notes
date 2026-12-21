"""Опыт 18. Как новое условие влияет на прежнюю команду перенаправления.

Описания уровней написаны вручную. Каждый опыт создаёт отдельную базу в памяти.
"""

import sqlite3
import unittest


WAREHOUSE = """
CREATE TABLE Покупатели (Код TEXT PRIMARY KEY NOT NULL);
CREATE TABLE Заказы (
    Код TEXT PRIMARY KEY NOT NULL,
    Покупатель TEXT NOT NULL REFERENCES Покупатели,
    Примечание TEXT NOT NULL DEFAULT '',
    Выдан INTEGER NOT NULL DEFAULT 0 CHECK (Выдан IN (0, 1))
);
INSERT INTO Покупатели VALUES ('Ф1');
"""

DELIVERY = """
CREATE TABLE Пункты (Код TEXT PRIMARY KEY NOT NULL);
INSERT INTO Пункты VALUES ('П1'), ('П2');
ALTER TABLE Покупатели ADD COLUMN Предпочтение TEXT REFERENCES Пункты;
ALTER TABLE Заказы ADD COLUMN Пункт TEXT REFERENCES Пункты;
"""

# Команда службы доставки одинакова во всех вариантах. В ней ещё нет сведений о ячейках.
REDIRECT = "UPDATE Заказы SET Пункт = ? WHERE Код = ?"

STORAGE = """
CREATE TABLE Ячейки (
    Пункт TEXT NOT NULL REFERENCES Пункты,
    Номер INTEGER NOT NULL,
    PRIMARY KEY (Пункт, Номер)
);
INSERT INTO Ячейки VALUES ('П1', 7), ('П2', 7);
CREATE UNIQUE INDEX ЗаказИПункт ON Заказы (Код, Пункт);
CREATE TABLE Размещения (
    Заказ TEXT PRIMARY KEY NOT NULL,
    Пункт TEXT NOT NULL,
    Номер INTEGER NOT NULL,
    FOREIGN KEY (Пункт, Номер) REFERENCES Ячейки (Пункт, Номер),
    {order_key}
);
INSERT INTO Размещения VALUES ('З1', 'П1', 7);
"""

# Три альтернативных ограничения на одну и ту же таблицу размещений.
ORDER_KEYS = {
    "separate": "FOREIGN KEY (Заказ) REFERENCES Заказы (Код)",
    "cascade": "FOREIGN KEY (Заказ, Пункт) REFERENCES Заказы (Код, Пункт) ON UPDATE CASCADE",
    "restrict": "FOREIGN KEY (Заказ, Пункт) REFERENCES Заказы (Код, Пункт) ON UPDATE RESTRICT",
}


class Stratification(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.execute("PRAGMA foreign_keys = ON")
        self.assertEqual(self.db.execute("PRAGMA foreign_keys").fetchone(), (1,))
        self.db.executescript(WAREHOUSE)
        self.db.executescript(DELIVERY)
        for order, point in (("З1", "П1"), ("З2", "П2")):
            self.db.execute("UPDATE Покупатели SET Предпочтение = ? WHERE Код = 'Ф1'", (point,))
            self.db.execute("""
                INSERT INTO Заказы (Код, Покупатель, Пункт)
                SELECT ?, Код, Предпочтение FROM Покупатели WHERE Код = 'Ф1'
            """, (order,))
        self.db.commit()

    def add_storage(self, mode):
        self.db.executescript(STORAGE.format(order_key=ORDER_KEYS[mode]))
        self.assertEqual(self.location(), ("П1", "П1", 7))

    def location(self):
        return self.db.execute("""
            SELECT з.Пункт, р.Пункт, р.Номер
            FROM Заказы з LEFT JOIN Размещения р ON р.Заказ = з.Код
            WHERE з.Код = 'З1'
        """).fetchone()

    def pending(self, point):
        return [r[0] for r in self.db.execute("""
            SELECT Код FROM Заказы WHERE Пункт = ? AND Выдан = 0 ORDER BY Код
        """, (point,))]

    def test_preference_fills_new_orders_only(self):
        self.assertEqual(self.pending("П1"), ["З1"])
        self.assertEqual(self.pending("П2"), ["З2"])
        self.db.execute("UPDATE Заказы SET Выдан = 1 WHERE Код = 'З1'")
        self.assertEqual(self.pending("П1"), [])

    def test_redirect_before_storage(self):
        self.db.execute(REDIRECT, ("П2", "З1"))
        self.assertEqual(self.pending("П2"), ["З1", "З2"])

    def test_separate_keys_allow_different_points(self):
        self.add_storage("separate")
        self.db.execute(REDIRECT, ("П2", "З1"))
        self.assertEqual(self.location(), ("П2", "П1", 7))
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_cascade_changes_the_recorded_location(self):
        self.add_storage("cascade")
        self.db.execute(REDIRECT, ("П2", "З1"))
        self.assertEqual(self.location(), ("П2", "П2", 7))
        self.assertEqual(self.db.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_cascade_without_matching_number_fails(self):
        self.add_storage("cascade")
        self.db.execute("DELETE FROM Ячейки WHERE Пункт = 'П2' AND Номер = 7")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(REDIRECT, ("П2", "З1"))
        self.assertEqual(self.location(), ("П1", "П1", 7))

    def test_restrict_requires_release(self):
        self.add_storage("restrict")
        self.db.execute("UPDATE Заказы SET Примечание = 'До обеда' WHERE Код = 'З1'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute(REDIRECT, ("П2", "З1"))
        self.assertEqual(self.location(), ("П1", "П1", 7))
        note = self.db.execute("SELECT Примечание FROM Заказы WHERE Код = 'З1'").fetchone()
        self.assertEqual(note, ("До обеда",))
        self.assertEqual(self.pending("П1"), ["З1"])
        # Кладовщик подтвердил, что забрал заказ из ячейки.
        self.db.execute("DELETE FROM Размещения WHERE Заказ = 'З1'")
        self.db.execute(REDIRECT, ("П2", "З1"))
        self.assertEqual(self.location(), ("П2", None, None))
        self.assertEqual(self.pending("П2"), ["З1", "З2"])

    def test_restrict_rejects_storage_at_the_wrong_point(self):
        self.add_storage("restrict")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE Размещения SET Пункт = 'П2' WHERE Заказ = 'З1'")


if __name__ == "__main__":
    unittest.main()
