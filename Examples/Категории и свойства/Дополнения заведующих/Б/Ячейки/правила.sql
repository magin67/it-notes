-- Правила для таблицы fact в С1 + В1. Один адрес используют оба направления поиска.
CREATE VIEW "ЯБ1_Адреса" AS
    SELECT a.x AS Ячейка, a.v AS Пункт, b.v AS Номер
      FROM fact a JOIN fact b ON b.x = a.x
     WHERE a.p = 'Пункт ячейки' AND b.p = 'Номер ячейки'
       AND a.ctx = '()' AND b.ctx = '()';

CREATE INDEX "ЯБ1_Состав" ON fact(v,x) WHERE p='Ячейка заказа' AND ctx='()';

-- Оба порядка ввода свойств адреса допустимы. Проверяем пару, как только она полна.
CREATE TRIGGER "ЯБ1_Номер" AFTER INSERT ON fact
WHEN NEW.p IN ('Пункт ячейки','Номер ячейки')
BEGIN
    SELECT RAISE(ABORT,'Этот номер уже занят в данном пункте')
    WHERE EXISTS (SELECT 1 FROM "ЯБ1_Адреса" a JOIN "ЯБ1_Адреса" b
                    ON a.Пункт=b.Пункт AND a.Номер=b.Номер
                   WHERE a.Ячейка=NEW.x AND a.Ячейка<>b.Ячейка);
END;

-- write использует INSERT ... ON CONFLICT DO UPDATE. Повторное размещение
-- отвергаем до замены значения, даже если кладовщик указал прежнюю ячейку.
CREATE TRIGGER "ЯБ1_Ввод" BEFORE INSERT ON fact
WHEN NEW.p IN ('Пункт ячейки','Номер ячейки','Ячейка заказа','Пункт выдачи')
BEGIN
    SELECT RAISE(ABORT,'Адрес созданной ячейки нельзя менять')
    WHERE NEW.p IN ('Пункт ячейки','Номер ячейки')
      AND EXISTS (SELECT 1 FROM fact WHERE x=NEW.x AND p=NEW.p);
    SELECT RAISE(ABORT,'Заказ уже размещён. Сначала подтвердите извлечение')
    WHERE NEW.p='Ячейка заказа'
      AND EXISTS (SELECT 1 FROM fact WHERE x=NEW.x AND p=NEW.p);
    SELECT RAISE(ABORT,'Ячейка должна принадлежать пункту выдачи заказа')
    WHERE NEW.p='Ячейка заказа' AND (NEW.ctx<>'()' OR NOT EXISTS (
        SELECT 1 FROM "ЯБ1_Адреса" a JOIN fact f ON f.v=a.Пункт
        WHERE a.Ячейка=NEW.v AND f.x=NEW.x AND f.p='Пункт выдачи' AND f.ctx='()'));
    SELECT RAISE(ABORT,'Сначала подтвердите извлечение заказа')
    WHERE NEW.p='Пункт выдачи' AND EXISTS (
        SELECT 1 FROM fact f JOIN "ЯБ1_Адреса" a ON f.v=a.Ячейка
        WHERE f.x=NEW.x AND f.p='Ячейка заказа' AND a.Пункт<>NEW.v);
END;

-- Защищаем также UPDATE и удаление пункта. Извлечение снимает только
-- факт «Ячейка заказа». Другие свойства заказа, включая примечание, свободны.
CREATE TRIGGER "ЯБ1_Изменение" BEFORE UPDATE ON fact
WHEN OLD.p IN ('Пункт ячейки','Номер ячейки','Ячейка заказа','Пункт выдачи')
  OR NEW.p IN ('Пункт ячейки','Номер ячейки','Ячейка заказа','Пункт выдачи')
BEGIN
    SELECT RAISE(ABORT,'Нельзя заменить адрес или размещение')
    WHERE OLD.p<>'Пункт выдачи' OR NEW.p<>OLD.p OR NEW.x<>OLD.x OR NEW.ctx<>OLD.ctx;
    SELECT RAISE(ABORT,'Сначала подтвердите извлечение заказа')
    WHERE OLD.v<>NEW.v AND EXISTS (
        SELECT 1 FROM fact WHERE x=OLD.x AND p='Ячейка заказа');
END;

CREATE TRIGGER "ЯБ1_Удаление" BEFORE DELETE ON fact
WHEN OLD.p IN ('Пункт ячейки','Номер ячейки','Пункт выдачи')
BEGIN
    SELECT RAISE(ABORT,'Адрес созданной ячейки нельзя менять') WHERE OLD.p<>'Пункт выдачи';
    SELECT RAISE(ABORT,'Сначала подтвердите извлечение заказа')
    WHERE EXISTS (SELECT 1 FROM fact WHERE x=OLD.x AND p='Ячейка заказа');
END;
