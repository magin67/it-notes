-- Опыт 22. Набор физических колонок склада в этом примере известен заранее.
-- Сочетания обязательных колонок получаем по описаниям при настройке.
CREATE TABLE Составы (
    Счёт TEXT NOT NULL,
    Товар TEXT NOT NULL,
    Вид TEXT NOT NULL,
    ПоФасовке INTEGER NOT NULL,
    ПоДлине INTEGER NOT NULL,
    PRIMARY KEY (Счёт, Товар, Вид)
) WITHOUT ROWID;

CREATE TABLE Фасовки (
    Товар TEXT NOT NULL,
    Фасовка TEXT NOT NULL CHECK (Фасовка <> ''),
    PRIMARY KEY (Товар, Фасовка)
) WITHOUT ROWID;

CREATE TABLE Позиции (
    Номер INTEGER PRIMARY KEY,
    Счёт TEXT NOT NULL,
    Склад TEXT NOT NULL CHECK (Склад <> ''),
    Товар TEXT NOT NULL,
    Вид TEXT CHECK (Вид IS NULL OR Вид <> ''),
    Фасовка TEXT,
    Длина CHECK (Длина IS NULL OR (typeof(Длина) = 'integer' AND Длина > 0)),
    FOREIGN KEY (Товар, Фасовка) REFERENCES Фасовки
);

-- Пустая строка и ноль запрещены как настоящие значения этих измерений.
-- В ключе они обозначают неприменимость. В самой позиции остаётся NULL.
CREATE UNIQUE INDEX ПоАналитике ON Позиции
    (Счёт, Склад, Товар, coalesce(Вид,''), coalesce(Фасовка,''), coalesce(Длина,0));

CREATE TRIGGER ПроверитьСостав BEFORE INSERT ON Позиции
WHEN NOT EXISTS (
    SELECT 1 FROM Составы с
    WHERE с.Счёт = NEW.Счёт AND с.Товар = NEW.Товар AND с.Вид = coalesce(NEW.Вид,'')
      AND с.ПоФасовке = (NEW.Фасовка IS NOT NULL)
      AND с.ПоДлине = (NEW.Длина IS NOT NULL)
)
BEGIN
    SELECT RAISE(ABORT, 'Неверный состав аналитики');
END;
CREATE TRIGGER СохранитьКлюч BEFORE UPDATE ON Позиции
BEGIN
    SELECT RAISE(ABORT, 'Для другой аналитики нужна другая позиция');
END;
CREATE TRIGGER СохранитьСсылку BEFORE DELETE ON Позиции
BEGIN
    SELECT RAISE(ABORT, 'Ссылка закреплена за позицией');
END;

-- Только движения на складе. При разделке на две равные части
-- по одной позиции будет два приходных движения.
CREATE TABLE Движения (
    Шаг INTEGER NOT NULL,
    Позиция INTEGER NOT NULL REFERENCES Позиции,
    Штук INTEGER NOT NULL CHECK (typeof(Штук) = 'integer' AND Штук <> 0)
);
CREATE INDEX ПоПозиции ON Движения (Позиция, Шаг, Штук);
