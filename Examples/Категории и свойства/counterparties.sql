-- Опыт с двусторонним регистром. Запускать в пустой базе SQLite 3.31 или новее.
PRAGMA foreign_keys = ON;

CREATE TABLE Организации (
    Ссылка TEXT PRIMARY KEY NOT NULL CHECK (substr(Ссылка, 1, 1) = 'О'),
    Наименование TEXT NOT NULL CHECK (trim(Наименование) <> ''),
    Отрасль TEXT
);
CREATE TABLE Физлица (
    Ссылка TEXT PRIMARY KEY NOT NULL CHECK (substr(Ссылка, 1, 1) = 'Ф'),
    ФИО TEXT NOT NULL CHECK (trim(ФИО) <> ''),
    ДатаРождения TEXT
);

-- Фирмы ведут учёт в общей базе, пользуясь ссылками организаций.
CREATE TABLE Фирмы (
    Организация TEXT PRIMARY KEY NOT NULL REFERENCES Организации(Ссылка)
);
-- Непериодическое свойство исходной организации.
CREATE TABLE Сайты (
    Организация TEXT PRIMARY KEY NOT NULL REFERENCES Организации(Ссылка),
    Сайт TEXT NOT NULL
);

-- Одна запись устанавливает соответствие между парой и ссылкой К.
-- Владелец — одна типизированная ссылка. Виртуальные колонки нужны для двух FK.
CREATE TABLE Контрагенты (
    Ссылка TEXT PRIMARY KEY NOT NULL CHECK (substr(Ссылка, 1, 1) = 'К'),
    Владелец TEXT NOT NULL CHECK (substr(Владелец, 1, 1) IN ('О', 'Ф')),
    Фирма TEXT NOT NULL REFERENCES Фирмы(Организация),
    СвоёПредставление TEXT CHECK (trim(СвоёПредставление) <> ''),
    Организация TEXT AS (CASE WHEN substr(Владелец, 1, 1) = 'О' THEN Владелец END)
        VIRTUAL REFERENCES Организации(Ссылка),
    Физлицо TEXT AS (CASE WHEN substr(Владелец, 1, 1) = 'Ф' THEN Владелец END)
        VIRTUAL REFERENCES Физлица(Ссылка),
    UNIQUE (Владелец, Фирма)
);

-- Не позволяем при редактировании перенести лимит на другую пару.
CREATE TRIGGER СохранитьКлюч BEFORE UPDATE OF Ссылка, Владелец, Фирма ON Контрагенты
WHEN OLD.Ссылка IS NOT NEW.Ссылка OR OLD.Владелец IS NOT NEW.Владелец OR OLD.Фирма IS NOT NEW.Фирма
BEGIN
    SELECT RAISE(ABORT, 'Для другой пары нужна другая ссылка контрагента');
END;

CREATE TABLE Лимиты (
    Контрагент TEXT PRIMARY KEY NOT NULL REFERENCES Контрагенты(Ссылка),
    Лимит INTEGER NOT NULL CHECK (typeof(Лимит) = 'integer' AND Лимит >= 0)
);

INSERT INTO Организации VALUES
    ('О1', 'Альфа', 'Транспорт'), ('О2', 'Бета', 'Строительство'),
    ('О17', 'Вектор', 'Производство');
INSERT INTO Физлица VALUES ('Ф17', 'Иванов И. И.', '1980-03-12');
INSERT INTO Фирмы VALUES ('О1'), ('О2');
INSERT INTO Сайты VALUES ('О1', 'alfa.example'), ('О17', 'vector.example');
INSERT INTO Контрагенты (Ссылка, Владелец, Фирма) VALUES
    ('К1', 'О17', 'О1'), ('К2', 'О17', 'О2'), ('К3', 'Ф17', 'О1');
INSERT INTO Лимиты VALUES ('К1', 100), ('К2', 250), ('К3', 30);

-- Две стороны одной таблицы. Включены только ключевые атрибуты и ссылка.
CREATE VIEW КонтрагентВладельца AS
SELECT Владелец, Фирма, Ссылка AS Контрагент FROM Контрагенты;

CREATE VIEW ЗначенияКатегории AS
SELECT Ссылка AS Контрагент, Владелец, Фирма FROM Контрагенты;

