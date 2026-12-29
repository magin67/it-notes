-- Опыт 60. Вызывается внутри транзакции из split_name.py.
-- Одна запись хранит либо исходную строку, либо подтверждённые части.
CREATE TABLE name_log (
    rev INTEGER PRIMARY KEY,
    x TEXT NOT NULL REFERENCES ref,
    raw, family, given_name, patronymic,
    CHECK (
        (typeof(raw) = 'text' AND family IS NULL AND given_name IS NULL AND patronymic IS NULL)
        OR
        (raw IS NULL AND typeof(family) = 'text' AND trim(family) <> ''
         AND typeof(given_name) = 'text' AND trim(given_name) <> ''
         AND (patronymic IS NULL OR (typeof(patronymic) = 'text' AND trim(patronymic) <> '')))
    )
);
CREATE INDEX by_person ON name_log(x, rev);
CREATE TRIGGER keep_name BEFORE UPDATE ON name_log BEGIN
    SELECT RAISE(ABORT, 'Изменять историю ФИО нельзя');
END;
CREATE TRIGGER keep_name_history BEFORE DELETE ON name_log BEGIN
    SELECT RAISE(ABORT, 'Удалять историю ФИО нельзя');
END;

ALTER TABLE fact RENAME TO other_facts;
INSERT INTO name_log(x, raw) SELECT x, v FROM other_facts WHERE p = 'ФИО' ORDER BY x;
DELETE FROM other_facts WHERE p = 'ФИО';

CREATE VIEW current_name AS
    SELECT * FROM name_log AS n
    WHERE rev = (SELECT max(rev) FROM name_log WHERE x = n.x);

-- Для прежней формы «ФИО» по-прежнему имеет одно строковое значение.
CREATE VIEW fact(x, p, ctx, v) AS
    SELECT x, p, ctx, v FROM other_facts
    UNION ALL
    SELECT x, 'ФИО', '()', coalesce(raw, family || ' ' || given_name ||
                                   coalesce(' ' || patronymic, '')) FROM current_name
    UNION ALL
    SELECT x, 'Лица.Фамилия', '()', family FROM current_name WHERE family IS NOT NULL
    UNION ALL
    SELECT x, 'Лица.Имя', '()', given_name FROM current_name WHERE given_name IS NOT NULL
    UNION ALL
    SELECT x, 'Лица.Отчество', '()', patronymic FROM current_name WHERE patronymic IS NOT NULL
    UNION ALL
    SELECT x, 'Лица.Состояние ФИО', '()', CASE WHEN raw IS NULL THEN 'Подтверждено'
                                              ELSE 'Уточнить' END FROM current_name;

-- Доступ, который нужен программам опыта. Части принимаем только вместе.
CREATE TRIGGER add_fact INSTEAD OF INSERT ON fact BEGIN
    SELECT RAISE(ABORT, 'Запишите части ФИО вместе')
        WHERE NEW.p IN ('Лица.Фамилия', 'Лица.Имя', 'Лица.Отчество', 'Лица.Состояние ФИО');
    SELECT RAISE(ABORT, 'Неверный контекст или повтор ФИО')
        WHERE NEW.p = 'ФИО' AND (NEW.ctx IS NOT '()' OR EXISTS
                                 (SELECT 1 FROM current_name WHERE x = NEW.x));
    INSERT INTO name_log(x, raw) SELECT NEW.x, NEW.v WHERE NEW.p = 'ФИО';
    INSERT INTO other_facts SELECT NEW.x, NEW.p, NEW.ctx, NEW.v WHERE NEW.p IS NOT 'ФИО';
END;

CREATE TRIGGER edit_fact INSTEAD OF UPDATE ON fact BEGIN
    SELECT RAISE(ABORT, 'Можно изменить только значение')
        WHERE NEW.x IS NOT OLD.x OR NEW.p IS NOT OLD.p OR NEW.ctx IS NOT OLD.ctx;
    SELECT RAISE(ABORT, 'Запишите части ФИО вместе')
        WHERE OLD.p IN ('Лица.Фамилия', 'Лица.Имя', 'Лица.Отчество', 'Лица.Состояние ФИО');
    INSERT INTO name_log(x, raw)
        SELECT OLD.x, NEW.v WHERE OLD.p = 'ФИО' AND NEW.v IS NOT OLD.v;
    UPDATE other_facts SET v = NEW.v WHERE x = OLD.x AND p = OLD.p AND ctx = OLD.ctx;
END;

CREATE TRIGGER remove_fact INSTEAD OF DELETE ON fact BEGIN
    SELECT RAISE(ABORT, 'Удаление ФИО в этом опыте не предусмотрено')
        WHERE OLD.p IN ('ФИО', 'Лица.Фамилия', 'Лица.Имя', 'Лица.Отчество', 'Лица.Состояние ФИО');
    DELETE FROM other_facts WHERE x = OLD.x AND p = OLD.p AND ctx = OLD.ctx;
END;
