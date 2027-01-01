-- Опыт 23. Для скидок на товары используем только селекторы-перечни.
-- Уникальность по полному составу и поиск по одному товару — разные задачи.
CREATE TABLE Скидки (
    Номер INTEGER PRIMARY KEY,
    Вид TEXT NOT NULL REFERENCES [Виды селекторов](Ссылка) CHECK (Вид = 'Перечень'),
    Аргумент TEXT NOT NULL CHECK (json_type(Аргумент) = 'array'),
    Процент INTEGER NOT NULL CHECK (Процент BETWEEN 0 AND 100),
    UNIQUE (Вид, Аргумент)
);

CREATE TABLE [Товары правил] (
    Товар TEXT NOT NULL REFERENCES Товары(Ссылка),
    Правило INTEGER NOT NULL REFERENCES Скидки(Номер) ON DELETE CASCADE,
    PRIMARY KEY (Товар, Правило)
) WITHOUT ROWID;
CREATE INDEX ПоПравилу ON [Товары правил](Правило);

-- Запрещаем обход нормализации при прямой записи в таблицу.
CREATE TRIGGER ДобавитьСостав AFTER INSERT ON Скидки BEGIN
    SELECT RAISE(ABORT, 'Нужен упорядоченный перечень ссылок без повторов')
    WHERE NEW.Аргумент <> (
        SELECT json_group_array(value)
        FROM (SELECT DISTINCT value FROM json_each(NEW.Аргумент) ORDER BY value)
    );
    INSERT INTO [Товары правил] SELECT value, NEW.Номер FROM json_each(NEW.Аргумент);
END;

CREATE TRIGGER ИзменитьСостав AFTER UPDATE OF Аргумент ON Скидки BEGIN
    SELECT RAISE(ABORT, 'Нужен упорядоченный перечень ссылок без повторов')
    WHERE NEW.Аргумент <> (
        SELECT json_group_array(value)
        FROM (SELECT DISTINCT value FROM json_each(NEW.Аргумент) ORDER BY value)
    );
    DELETE FROM [Товары правил] WHERE Правило = OLD.Номер;
    INSERT INTO [Товары правил] SELECT value, NEW.Номер FROM json_each(NEW.Аргумент);
END;
