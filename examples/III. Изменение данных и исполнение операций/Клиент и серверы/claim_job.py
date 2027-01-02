"""Два исполнителя и один номер попытки. Кому засчитать результат?"""


def main():
    import sqlite3
    from concurrent.futures import ThreadPoolExecutor
    from contextlib import closing
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from threading import Barrier

    def connect():
        return closing(sqlite3.connect(path, isolation_level=None, timeout=5))

    schema = """
    CREATE TABLE price(rev, item, amount NOT NULL, PRIMARY KEY(rev,item));
    CREATE TABLE installed(node, method, PRIMARY KEY(node,method));
    CREATE TABLE job(
        id INTEGER PRIMARY KEY, rev NOT NULL, item NOT NULL, method NOT NULL,
        attempt INTEGER NOT NULL DEFAULT 0, worker, until_tick, answer,
        UNIQUE(rev,item)
    );
    INSERT INTO price VALUES ('Р4','Стол',120), ('Р4','Стул',45);
    INSERT INTO installed VALUES ('С1','Чтение'), ('С2','Чтение');
    INSERT INTO job(id,rev,item,method)
        VALUES (1,'Р4','Стол','Чтение'), (2,'Р4','Стул','Чтение');
    CREATE VIEW eligible AS
        SELECT j.id, i.node FROM job j JOIN installed i ON j.method=i.method;
    """

    def claim(db, job, node, old, now):
        return db.execute("""
            UPDATE job SET worker=:node, attempt=attempt+1, until_tick=:now+10
            WHERE id=:job AND attempt=:old AND answer IS NULL
              AND (worker IS NULL OR until_tick<=:now)
              AND EXISTS (SELECT 1 FROM eligible WHERE id=:job AND node=:node)
        """, dict(job=job, node=node, old=old, now=now)).rowcount

    def compute(db, job):
        return db.execute("""
            SELECT amount FROM job JOIN price USING(rev,item) WHERE id=?
        """, (job,)).fetchone()[0]

    def finish(db, job, node, attempt, value):
        return db.execute("""
            UPDATE job SET answer=?
            WHERE id=? AND worker=? AND attempt=? AND answer IS NULL
        """, (value, job, node, attempt)).rowcount

    def compete(node):
        with connect() as db:
            old = db.execute("SELECT attempt FROM job WHERE id=1").fetchone()[0]
            gate.wait(timeout=5)
            return claim(db, 1, node, old, 0)

    with TemporaryDirectory() as folder:
        path = Path(folder) / "jobs.db"
        with connect() as db:
            db.executescript(schema)
            assert claim(db, 1, "С3", 0, 0) == 0
            gate = Barrier(2)
            with ThreadPoolExecutor(2) as pool:
                counts = list(pool.map(compete, ["С1", "С2"]))
            assert sorted(counts) == [0, 1]
            first, = db.execute("SELECT worker FROM job WHERE id=1").fetchone()
            second = "С2" if first == "С1" else "С1"
            late = compute(db, 1)
            assert claim(db, 1, second, 1, 9) == 0
            assert claim(db, 1, second, 1, 10) == 1
            assert finish(db, 1, first, 1, late) == 0
            assert claim(db, 1, first, 2, 20) == 1
            assert finish(db, 1, first, 1, late) == 0
            assert finish(db, 1, first, 3, compute(db, 1)) == 1
            assert finish(db, 1, first, 3, 120) == 0
            assert claim(db, 1, second, 3, 30) == 0
            assert claim(db, 2, second, 0, 0) == 1
            assert finish(db, 2, second, 1, compute(db, 2)) == 1
            print(db.execute("SELECT id, attempt, answer FROM job ORDER BY id").fetchall())


if __name__ == "__main__":
    main()
