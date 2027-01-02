"""Как выбирается первичный ключ ячейки и чем обеспечена уникальность второго ключа."""

import _description_paths


def main():
    from contextlib import closing
    from self_description import Model
    from storage import add_storage, attribute, key, create_tables

    m = Model()
    with closing(m.db) as db:
        print(m.rows("SELECT v FROM field WHERE x = ? AND a = ?", "А.Тип", "А.Тип"))
        add_storage(m)
        with m.change():
            m.category("Ячейки")
            m.include("Ячейки", "Бессылочные категории")
            attribute(m, "Ячейки", "Я.П", "Пункт", "Строки")
            attribute(m, "Ячейки", "Я.Н", "Номер", "Целые")
            attribute(m, "Ячейки", "Я.К", "Код", "Строки")
            key(m, "Ячейки", "По номеру", "Я.П", "Я.Н")
            key(m, "Ячейки", "По коду", "Я.П", "Я.К")
        create_tables(m, {"Ячейки": "Ячейки"})
        print(db.execute("SELECT sql FROM sqlite_master WHERE name = 'Ячейки'").fetchone()[0])


if __name__ == "__main__":
    main()
