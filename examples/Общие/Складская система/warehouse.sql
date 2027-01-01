-- Дополнение к пустым таблицам опыта 24. Одна принятая команда даёт один
-- проведённый документ. Номер регистрации задаёт порядок фиксации в этой базе.
CREATE TABLE Документы (
    Регистрация INTEGER PRIMARY KEY,
    Ссылка TEXT NOT NULL UNIQUE REFERENCES ref,
    ЗаписаноUTC TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now')),
    Команда TEXT NOT NULL UNIQUE,
    Операция TEXT NOT NULL CHECK (Операция IN ('Приход','Фасовка','Продажа','Исправление')),
    Дата TEXT NOT NULL REFERENCES ref,
    Фасовка TEXT NOT NULL REFERENCES ref,
    Количество INTEGER NOT NULL CHECK (typeof(Количество) = 'integer' AND Количество > 0),
    Автор TEXT NOT NULL,
    Основание TEXT NOT NULL,
    Исправляет TEXT UNIQUE REFERENCES Документы(Ссылка),
    CHECK ((Операция = 'Исправление') = (Исправляет IS NOT NULL))
);

ALTER TABLE Движения ADD COLUMN Регистрация INTEGER NOT NULL REFERENCES Документы;
ALTER TABLE Движения ADD COLUMN Строка INTEGER NOT NULL CHECK (Строка > 0);
CREATE UNIQUE INDEX ПоДокументу ON Движения (Регистрация, Строка);

-- Оба направления чтения должны давать одну дату действия.
CREATE TRIGGER СверитьДату BEFORE INSERT ON Движения
WHEN NOT EXISTS (
    SELECT 1 FROM Документы д JOIN field а ON а.x = д.Дата AND а.a = 'Дт.Шаг'
    WHERE д.Регистрация = NEW.Регистрация AND а.v = NEW.Шаг
)
BEGIN
    SELECT RAISE(ABORT, 'Дата движения отличается от даты документа');
END;
