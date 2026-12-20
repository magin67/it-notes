-- Опыт 12. Таблицы person и age_band из опыта 5 уже существуют.
-- Две группы означают две возможные ссылки. Подпись группы можно менять.
-- В черновике допускаем пересечения. Запись одной и той же пары дважды запрещена.
CREATE TABLE draft (
    person TEXT NOT NULL REFERENCES person,
    band TEXT NOT NULL REFERENCES age_band,
    PRIMARY KEY (person, band)
);
INSERT INTO draft VALUES ('Ф1','junior'), ('Ф2','junior'), ('Ф2','senior'), ('Ф3','senior');

CREATE TABLE service (
    id TEXT PRIMARY KEY NOT NULL
);
INSERT INTO service VALUES ('У1'), ('У2'), ('У3');
CREATE TABLE discount (
    rule TEXT PRIMARY KEY NOT NULL,
    service TEXT NOT NULL REFERENCES service,
    selector TEXT NOT NULL,
    band TEXT GENERATED ALWAYS AS (NULLIF(selector,'*')) REFERENCES age_band,
    pct INTEGER NOT NULL CHECK (typeof(pct) = 'integer' AND pct BETWEEN 0 AND 100),
    UNIQUE (service, selector)
);
INSERT INTO discount (rule, service, selector, pct) VALUES
    ('Р1','У1','*',0), ('Р2','У1','junior',20),
    ('Р3','У2','*',5), ('Р4','У3','senior',15);

-- Приоритет точного указания действует только для определённой группы.
-- Сохраняем также пары без назначенной скидки, в том числе У3 и Младшая.
CREATE VIEW rates AS
SELECT s.id AS service, b.id AS band,
       COALESCE(e.rule, g.rule) AS rule, COALESCE(e.pct, g.pct) AS pct
FROM service s CROSS JOIN age_band b
LEFT JOIN discount e ON e.service=s.id AND e.selector=b.id
LEFT JOIN discount g ON g.service=s.id AND g.selector='*';

-- Карточка банка указывает на организацию. Пустой код допустим при вводе.
CREATE TABLE organization (
    id TEXT PRIMARY KEY NOT NULL
);
INSERT INTO organization VALUES ('О1'), ('О2'), ('О3');
CREATE TABLE bank_card (
    owner TEXT PRIMARY KEY NOT NULL REFERENCES organization,
    code TEXT CHECK (code IS NULL OR length(trim(code)) > 0)
);
INSERT INTO bank_card VALUES ('О1','Б1'), ('О2',NULL);

CREATE VIEW bank_check AS
SELECT o.id, b.code, b.owner IS NOT NULL AS listed, b.code IS NOT NULL AS by_code,
       b.owner IS NOT NULL AND b.code IS NULL AS missing
FROM organization o LEFT JOIN bank_card b ON b.owner=o.id;
