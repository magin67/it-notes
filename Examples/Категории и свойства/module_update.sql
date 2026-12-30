-- № 65. Вызов в транзакции перехода П1 → П2. Данные остаются в той же таблице.
ALTER TABLE "Заявки" RENAME TO "Регистрация заявок";

ALTER TABLE "Регистрация заявок" ADD COLUMN "Источник"
    NOT NULL DEFAULT 'Не указан' CHECK (typeof("Источник") = 'text');

-- Категория «Заявки» из № 56 по-прежнему даёт две колонки.
CREATE VIEW "Заявки" AS SELECT "День", "Человек" FROM "Регистрация заявок";

CREATE TRIGGER "Записать заявку" INSTEAD OF INSERT ON "Заявки" BEGIN
    INSERT INTO "Регистрация заявок" ("День", "Человек") VALUES (NEW."День", NEW."Человек");
END;

CREATE TRIGGER "Исправить заявку" INSTEAD OF UPDATE ON "Заявки" BEGIN
    UPDATE "Регистрация заявок" SET "День" = NEW."День", "Человек" = NEW."Человек"
    WHERE "День" = OLD."День" AND "Человек" = OLD."Человек";
END;

CREATE TRIGGER "Отменить заявку" INSTEAD OF DELETE ON "Заявки" BEGIN
    DELETE FROM "Регистрация заявок" WHERE "День" = OLD."День" AND "Человек" = OLD."Человек";
END;
