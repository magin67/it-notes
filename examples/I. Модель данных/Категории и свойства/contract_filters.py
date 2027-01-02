"""Как выбрать договоры по покупателю и плательщику по двум описаниям."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Общие" / "МКС"))


def main():
    from self_description import Model
    from storage import attribute

    m = Model()
    with m.change():
        for c in ("Контрагенты", "Договоры", "Накладные"):
            m.category(c)
        for x in ("Школа", "Клуб", "Секция"):
            m.register(x, "Контрагенты")
        for code, c, name, t in [
            ("Д.Контрагент", "Договоры", "Контрагент", "Контрагенты"),
            ("Н.Покупатель", "Накладные", "Покупатель", "Контрагенты"),
            ("Н.Плательщик", "Накладные", "Плательщик", "Контрагенты"),
            ("Н.Договор", "Накладные", "Договор", "Договоры"),
        ]:
            attribute(m, c, code, name, t)
        for code, c in [("Атрибут владельца", "Категории"),
                        ("Источник владельца", "Атрибуты")]:
            m.prop(code, code, "Атрибуты")
            m.assign(c, code)
        m.put("Договоры", "Атрибут владельца", "Д.Контрагент")
        m.put("Н.Договор", "Источник владельца", "Н.Покупатель")
        for d, k in [("Д1", "Школа"), ("Д2", "Клуб"),
                     ("Д3", "Клуб"), ("Д4", "Клуб")]:
            m.register(d, "Договоры")
            m.field(d, "Д.Контрагент", k)

    def binding(doc, field):
        target = m.attr(field, "А.Тип")
        via = m.read(target, "Атрибут владельца")
        source = m.read(field, "Источник владельца")
        assert m.attr(via, "А.Категория") == target
        assert m.attr(source, "А.Категория") == m.attr(field, "А.Категория")
        assert m.attr(via, "А.Тип") == m.attr(source, "А.Тип")
        return via, m.attr(doc, source)

    def options(doc, field):
        via, owner = binding(doc, field)
        rows = m.rows("SELECT x FROM field WHERE a=? AND v=? ORDER BY x", via, owner)
        return [x for x, in rows]

    def valid(doc, field):
        via, owner = binding(doc, field)
        return m.attr(m.attr(doc, field), via) == owner

    with m.change():
        m.register("Н1", "Накладные")
        m.field("Н1", "Н.Покупатель", "Школа")
        m.field("Н1", "Н.Плательщик", "Клуб")
        assert options("Н1", "Н.Договор") == ["Д1"]
        m.field("Н1", "Н.Договор", "Д2")
    assert not valid("Н1", "Н.Договор")
    with m.change():
        m.db.execute("UPDATE fact SET v=? WHERE x=? AND p=?",
                     ("Н.Плательщик", "Н.Договор", "Источник владельца"))
    assert options("Н1", "Н.Договор") == ["Д2", "Д3", "Д4"]
    assert valid("Н1", "Н.Договор")
    with m.change():
        m.register("Д8", "Договоры")
        m.field("Д8", "Д.Контрагент", "Клуб")
    assert options("Н1", "Н.Договор") == ["Д2", "Д3", "Д4", "Д8"]
    m.db.close()


if __name__ == "__main__":
    main()
