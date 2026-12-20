-- Учебная база версии 1. Один регистр обслуживает одно свойство двух видов документов.
PRAGMA foreign_keys = ON;
PRAGMA user_version = 1;

CREATE TABLE ТипыЗначений (
    Категория TEXT PRIMARY KEY NOT NULL,
    РасширениеРазрешено INTEGER NOT NULL CHECK (РасширениеРазрешено IN (0, 1))
);
INSERT INTO ТипыЗначений VALUES ('Товарная позиция', 1);

CREATE TABLE Свойства (
    Имя TEXT PRIMARY KEY NOT NULL,
    ТипЗначения TEXT NOT NULL REFERENCES ТипыЗначений(Категория)
);
INSERT INTO Свойства VALUES ('Товары', 'Товарная позиция');

-- Здесь перечислены только владельцы свойства «Товары».
CREATE TABLE ВладельцыТоваров (
    Владелец TEXT PRIMARY KEY NOT NULL,
    Свойство TEXT NOT NULL REFERENCES Свойства(Имя) CHECK (Свойство = 'Товары')
);
INSERT INTO ВладельцыТоваров VALUES ('Накладные', 'Товары'), ('Счета-фактуры', 'Товары');

CREATE TABLE Документы (
    Ссылка TEXT PRIMARY KEY NOT NULL,
    Вид TEXT NOT NULL REFERENCES ВладельцыТоваров(Владелец)
);
INSERT INTO Документы VALUES ('Н1', 'Накладные'), ('СФ1', 'Счета-фактуры');

-- Служебную часть задаёт схема регистра. Здесь храним описания добавленных колонок.
CREATE TABLE Расширения (
    Имя TEXT PRIMARY KEY NOT NULL,
    Тип TEXT NOT NULL CHECK (Тип IN ('Целое число', 'Строка'))
);

-- Номер имеет смысл только в пределах документа. Сумма вычисляется при чтении.
CREATE TABLE Товары (
    Владелец TEXT NOT NULL REFERENCES Документы(Ссылка),
    НомерСтроки INTEGER NOT NULL CHECK (typeof(НомерСтроки) = 'integer' AND НомерСтроки > 0),
    Номенклатура TEXT NOT NULL CHECK (trim(Номенклатура) <> ''),
    Количество INTEGER NOT NULL CHECK (typeof(Количество) = 'integer' AND Количество BETWEEN 1 AND 1000000),
    Цена INTEGER NOT NULL CHECK (typeof(Цена) = 'integer' AND Цена BETWEEN 0 AND 1000000000),
    PRIMARY KEY (Владелец, НомерСтроки)
) WITHOUT ROWID;

INSERT INTO Товары (Владелец, НомерСтроки, Номенклатура, Количество, Цена) VALUES
    ('Н1', 1, 'Стол', 2, 100),
    ('Н1', 2, 'Стол', 2, 100),
    ('Н1', 3, 'Стул', 4, 30),
    ('СФ1', 1, 'Стол', 4, 100),
    ('СФ1', 2, 'Стул', 4, 30);
