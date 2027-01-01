-- 13. Время в контексте свойства. Группы и ставки из опыта 12.
-- Даты действия сравниваются по дням, время регистрации — до минуты включительно.
CREATE TABLE edition (
    id TEXT PRIMARY KEY NOT NULL,
    effective TEXT NOT NULL,
    recorded TEXT NOT NULL,
    UNIQUE (effective, recorded)
);
CREATE TABLE edition_bound (
    edition TEXT NOT NULL REFERENCES edition,
    years INTEGER NOT NULL CHECK (typeof(years) = 'integer' AND years >= 0),
    band TEXT NOT NULL REFERENCES age_band,
    PRIMARY KEY (edition, years)
);
-- В июньской копии положения на июль по ошибке оставили прежние 14 лет.
INSERT INTO edition VALUES
    ('А',  '2026-06-01', '2026-06-01 09:00'),
    ('Б1', '2026-07-01', '2026-06-28 09:00'),
    ('Б2', '2026-07-01', '2026-07-03 10:00');
INSERT INTO edition_bound VALUES
    ('А',0,'junior'),  ('А',14,'senior'),
    ('Б1',0,'junior'), ('Б1',14,'senior'),
    ('Б2',0,'junior'), ('Б2',15,'senior');

-- Другой способ задать те же группы. У каждой нижней границы своя история.
-- Если назначение не меняется, в этой таблице ничего не дописываем.
-- NULL означает снятие самой границы. Группы с таким именем нет.
CREATE TABLE bound_change (
    years INTEGER NOT NULL CHECK (typeof(years) = 'integer' AND years >= 0),
    effective TEXT NOT NULL,
    recorded TEXT NOT NULL,
    band TEXT REFERENCES age_band,
    PRIMARY KEY (years, effective, recorded)
);
INSERT INTO bound_change VALUES
    (0,  '2026-06-01', '2026-06-01 09:00', 'junior'),
    (14, '2026-06-01', '2026-06-01 09:00', 'senior'),
    (14, '2026-07-01', '2026-07-03 10:00', NULL),
    (15, '2026-07-01', '2026-07-03 10:00', 'senior');
