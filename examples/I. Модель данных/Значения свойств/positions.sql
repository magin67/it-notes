-- Опыт 10. У каждого счёта свой состав аналитики. Для трёх составов
-- заведомо известны типы всех полей. Учёт ведёт одна фирма.
PRAGMA foreign_keys = ON;

CREATE TABLE Счета (
    Счёт TEXT PRIMARY KEY NOT NULL,
    План TEXT NOT NULL,
    Единица TEXT NOT NULL,
    Состав TEXT NOT NULL
);
INSERT INTO Счета VALUES
    ('Запасы', 'Оперативный', 'шт.', 'Складские запасы'),
    ('51', 'Бухгалтерский', 'руб.', 'Денежные средства'),
    ('62', 'Бухгалтерский', 'руб.', 'Расчёты');

-- Списки допустимых сочетаний здесь исчерпывающие и невелики.
CREATE TABLE Запасы (Склад TEXT NOT NULL, Товар TEXT NOT NULL, PRIMARY KEY (Склад, Товар));
CREATE TABLE Банки (БанковскийСчёт TEXT PRIMARY KEY NOT NULL);
CREATE TABLE Расчёты (
    Контрагент TEXT NOT NULL, Документ TEXT NOT NULL, PRIMARY KEY (Контрагент, Документ)
);
INSERT INTO Запасы VALUES ('Северный','Т1'), ('Выставочный','Т1'), ('Новый','Т1');
INSERT INTO Банки VALUES ('Б1');
INSERT INTO Расчёты VALUES ('К1','Д17'), ('К1','Д18');

CREATE VIEW Допустимые AS
WITH Условия(Состав, Склад, Товар, БанковскийСчёт, Контрагент, Документ) AS (
    SELECT 'Складские запасы', Склад, Товар, NULL, NULL, NULL FROM Запасы
    UNION ALL SELECT 'Денежные средства', NULL, NULL, БанковскийСчёт, NULL, NULL FROM Банки
    UNION ALL SELECT 'Расчёты', NULL, NULL, NULL, Контрагент, Документ FROM Расчёты
)
SELECT с.*, у.Склад, у.Товар, у.БанковскийСчёт, у.Контрагент, у.Документ
FROM Счета с JOIN Условия у ON с.Состав = у.Состав;

-- NULL в позиции означает, что измерение не входит в этот состав.
-- Ключ каждого состава содержит только заполненные поля.
CREATE TABLE Позиции (
    Номер INTEGER PRIMARY KEY,
    Счёт TEXT NOT NULL REFERENCES Счета,
    Склад TEXT, Товар TEXT, БанковскийСчёт TEXT, Контрагент TEXT, Документ TEXT,
    Открыта TEXT NOT NULL,
    Входящий INTEGER NOT NULL DEFAULT 0 CHECK (typeof(Входящий) = 'integer')
);
CREATE UNIQUE INDEX ПоСкладу ON Позиции (Счёт, Склад, Товар) WHERE Склад IS NOT NULL;
CREATE UNIQUE INDEX ПоБанку ON Позиции (Счёт, БанковскийСчёт) WHERE БанковскийСчёт IS NOT NULL;
CREATE UNIQUE INDEX ПоРасчётам ON Позиции (Счёт, Контрагент, Документ) WHERE Контрагент IS NOT NULL;

CREATE TRIGGER СоставПозиции BEFORE INSERT ON Позиции
WHEN NOT EXISTS (
    SELECT 1 FROM Допустимые д WHERE д.Счёт = NEW.Счёт
    AND д.Склад IS NEW.Склад AND д.Товар IS NEW.Товар
    AND д.БанковскийСчёт IS NEW.БанковскийСчёт
    AND д.Контрагент IS NEW.Контрагент AND д.Документ IS NEW.Документ
)
BEGIN
    SELECT RAISE(ABORT, 'Сочетание аналитики недопустимо для счёта');
END;
CREATE TRIGGER СохранятьПозицию BEFORE UPDATE ON Позиции
BEGIN
    SELECT RAISE(ABORT, 'Для другого сочетания нужна своя позиция');
END;
CREATE TRIGGER НеУдалятьПозицию BEFORE DELETE ON Позиции
BEGIN
    SELECT RAISE(ABORT, 'Ссылка закреплена за позицией');
END;

CREATE VIEW Ключи AS
SELECT д.*, п.Номер, п.Открыта, п.Входящий
FROM Допустимые д LEFT JOIN Позиции п
  ON п.Счёт = д.Счёт AND п.Склад IS д.Склад AND п.Товар IS д.Товар
 AND п.БанковскийСчёт IS д.БанковскийСчёт
 AND п.Контрагент IS д.Контрагент AND п.Документ IS д.Документ;

-- На начало 20 июня у Нового нет ссылки. У Выставочного ссылка есть, остаток нулевой.
INSERT INTO Позиции (Счёт, Склад, Товар, Открыта, Входящий) VALUES
    ('Запасы','Северный','Т1','2026-06-20',50),
    ('Запасы','Выставочный','Т1','2026-06-20',0);
INSERT INTO Позиции (Счёт, БанковскийСчёт, Открыта, Входящий)
    VALUES ('51','Б1','2026-06-20',20000);
INSERT INTO Позиции (Счёт, Контрагент, Документ, Открыта, Входящий) VALUES
    ('62','К1','Д17','2026-06-20',100000),
    ('62','К1','Д18','2026-06-20',40000);

-- Вся пара сохраняется одной записью. В каждом плане по одному ресурсу.
CREATE TABLE Проводки (
    Номер INTEGER PRIMARY KEY,
    День TEXT NOT NULL,
    Основание TEXT NOT NULL,
    Дебет INTEGER NOT NULL REFERENCES Позиции,
    Кредит INTEGER NOT NULL REFERENCES Позиции,
    Величина INTEGER NOT NULL CHECK (typeof(Величина) = 'integer' AND Величина > 0),
    CHECK (Дебет <> Кредит)
);
CREATE TRIGGER ПроверкаПары BEFORE INSERT ON Проводки
WHEN NOT EXISTS (
    SELECT 1 FROM Позиции д JOIN Счета сд ON сд.Счёт = д.Счёт
    JOIN Позиции к ON к.Номер = NEW.Кредит JOIN Счета ск ON ск.Счёт = к.Счёт
    WHERE д.Номер = NEW.Дебет AND сд.План = ск.План AND сд.Единица = ск.Единица
      AND NEW.День >= д.Открыта AND NEW.День >= к.Открыта
      AND ((д.Счёт = 'Запасы' AND к.Счёт = 'Запасы' AND д.Товар = к.Товар)
        OR (д.Счёт = '51' AND к.Счёт = '62'))
)
BEGIN
    SELECT RAISE(ABORT, 'Проверьте план, корреспонденцию и дату открытия позиций');
END;

CREATE VIEW Движения AS
SELECT День, Дебет AS Позиция, Величина AS Дт, 0 AS Кт FROM Проводки
UNION ALL
SELECT День, Кредит, 0, Величина FROM Проводки;
