-- № 66. История редакций линейна. Отсутствие версии в текущем составе
-- не означает, что описания или документы исчезли из базы.
CREATE VIEW latest_edition AS
SELECT x AS edition FROM member AS e
WHERE e.c = 'Редакции состава' AND NOT EXISTS (
    SELECT 1 FROM fact WHERE p = 'Предыдущая редакция' AND v = e.x
);

-- В установке из № 60 обычные значения записываются в other_facts.
-- Номер редакции попадает в задание в той же транзакции, что и сам документ.
CREATE TRIGGER stamp_sheet AFTER INSERT ON other_facts
WHEN NEW.p = 'День задания'
BEGIN
    INSERT INTO other_facts (x, p, ctx, v)
    VALUES (NEW.x, 'Редакция задания', '()', (SELECT edition FROM latest_edition));
END;

CREATE TRIGGER require_medicine BEFORE INSERT ON ref
WHEN NEW.issuer = 'Назначения рационов' AND NOT EXISTS (
    SELECT 1 FROM fact JOIN latest_edition ON ctx = edition
    WHERE x = 'Медицина' AND p = 'Версия в редакции'
)
BEGIN
    SELECT RAISE(ABORT, 'Медицина не входит в текущую поставку');
END;

CREATE TRIGGER protect_closed_day BEFORE INSERT ON other_facts
WHEN NEW.p IN ('День назначения', 'День задания') AND EXISTS (
    SELECT 1 FROM other_facts WHERE x = NEW.v AND p = 'Обед закрыт по заданию'
)
BEGIN
    SELECT RAISE(ABORT, 'Обед за этот день уже закрыт');
END;

-- Читаем ссылку на назначение из строки конкретного задания.
-- Ни текущего состава, ни действующего назначения, ни сегодняшнего меню здесь нет.
CREATE VIEW meal_history AS
SELECT meal.x AS sheet, meal.ctx AS person, day.v AS day, stamp.v AS edition,
       method.v AS method, version.v AS version, meal.v AS menu,
       basis.v AS prescription, diet.v AS diet
FROM fact AS meal
JOIN fact AS day ON day.x = meal.x AND day.p = 'День задания'
JOIN fact AS stamp ON stamp.x = meal.x AND stamp.p = 'Редакция задания'
JOIN fact AS method ON method.x = stamp.v AND method.p = 'Как выбираем обед'
LEFT JOIN fact AS version ON version.x = 'Медицина'
    AND version.p = 'Версия в редакции' AND version.ctx = stamp.v
LEFT JOIN fact AS basis ON basis.x = meal.x AND basis.ctx = meal.ctx
    AND basis.p = 'Основание выбора обеда'
LEFT JOIN fact AS diet ON diet.x = basis.v AND diet.p = 'Назначенный рацион'
WHERE meal.p = 'Обед по заданию';
