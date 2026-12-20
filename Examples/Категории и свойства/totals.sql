-- Опыт 15. Одна позиция, один аддитивный ресурс. День означает конец дня.
-- У всех вариантов одинаковый журнал. Одинаковые движения различаются по rowid.
CREATE TABLE movement (
    day INTEGER NOT NULL CHECK (day > 0),
    amount INTEGER NOT NULL CHECK (typeof(amount) = 'integer')
);
CREATE INDEX movement_day ON movement(day, amount);

-- «Обороты» хранят сумму за предшествующий интервал, «Иерархия оборотов»
-- за двоичный блок интервалов с той же правой границей. Нулевая строка служебная.
-- В остальных вариантах с итогами это хранимый остаток на границе.
CREATE TABLE summary (
    day INTEGER PRIMARY KEY,
    value INTEGER NOT NULL CHECK (typeof(value) = 'integer')
);

-- Две альтернативы. В одной базе в опыте используется максимум одна из них.
CREATE TABLE correction (
    start_day INTEGER NOT NULL,
    end_day INTEGER NOT NULL,
    amount INTEGER NOT NULL,
    CHECK (start_day < end_day)
);
CREATE INDEX correction_start ON correction(start_day, end_day, amount);

-- В отдельной базе каждого опыта здесь храним либо амплитуду на границе,
-- либо сумму амплитуд блока Фенвика. В обоих случаях отсутствующая строка означает 0.
CREATE TABLE amplitude (
    day INTEGER PRIMARY KEY,
    amount INTEGER NOT NULL CHECK (typeof(amount) = 'integer')
);
CREATE TRIGGER cancel_pair AFTER UPDATE ON amplitude WHEN NEW.amount = 0
BEGIN
    DELETE FROM amplitude WHERE day = NEW.day;
END;
