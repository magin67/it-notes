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

CREATE TABLE ВидыДокументов (Имя TEXT PRIMARY KEY NOT NULL);
INSERT INTO ВидыДокументов VALUES ('Накладные'), ('Счета-фактуры');

-- Уровень выбирается для пары. В документах и в описании свойства его нет.
CREATE TABLE ВладельцыСвойств (
    Владелец TEXT NOT NULL REFERENCES ВидыДокументов(Имя),
    Свойство TEXT NOT NULL REFERENCES Свойства(Имя),
    УровеньСостава TEXT NOT NULL CHECK (УровеньСостава IN ('Служебный', 'Пользовательский')),
    PRIMARY KEY (Владелец, Свойство)
) WITHOUT ROWID;
INSERT INTO ВладельцыСвойств VALUES
    ('Накладные', 'Товары', 'Пользовательский'),
    ('Счета-фактуры', 'Товары', 'Служебный');

CREATE TABLE Документы (
    Ссылка TEXT PRIMARY KEY NOT NULL,
    Вид TEXT NOT NULL REFERENCES ВидыДокументов(Имя)
);
INSERT INTO Документы VALUES ('Н1', 'Накладные'), ('СФ1', 'Счета-фактуры');

-- Обязательные и ключевые поля заданы самой схемой. Здесь только необязательные.
-- У одного названия могут быть два разных источника и две физические колонки.
CREATE TABLE Атрибуты (
    Код TEXT PRIMARY KEY NOT NULL,
    Имя TEXT NOT NULL,
    Источник TEXT NOT NULL CHECK (Источник IN ('Служебный', 'Пользовательский')),
    Тип TEXT NOT NULL CHECK (Тип IN ('Целое число', 'Строка')),
    CHECK (Код = substr(Источник, 1, 1) || '_' || Имя)
);
INSERT INTO Атрибуты VALUES ('С_Примечание', 'Примечание', 'Служебный', 'Строка');

-- Состав пользователя задают добавления и исключения. Исключение обратимо.
CREATE TABLE Исключения (
    Код TEXT PRIMARY KEY NOT NULL REFERENCES Атрибуты(Код)
);
INSERT INTO Исключения VALUES ('С_Примечание');

CREATE VIEW Составы AS
SELECT а.Код, а.Имя, а.Источник, а.Тип,
       а.Источник = 'Служебный' AS Служебный,
       и.Код IS NULL AS Пользовательский
FROM Атрибуты а LEFT JOIN Исключения и ON а.Код = и.Код;

CREATE VIEW ДоступныеПоля AS
SELECT д.Ссылка, в.Свойство, а.Код
FROM Документы д JOIN ВладельцыСвойств в ON д.Вид = в.Владелец
JOIN Свойства с ON с.Имя = в.Свойство AND с.ТипЗначения = 'Товарная позиция'
JOIN Составы а ON CASE в.УровеньСостава
    WHEN 'Служебный' THEN а.Служебный
    WHEN 'Пользовательский' THEN а.Пользовательский
END;

-- Номер имеет смысл только в пределах документа. Сумма вычисляется при чтении.
CREATE TABLE Товары (
    Владелец TEXT NOT NULL REFERENCES Документы(Ссылка),
    НомерСтроки INTEGER NOT NULL CHECK (typeof(НомерСтроки) = 'integer' AND НомерСтроки > 0),
    Номенклатура TEXT NOT NULL CHECK (trim(Номенклатура) <> ''),
    Количество INTEGER NOT NULL CHECK (typeof(Количество) = 'integer' AND Количество BETWEEN 1 AND 1000000),
    Цена INTEGER NOT NULL CHECK (typeof(Цена) = 'integer' AND Цена BETWEEN 0 AND 1000000000),
    С_Примечание TEXT CHECK (С_Примечание IS NULL OR typeof(С_Примечание) = 'text'),
    PRIMARY KEY (Владелец, НомерСтроки)
) WITHOUT ROWID;

INSERT INTO Товары (Владелец, НомерСтроки, Номенклатура, Количество, Цена) VALUES
    ('Н1', 1, 'Стол', 2, 100),
    ('Н1', 2, 'Стол', 2, 100),
    ('Н1', 3, 'Стул', 4, 30),
    ('СФ1', 1, 'Стол', 4, 100),
    ('СФ1', 2, 'Стул', 4, 30);

-- Значения уже были в регистре до того, как пользователь исключил поле.
UPDATE Товары SET С_Примечание = 'До обеда' WHERE Владелец = 'Н1' AND Номенклатура = 'Стол';
UPDATE Товары SET С_Примечание = 'По накладной Н1' WHERE Владелец = 'СФ1' AND НомерСтроки = 1;
