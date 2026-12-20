-- Опыт 14. Одна фирма, рубли. У счёта 62 два возможных состава.
-- Ссылки на позиции известны заранее. Даты действия относятся к настройке.
PRAGMA foreign_keys = ON;

CREATE TABLE Позиции (
    Номер INTEGER PRIMARY KEY,
    Счёт TEXT NOT NULL CHECK (Счёт IN ('51', '62')),
    Банк TEXT UNIQUE,
    Контрагент TEXT,
    Документ TEXT,
    Входящий INTEGER NOT NULL DEFAULT 0 CHECK (typeof(Входящий) = 'integer'),
    CHECK ((Счёт = '51' AND Банк IS NOT NULL AND Контрагент IS NULL AND Документ IS NULL)
        OR (Счёт = '62' AND Банк IS NULL AND Контрагент IS NOT NULL)),
    UNIQUE (Контрагент, Документ)
);
-- В старом составе нет измерения «Документ». NULL не входит в его ключ.
CREATE UNIQUE INDEX ПоКонтрагенту ON Позиции (Контрагент) WHERE Документ IS NULL;
CREATE TRIGGER КлючПозиции BEFORE UPDATE ON Позиции
BEGIN
    SELECT RAISE(ABORT, 'Позицию и входящий остаток менять нельзя');
END;
CREATE TRIGGER СохранитьСсылку BEFORE DELETE ON Позиции
BEGIN
    SELECT RAISE(ABORT, 'Ссылка закреплена за позицией');
END;

INSERT INTO Позиции VALUES
    (3, '51', 'Б1', NULL, NULL, 20000),
    (7, '62', NULL, 'К1', NULL, 140000),
    (4, '62', NULL, 'К1', 'Д17', 0),
    (5, '62', NULL, 'К1', 'Д18', 0);

-- Сроки уже назначены. Пока нет основания, новый период закрыт для оплат.
CREATE TABLE Настройки62 (
    Начало TEXT NOT NULL PRIMARY KEY,
    ПоДокументам INTEGER NOT NULL CHECK (ПоДокументам IN (0, 1)),
    Основание TEXT CHECK (length(trim(Основание)) > 0)
);
INSERT INTO Настройки62 VALUES
    ('2026-06-20', 0, 'Начальные остатки'),
    ('2026-07-01', 1, NULL),
    ('2026-08-01', 0, NULL);

CREATE TABLE Проводки (
    Номер INTEGER PRIMARY KEY,
    День TEXT NOT NULL,
    Вид TEXT NOT NULL CHECK (Вид IN ('Перенос', 'Оплата')),
    Дебет INTEGER NOT NULL REFERENCES Позиции,
    Кредит INTEGER NOT NULL REFERENCES Позиции,
    Сумма INTEGER NOT NULL CHECK (typeof(Сумма) = 'integer' AND Сумма > 0),
    CHECK (Дебет <> Кредит)
);

-- Для обычной операции берём «пол» по дате действия. После перехода
-- ввод задним числом в прежний период потребовал бы пересчёта переноса.
CREATE TRIGGER ПроверитьОплату BEFORE INSERT ON Проводки
WHEN NEW.Вид = 'Оплата' AND NOT EXISTS (
    SELECT 1 FROM Настройки62 н
    JOIN Позиции д ON д.Номер = NEW.Дебет AND д.Счёт = '51'
    JOIN Позиции к ON к.Номер = NEW.Кредит AND к.Счёт = '62'
    WHERE н.Начало = (SELECT max(Начало) FROM Настройки62 WHERE Начало <= NEW.День)
      AND н.Начало = (SELECT max(Начало) FROM Настройки62 WHERE Основание IS NOT NULL)
      AND н.ПоДокументам = (к.Документ IS NOT NULL)
)
BEGIN
    SELECT RAISE(ABORT, 'Проверьте период и состав аналитики оплаты');
END;

-- Только перенос соединяет позиции разных составов. Граница открывается
-- для оплат после записи всех пар и проверки остатков.
CREATE TRIGGER ПроверитьПеренос BEFORE INSERT ON Проводки
WHEN NEW.Вид = 'Перенос' AND NOT EXISTS (
    SELECT 1 FROM Позиции д JOIN Позиции к ON к.Контрагент = д.Контрагент
    WHERE д.Номер = NEW.Дебет AND к.Номер = NEW.Кредит
      AND (д.Документ IS NULL) <> (к.Документ IS NULL)
      AND NEW.День = (SELECT min(Начало) FROM Настройки62 WHERE Основание IS NULL)
)
BEGIN
    SELECT RAISE(ABORT, 'Перенос возможен на очередной границе в пределах контрагента');
END;

CREATE VIEW Движения AS
SELECT День, Вид, Дебет AS Позиция, Сумма AS Дт, 0 AS Кт FROM Проводки
UNION ALL
SELECT День, Вид, Кредит, 0, Сумма FROM Проводки;

INSERT INTO Проводки (День, Вид, Дебет, Кредит, Сумма)
VALUES ('2026-06-21', 'Оплата', 3, 7, 30000);
