"""Три истории одной команды. Потеря ответа, повтор и изменение поручения."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Общие" / "МКС"))


def main():
    import json
    import sqlite3
    from collections import Counter
    from contextlib import closing
    from self_description import Model

    m = Model()
    with m.change():
        for category, members in [("Базы", ["База продаж", "База А"]),
                                  ("Склады", ["Склад А"]), ("Накладные", ["Н2"])]:
            m.category(category)
            for obj in members:
                m.register(obj, category)
        for owner, obj, prop, kind, value in [
            ("Накладные", "Н2", "База накладной", "Базы", "База продаж"),
            ("Накладные", "Н2", "Исполнитель", "Склады", "Склад А"),
            ("Склады", "Склад А", "База учёта движений", "Базы", "База А"),
            ("Склады", "Склад А", "Куда передавать копию остатков", "Базы", "База продаж")
        ]:
            m.prop(prop, prop, kind)
            m.assign(owner, prop)
            m.put(obj, prop, value)

    owner = m.read("Н2", "База накладной")
    site = m.read("Н2", "Исполнитель")
    source = m.read(site, "База учёта движений")
    copy = m.read(site, "Куда передавать копию остатков")
    m.db.close()

    def stock(w):
        return tuple(w.execute("SELECT 4-coalesce(sum(q),0) FROM moves WHERE item=?",
                               (item,)).fetchone()[0] for item in ("Стол", "Стул"))

    def execute(w, key, body):
        with w:
            w.execute("BEGIN IMMEDIATE")
            old = w.execute("SELECT body,ok FROM log WHERE id=?", (key,)).fetchone()
            if old:
                if old[0] != body:
                    raise ValueError("Изменили поручение")
                return old[1]
            need = Counter()
            rows = json.loads(body)
            ok = bool(rows)
            for item, place, q, price in rows:
                if item not in ("Стол", "Стул") or type(q) is not int or q <= 0:
                    ok = False
                    break
                need[item] += q
            tables, chairs = stock(w)
            ok = ok and need["Стол"] <= tables and need["Стул"] <= chairs
            if ok:
                w.executemany("INSERT INTO moves VALUES(?,?,?,?)",
                              [(key, i, row[0], row[2]) for i, row in enumerate(rows, 1)])
            w.execute("INSERT INTO log VALUES(?,?,?)", (key, body, ok))
            return ok

    requests = {
        "К1": [["Стол", 12, 2, 100], ["Стол", 15, 2, 150], ["Стул", 0, 4, 30]],
        "К2": [["Стол", 8, 4, 100]],
    }

    def warehouse():
        w = sqlite3.connect(":memory:")
        w.executescript("""
            CREATE TABLE moves(id, line, item, q, PRIMARY KEY(id,line));
            CREATE TABLE log(id PRIMARY KEY, body, ok);
        """)
        return w

    def run(case, fix_price=False):
        with closing(sqlite3.connect(":memory:")) as s, closing(warehouse()) as w:
            db = {"База продаж": s, "База А": w}
            s, w = db[owner], db[source]
            assert db[copy] is s and s is not w
            s.executescript("""
                CREATE TABLE invoice(version, posted, total);
                INSERT INTO invoice VALUES(7,0,520);
                CREATE TABLE request(id PRIMARY KEY, body, answer);
                CREATE TABLE snapshot(revision, tables_left, chairs_left);
            """)
            rows = list(requests["К1"])
            if fix_price:
                rows[1] = ["Стол", 15, 3, 100]
            initial = stock(w)
            with s:
                s.execute("INSERT INTO snapshot VALUES(0,?,?)", initial)
                s.execute("INSERT INTO request VALUES('К1',?,NULL)", (json.dumps(rows),))
            packet = s.execute("SELECT id,body FROM request").fetchone()
            if case == "Б":
                execute(w, *packet)  # ответ теряется
            pending = tuple(s.iterdump())

            def state():
                return stock(w), w.execute("SELECT count(*) FROM moves").fetchone()[0]

            before = state()
            assert before == (((0, 0), 3) if case == "Б" and not fix_price else ((4, 4), 0))
            ok = execute(w, *packet)  # повтор
            if case == "В":
                late = execute(w, *packet)  # пришёл первый экземпляр
                assert late == ok
            with s:
                s.execute("UPDATE request SET answer=?", (ok,))
                if ok:
                    total = sum(q * price for _, _, q, price in json.loads(packet[1]))
                    s.execute("UPDATE invoice SET version=8, posted=1, total=?", (total,))
            doc = s.execute("SELECT * FROM invoice").fetchone()
            assert doc == ((7, 0, 520) if fix_price else (8, 1, 620))
            assert state() == (((4, 4), 0) if fix_price else ((0, 0), 3))
            print(case, before, "→", state(), "Н2", doc)
            return pending

    views = [run(case) for case in ("А", "Б", "В")]
    assert views[0] == views[1] == views[2]
    _ = run("Б", fix_price=True)

    # К1 и К2 пока только заявки. Каждую доставим дважды.
    for first, second in (("К1", "К2"), ("К2", "К1")):
        with closing(warehouse()) as w:
            for key in (first, second, first, second):
                assert execute(w, key, json.dumps(requests[key])) == (key == first)
            assert stock(w) == ((0, 0) if first == "К1" else (0, 4))

    # Повтор или новая правка

    with closing(warehouse()) as w:
        rows = list(requests["К1"])
        body = json.dumps(rows)
        first = execute(w, "К1", body)
        again = execute(w, "К1", body)
        assert first == again == 1 and stock(w) == (0, 0)
        rows[1] = ["Стол", 15, 3, 100]
        try:
            execute(w, "К1", json.dumps(rows))
        except ValueError as error:
            print(error)
        else:
            raise AssertionError("Приняли изменённое поручение")
        assert w.execute("SELECT count(*) FROM moves").fetchone() == (3,)

        for key, q in (("К3", -1), ("К4", 0)):
            assert execute(w, key, json.dumps([["Стол", 12, q, 100]])) == 0
        assert stock(w) == (0, 0)
        assert w.execute("SELECT count(*) FROM moves").fetchone() == (3,)


if __name__ == "__main__":
    main()
