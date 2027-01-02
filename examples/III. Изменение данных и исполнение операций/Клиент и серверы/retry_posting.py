"""Повтор проведения после обрыва и откат при нехватке стульев."""


def main():
    import sqlite3
    from contextlib import closing
    from pathlib import Path
    from tempfile import TemporaryDirectory

    def connect():
        return closing(sqlite3.connect(path, isolation_level=None, timeout=5))

    schema = """
    CREATE TABLE doc(id TEXT PRIMARY KEY, version INTEGER, posted INTEGER);
    CREATE TABLE line(doc, n, item, qty, PRIMARY KEY(doc,n));
    CREATE TABLE opening(item TEXT PRIMARY KEY, qty INTEGER);
    CREATE TABLE job(cmd TEXT PRIMARY KEY, doc, expected, worker, attempt, result);
    CREATE TABLE movement(doc, n, item, delta, PRIMARY KEY(doc,n));
    INSERT INTO doc VALUES ('Н2',7,0);
    INSERT INTO line VALUES ('Н2',1,'Стол',2), ('Н2',2,'Стол',2), ('Н2',3,'Стул',4);
    INSERT INTO opening VALUES ('Стол',10), ('Стул',10);
    INSERT INTO job VALUES ('К1','Н2',7,'С1',1,NULL);
    CREATE VIEW stock AS
        SELECT o.item, o.qty + coalesce(sum(m.delta),0) AS balance
        FROM opening o LEFT JOIN movement m ON o.item=m.item
        GROUP BY o.item, o.qty;
    """

    def post(cmd, doc, version, worker, attempt, stop=""):
        with connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("""
                SELECT doc, expected, worker, attempt, result FROM job WHERE cmd=?
            """, (cmd,)).fetchone()
            if row is None or row[:2] != (doc, version):
                return "Ошибка команды"
            if row[4] is not None:
                return "Повтор", row[4]
            if row[2:4] != (worker, attempt):
                return "Чужая попытка"
            changed = db.execute("""
                UPDATE doc SET posted=1, version=version+1
                WHERE id=? AND version=? AND posted=0
            """, (doc, version)).rowcount
            if not changed:
                return "Документ изменён или проведён"
            for n, item, qty in db.execute(
                    "SELECT n,item,qty FROM line WHERE doc=? ORDER BY n", (doc,)):
                db.execute("INSERT INTO movement VALUES (?,?,?,?)", (doc, n, item, -qty))
                if stop == "после строки":
                    return "Обрыв"
            if db.execute("SELECT 1 FROM stock WHERE balance<0").fetchone():
                return "Нехватка"
            db.execute("UPDATE job SET result=? WHERE cmd=?", (version+1, cmd))
            if stop == "до фиксации":
                return "Обрыв"
            db.execute("COMMIT")
            if stop == "после фиксации":
                return "Обрыв"
            return "Проведено", version+1

    def retry():
        with connect() as db:
            return db.execute("""
                UPDATE job SET worker='С2', attempt=2
                WHERE cmd='К1' AND attempt=1 AND result IS NULL
            """).rowcount

    def state():
        with connect() as db:
            return (db.execute("SELECT version,posted FROM doc WHERE id='Н2'").fetchone(),
                    db.execute("SELECT count(*) FROM movement").fetchone()[0],
                    dict(db.execute("SELECT item,balance FROM stock")),
                    db.execute("SELECT result FROM job WHERE cmd='К1'").fetchone()[0])

    before = ((7,0), 0, {"Стол":10, "Стул":10}, None)
    after = ((8,1), 3, {"Стол":6, "Стул":6}, 8)
    args = ("К1","Н2",7)
    for point in ("после строки", "до фиксации", "после фиксации"):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "test.db"
            with connect() as db:
                db.executescript(schema)
            assert post(*args, "С1", 1, point) == "Обрыв"
            committed = point == "после фиксации"
            assert state() == (after if committed else before)
            assert retry() == (0 if committed else 1)
            if not committed:
                assert post(*args, "С1", 1) == "Чужая попытка"
            result = post(*args, "С2", 2)
            assert result == ("Повтор" if committed else "Проведено", 8)
            assert post(*args, "С1", 1) == ("Повтор", 8)
            assert post("К1","Н2",8,"С2",2) == "Ошибка команды"
            assert state() == after
            print(point, result, state())

    # Если стульев не хватает

    with TemporaryDirectory() as folder:
        path = Path(folder) / "stock.db"
        with connect() as db:
            db.executescript(schema)
            db.execute("UPDATE opening SET qty=3 WHERE item='Стул'")
        assert post(*args, "С1", 1) == "Нехватка"
        assert state() == ((7, 0), 0, {"Стол": 10, "Стул": 3}, None)
        with connect() as db:
            db.execute("UPDATE opening SET qty=10 WHERE item='Стул'")
        assert post(*args, "С1", 1) == ("Проведено", 8)
        assert state() == after


if __name__ == "__main__":
    main()
