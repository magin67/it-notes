"""Что записывать вместе с проведением и что можно поручить позже."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Общие" / "МКС"))


def main():
    from itertools import product
    from self_description import Model

    m = Model()
    db = m.db
    nodes = ("Н", "М1", "М2", "М3", "К", "У")
    with m.change():
        m.category("Изменения")
        for x in nodes:
            m.register(x, "Изменения")
        m.category("Виды условий")
        for kind in ("Совпадение", "Следование"):
            m.register(kind, "Виды условий")
        m.prop("Условие", "Условие", "Виды условий")
        m.assign("Изменения", "Условие", "Изменения")
        for x in nodes[1:5]:
            m.put("Н", "Условие", "Совпадение", x)
        m.put("У", "Условие", "Следование", "К")

    db.executescript("""
    CREATE VIEW edge AS
        SELECT x, ctx AS y FROM fact WHERE p='Условие'
        UNION
        SELECT ctx, x FROM fact WHERE p='Условие' AND v='Совпадение';
    CREATE VIEW reach AS
        WITH RECURSIVE path(x,y) AS (
            SELECT id,id FROM ref WHERE issuer='Изменения'
            UNION
            SELECT path.x, edge.y FROM path JOIN edge ON path.y=edge.x
        )
        SELECT * FROM path;
    CREATE VIEW together AS
        SELECT a.x,a.y FROM reach a JOIN reach b ON a.x=b.y AND a.y=b.x;
    """)

    def block(x):
        return {y for y, in db.execute("SELECT y FROM together WHERE x=?", (x,))}

    def test(strict, stock):
        accepted = []
        for bits in product((0, 1), repeat=len(nodes)):
            changes = {x for x, bit in zip(nodes, bits) if bit}
            h, a, b, c, k, u = bits
            graph_ok = all(y in changes for x,y in db.execute("SELECT * FROM edge")
                           if x in changes)
            expected = (h == a == b == c == k and u <= k
                        and (not strict or k == u))
            assert graph_ok == expected
            if graph_ok and stock - 2*a - 2*b >= 0 and 10 - 4*c >= 0:
                accepted.append(changes)
        return accepted

    core = set(nodes[:-1])
    assert block("Н") == core and block("У") == {"У"}
    assert test(False, 10) == [set(), core, set(nodes)]
    assert test(False, 3) == [set()]
    with m.change():
        db.execute("""UPDATE fact SET v='Совпадение'
                      WHERE x='У' AND p='Условие' AND ctx='К'""")
    assert block("Н") == set(nodes)
    assert test(True, 10) == [set(), set(nodes)]
    assert test(True, 3) == [set()]
    print("Проверено четыре варианта по 64 состояния")
    db.close()


if __name__ == "__main__":
    main()
