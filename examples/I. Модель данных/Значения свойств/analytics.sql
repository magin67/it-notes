-- Опыт 9. У одного свойства С3 разные составы аналитики.
PRAGMA foreign_keys = ON;

CREATE TABLE Владельцы (
    Код TEXT PRIMARY KEY NOT NULL,
    Категория TEXT NOT NULL
);
CREATE TABLE Филиалы (
    Организация TEXT NOT NULL REFERENCES Владельцы,
    Филиал TEXT NOT NULL CHECK (Филиал NOT IN ('', '*')),
    PRIMARY KEY (Организация, Филиал)
);
CREATE TABLE Адреса (
    Код TEXT PRIMARY KEY NOT NULL,
    Дом TEXT NOT NULL UNIQUE
);
CREATE TABLE Свойства (
    Код TEXT PRIMARY KEY NOT NULL,
    Название TEXT NOT NULL,
    ТипЗначения TEXT NOT NULL
);
CREATE TABLE Назначения (
    Категория TEXT NOT NULL,
    Свойство TEXT NOT NULL REFERENCES Свойства,
    Начало TEXT NOT NULL,
    Состав TEXT NOT NULL CHECK (Состав IN ('Дата', 'Филиал, Дата')),
    PRIMARY KEY (Категория, Свойство, Начало)
);

INSERT INTO Владельцы VALUES ('Ф1','Физические лица'), ('Ф2','Физические лица'),
                              ('О1','Организации'), ('О2','Организации');
INSERT INTO Филиалы VALUES ('О1','Центр'), ('О1','Север'), ('О2','Юг');
INSERT INTO Адреса VALUES ('А1','Лесной, Садовая, 7'), ('А2','Лесной, Речная, 4'),
                         ('А3','Заречье, Садовая, 7'), ('А4','Лесной, Садовая, 4');
INSERT INTO Свойства VALUES ('С3','Адрес доставки','Адрес');
INSERT INTO Назначения VALUES
    ('Физические лица','С3','2026-06-01','Дата'),
    ('Организации',    'С3','2026-06-01','Дата'),
    ('Организации',    'С3','2026-07-01','Филиал, Дата');

-- Состав выбираем для владельца на дату. Допустимые ключи строим и для
-- тех, у кого пока нет адреса. В таблице назначений нет пересечений в один день.
CREATE VIEW Сроки AS
SELECT в.Код AS Владелец, н.Свойство, н.Начало, н.Состав,
       LEAD(н.Начало) OVER (PARTITION BY в.Код, н.Свойство ORDER BY н.Начало) AS Конец
FROM Владельцы в JOIN Назначения н ON н.Категория = в.Категория;

CREATE VIEW Условия AS
SELECT с.*, '' AS Филиал FROM Сроки с WHERE с.Состав = 'Дата'
UNION ALL
SELECT с.*, ф.Филиал FROM Сроки с JOIN Филиалы ф ON ф.Организация = с.Владелец
WHERE с.Состав = 'Филиал, Дата';

-- '' означает неприменимость измерения, '*' — все филиалы данного владельца.
-- NULL в адресе завершает действие именно этого правила с указанного дня.
CREATE TABLE Доставка (
    Владелец TEXT NOT NULL REFERENCES Владельцы,
    Свойство TEXT NOT NULL REFERENCES Свойства,
    Филиал TEXT NOT NULL,
    День TEXT NOT NULL,
    Адрес TEXT REFERENCES Адреса,
    PRIMARY KEY (Владелец, Свойство, Филиал, День)
);

CREATE TRIGGER УсловияДоставки BEFORE INSERT ON Доставка
WHEN NOT EXISTS (
    SELECT 1 FROM Условия у
    WHERE у.Владелец = NEW.Владелец AND у.Свойство = NEW.Свойство
      AND у.Начало <= NEW.День AND (у.Конец IS NULL OR NEW.День < у.Конец)
      AND (у.Филиал = NEW.Филиал OR (NEW.Филиал = '*' AND у.Состав = 'Филиал, Дата'))
)
BEGIN
    SELECT RAISE(ABORT, 'Проверьте владельца, филиал и действующий состав аналитики');
END;
CREATE TRIGGER КлючДоставки BEFORE UPDATE OF Владелец, Свойство, Филиал, День ON Доставка
BEGIN
    SELECT RAISE(ABORT, 'Ключ назначения не меняется');
END;

INSERT INTO Доставка VALUES
    ('Ф1','С3','','2026-06-01','А4'),
    ('О1','С3','','2026-06-01','А3'),
    ('О1','С3','*','2026-07-01','А3'),
    ('О1','С3','Север','2026-07-01','А2');
