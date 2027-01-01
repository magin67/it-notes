-- Только в учебной копии. Условие действует и в новом соединении диспетчера.
-- write() использует INSERT ... ON CONFLICT DO UPDATE. Проверяем и попытку
-- вставки (в том числе REPLACE), и непосредственное изменение значения.
CREATE TRIGGER cells_a_insert BEFORE INSERT ON fact
WHEN NEW.p IN ('Пункт выдачи', 'А.Ячейка заказа', 'А.Пункт ячейки', 'А.Номер ячейки')
BEGIN
    SELECT RAISE(ABORT, 'Сначала подтвердите извлечение заказа.')
    WHERE NEW.p = 'Пункт выдачи' AND NEW.ctx = '()'
      AND EXISTS (SELECT 1 FROM fact a WHERE a.x = NEW.x AND a.p = 'А.Ячейка заказа'
                  AND NOT EXISTS (SELECT 1 FROM fact c WHERE c.x = a.v
                                  AND c.p = 'А.Пункт ячейки' AND c.v = NEW.v));

    SELECT RAISE(ABORT, 'Заказ уже размещён. Сначала подтвердите извлечение.')
    WHERE NEW.p = 'А.Ячейка заказа'
      AND EXISTS (SELECT 1 FROM fact WHERE x = NEW.x AND p = NEW.p);

    SELECT RAISE(ABORT, 'Выберите ячейку пункта выдачи заказа.')
    WHERE NEW.p = 'А.Ячейка заказа' AND (NEW.ctx <> '()' OR NOT EXISTS (
        SELECT 1 FROM fact o JOIN fact c ON c.v = o.v JOIN fact n ON n.x = c.x
        WHERE o.x = NEW.x AND o.p = 'Пункт выдачи' AND o.ctx = '()'
          AND c.x = NEW.v AND c.p = 'А.Пункт ячейки' AND n.p = 'А.Номер ячейки'
    ));

    -- Сначала задаём пункт. Ссылка однозначно определяется парой (пункт, номер).
    SELECT RAISE(ABORT, 'Проверьте реквизиты ячейки.')
    WHERE NEW.p IN ('А.Пункт ячейки', 'А.Номер ячейки') AND (
        NEW.ctx <> '()' OR EXISTS (SELECT 1 FROM fact WHERE x = NEW.x AND p = NEW.p)
        OR (NEW.p = 'А.Номер ячейки' AND (
            typeof(NEW.v) <> 'integer' OR NEW.v <= 0 OR NOT EXISTS (
                SELECT 1 FROM fact c WHERE c.x = NEW.x AND c.p = 'А.Пункт ячейки'
                  AND NEW.x = 'А.Ячейка.' || c.v || '.' || NEW.v
            )
        ))
    );
END;

CREATE TRIGGER cells_a_update BEFORE UPDATE ON fact
WHEN OLD.p IN ('Пункт выдачи', 'А.Ячейка заказа', 'А.Пункт ячейки', 'А.Номер ячейки')
  OR NEW.p IN ('Пункт выдачи', 'А.Ячейка заказа', 'А.Пункт ячейки', 'А.Номер ячейки')
BEGIN
    SELECT RAISE(ABORT, 'Сначала подтвердите извлечение заказа.')
    WHERE OLD.p = 'Пункт выдачи' AND OLD.ctx = '()'
      AND (OLD.v <> NEW.v OR OLD.x <> NEW.x OR OLD.p <> NEW.p OR OLD.ctx <> NEW.ctx)
      AND EXISTS (SELECT 1 FROM fact WHERE x = OLD.x AND p = 'А.Ячейка заказа');

    SELECT RAISE(ABORT, 'Сначала подтвердите извлечение заказа.')
    WHERE OLD.p = 'А.Ячейка заказа' OR NEW.p = 'А.Ячейка заказа';

    SELECT RAISE(ABORT, 'Реквизиты ячейки постоянны.')
    WHERE OLD.p IN ('А.Пункт ячейки', 'А.Номер ячейки')
       OR NEW.p IN ('А.Пункт ячейки', 'А.Номер ячейки');
END;

CREATE TRIGGER cells_a_delete BEFORE DELETE ON fact
WHEN OLD.p IN ('Пункт выдачи', 'А.Пункт ячейки', 'А.Номер ячейки')
BEGIN
    SELECT RAISE(ABORT, 'Сначала подтвердите извлечение заказа.')
    WHERE OLD.p = 'Пункт выдачи' AND OLD.ctx = '()'
      AND EXISTS (SELECT 1 FROM fact WHERE x = OLD.x AND p = 'А.Ячейка заказа');

    SELECT RAISE(ABORT, 'Реквизиты ячейки постоянны.')
    WHERE OLD.p IN ('А.Пункт ячейки', 'А.Номер ячейки');
END;