-- Происхождение реквизитов определяется типом владельца.
CREATE VIEW Владельцы AS
SELECT Ссылка, 'Организация' AS Категория, Наименование AS Представление FROM Организации
UNION ALL
SELECT Ссылка, 'Физлицо', ФИО FROM Физлица;

CREATE VIEW Карточки AS
SELECT к.Ссылка, к.Владелец, к.Фирма, ф.Наименование AS ИмяФирмы, в.Категория,
       в.Представление AS ИмяВладельца, к.СвоёПредставление,
       coalesce(к.СвоёПредставление, в.Представление) AS Представление,
       CASE WHEN к.СвоёПредставление IS NULL THEN к.Владелец ELSE к.Ссылка END AS Источник,
       л.Лимит
FROM Контрагенты к
JOIN Владельцы в ON в.Ссылка = к.Владелец
JOIN Организации ф ON ф.Ссылка = к.Фирма
LEFT JOIN Лимиты л ON л.Контрагент = к.Ссылка;

-- Состав собственных свойств роли зависит от категории владельца.
-- В этом опыте список задан разработчиком, значения вводятся пользователем.
CREATE VIEW ПоляРоли (Категория, Поле) AS VALUES
    ('Организация', 'Код фирмы на портале'),
    ('Физлицо', 'Номер карты лояльности');

CREATE VIEW ДопустимыеПоля AS
SELECT к.Ссылка AS Контрагент, п.Поле
FROM Карточки к JOIN ПоляРоли п ON п.Категория = к.Категория;

CREATE TABLE ЗначенияРоли (
    Контрагент TEXT NOT NULL REFERENCES Контрагенты(Ссылка),
    Поле TEXT NOT NULL,
    Значение TEXT NOT NULL CHECK (trim(Значение) <> ''),
    PRIMARY KEY (Контрагент, Поле)
);
CREATE TRIGGER ПроверитьНазначение BEFORE INSERT ON ЗначенияРоли
WHEN NOT EXISTS (
    SELECT 1 FROM ДопустимыеПоля WHERE Контрагент = NEW.Контрагент AND Поле = NEW.Поле
)
BEGIN
    SELECT RAISE(ABORT, 'Свойство неприменимо к этому контрагенту');
END;
CREATE TRIGGER СохранитьНазначение BEFORE UPDATE OF Контрагент, Поле ON ЗначенияРоли
WHEN OLD.Контрагент IS NOT NEW.Контрагент OR OLD.Поле IS NOT NEW.Поле
BEGIN
    SELECT RAISE(ABORT, 'При смене ключа создайте новое назначение');
END;
INSERT INTO ЗначенияРоли VALUES
    ('К1', 'Код фирмы на портале', 'А-15'),
    ('К3', 'Номер карты лояльности', '0037');

-- Применимое, но незаполненное поле даёт строку с NULL. Неприменимое не даёт строки.
CREATE VIEW ДанныеВладельцев AS
SELECT Ссылка AS Владелец, 'Наименование' AS Поле, Наименование AS Значение FROM Организации
UNION ALL SELECT Ссылка, 'Отрасль', Отрасль FROM Организации
UNION ALL SELECT о.Ссылка, 'Сайт', с.Сайт
    FROM Организации о LEFT JOIN Сайты с ON с.Организация = о.Ссылка
UNION ALL SELECT Ссылка, 'ФИО', ФИО FROM Физлица
UNION ALL SELECT Ссылка, 'Дата рождения', ДатаРождения FROM Физлица;

CREATE VIEW Свойства AS
SELECT к.Ссылка AS Контрагент, д.Поле, д.Владелец AS Источник, д.Значение
FROM Контрагенты к JOIN ДанныеВладельцев д ON д.Владелец = к.Владелец
UNION ALL SELECT Ссылка, 'Представление', Источник, Представление FROM Карточки
UNION ALL SELECT Ссылка, 'Лимит', Ссылка, Лимит FROM Карточки
UNION ALL SELECT п.Контрагент, п.Поле, п.Контрагент, з.Значение
    FROM ДопустимыеПоля п LEFT JOIN ЗначенияРоли з USING (Контрагент, Поле);
