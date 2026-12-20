-- Один регистр в учебной базе. У ряда есть владелец, ресурс и, если нужен, склад.
-- Измерение Склад = '' означает, что оно неприменимо. День — конец календарного дня.
PRAGMA foreign_keys = ON;
CREATE TABLE series (
    id INTEGER PRIMARY KEY,
    resource TEXT NOT NULL,
    owner TEXT NOT NULL,
    store TEXT NOT NULL,
    opening INTEGER NOT NULL,
    UNIQUE (resource, owner, store)
);
CREATE TABLE movement (
    series INTEGER NOT NULL REFERENCES series,
    day TEXT NOT NULL,
    amount INTEGER NOT NULL
);
CREATE INDEX movement_by_day ON movement(series, day, amount);
CREATE TABLE edge (day TEXT PRIMARY KEY NOT NULL);
CREATE TABLE summary (
    series INTEGER NOT NULL REFERENCES series,
    day TEXT NOT NULL REFERENCES edge,
    amount INTEGER NOT NULL,
    PRIMARY KEY (series, day)
);
CREATE TABLE amplitude (
    series INTEGER NOT NULL REFERENCES series,
    day TEXT NOT NULL REFERENCES edge,
    amount INTEGER NOT NULL,
    PRIMARY KEY (series, day)
);
CREATE TRIGGER remove_zero AFTER UPDATE ON amplitude WHEN NEW.amount = 0
BEGIN
    DELETE FROM amplitude WHERE series = NEW.series AND day = NEW.day;
END;

-- Разные остатки при одном способе расчёта. Рубеж перед первым днём нужен
-- для входящего остатка и для оборота с начала истории.
INSERT INTO edge VALUES ('2026-05-31'), ('2026-06-05'), ('2026-06-10'),
    ('2026-06-20'), ('2026-06-25'), ('2026-06-30'), ('2026-07-10'),
    ('2026-07-20'), ('2026-07-31');
CREATE TABLE partner (
    name TEXT PRIMARY KEY NOT NULL,
    city TEXT NOT NULL
);
INSERT INTO partner VALUES
    ('РиК','Ижевск'), ('Маяк','Ижевск'), ('Луч','Сарапул'), ('Волна','Сарапул');
INSERT INTO series(resource,owner,store,opening)
    SELECT 'Долг', name, '', 0 FROM partner;

-- Имя представления и имена колонок одинаковы для всех ресурсов.
-- Один и тот же срез можно запросить из журнала для контроля результата.
CREATE VIEW checkpoints AS
SELECT s.id, s.resource, s.owner, s.store, b.day,
       b.amount + coalesce((
           SELECT sum(a.amount) FROM amplitude a
           WHERE a.series=s.id AND a.day<=b.day
       ),0) AS corrected
FROM series s JOIN summary b ON b.series=s.id;
