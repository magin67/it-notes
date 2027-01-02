// Накладная Н2. Одна команда изменяет количество и проводит документ.
(() => {
  const assert = require('node:assert/strict');
  const {DatabaseSync} = require('node:sqlite');
  const path = require('node:path');
  const dir = path.join(__dirname, '..', 'Интерфейсы', 'Накладная из описаний МКС');
  const read = name => require('node:fs').readFileSync(path.join(dir, name),'utf8').replace(/\r\n/g,'\n');
  const page = read('Накладная.html'), source = read('engine.js');
  assert(page.includes(source));
  const model = JSON.parse(page.split('id="m-model">')[1].split('</script>')[0]);
  const create = require('node:vm').runInThisContext(source + ';createEngine');
  const client = create(model), server = create(model);
  const initial = model.docs.Н2;
  const command = {id:'К1', doc:'Н2', version:7, row:'Н2.2',
                   field:'Сумма', raw:'300', pin:'П.Цена', price:10000};

  function prepare(engine, doc, c) {
    const cfg = engine.defaults(), draft = engine.start(doc);
    const row = draft.rows.find(x => x.key === c.row);
    assert.equal(doc.version, c.version);
    assert.equal(c.doc, 'Н2');
    assert.equal(c.field, 'Сумма');
    assert.equal(c.pin, cfg.pin);
    assert.equal(row.values[c.pin], c.price);
    assert(engine.editRow(draft, c.row, c.field, c.raw, cfg));
    return {total:engine.evaluate(doc,draft,cfg).total,
            doc:engine.accept(doc,draft,cfg,c.version)};
  }

  const preview = prepare(client, initial, command);
  assert.equal(preview.total, 62000);
  const db = new DatabaseSync(':memory:');
  db.exec(`
    CREATE TABLE invoice(id PRIMARY KEY, data, posted DEFAULT 0);
    CREATE TABLE stock(item PRIMARY KEY, qty);
    CREATE TABLE movement(doc, n, item, delta, PRIMARY KEY(doc,n));
    CREATE TABLE accepted(id PRIMARY KEY, request, result);
    INSERT INTO stock VALUES ('Стол',10),('Стул',10);`);
  db.prepare('INSERT INTO invoice(id,data) VALUES (?,?)').run('Н2',JSON.stringify(initial));

  function post(message) {
    const c = JSON.parse(message);
    db.exec('BEGIN IMMEDIATE');
    try {
      const old = db.prepare('SELECT * FROM accepted WHERE id=?').get(c.id);
      if (old) {
        assert.deepEqual(JSON.parse(old.request),c);
        db.exec('COMMIT');
        return JSON.parse(old.result);
      }
      const saved = db.prepare('SELECT * FROM invoice WHERE id=?').get(c.doc);
      assert.equal(saved.posted,0);
      const {doc,total} = prepare(server,JSON.parse(saved.data),c);
      const take = db.prepare('UPDATE stock SET qty=qty-? WHERE item=? AND qty>=?');
      const move = db.prepare('INSERT INTO movement VALUES (?,?,?,?)');
      doc.rows.forEach(({values:v},i) => {
        const item = v['П.Товар'], q = v['П.Количество'];
        if (take.run(q,item,q).changes !== 1) throw Error('Нехватка');
        move.run(c.doc,i+1,item,-q);
      });
      db.prepare('UPDATE invoice SET data=?,posted=1 WHERE id=?').run(JSON.stringify(doc),c.doc);
      const result = {version:doc.version,total};
      db.prepare('INSERT INTO accepted VALUES (?,?,?)').run(c.id,message,JSON.stringify(result));
      db.exec('COMMIT');
      return result;
    } catch(e) {
      db.exec('ROLLBACK');
      throw e;
    }
  }

  const message = JSON.stringify(command);
  db.exec("UPDATE stock SET qty=3 WHERE item='Стул'");
  assert.throws(() => post(message), /Нехватка/);
  assert.equal(db.prepare("SELECT qty FROM stock WHERE item='Стол'").get().qty,10);
  assert.equal(db.prepare("SELECT count(*) AS n FROM movement").get().n,0);
  assert.equal(db.prepare("SELECT count(*) AS n FROM accepted").get().n,0);
  assert.equal(db.prepare("SELECT posted FROM invoice").get().posted,0);
  db.exec("UPDATE stock SET qty=10 WHERE item='Стул'");
  post(message);
  const answer = post(message);
  assert.deepEqual(answer,{version:8,total:preview.total});
  assert.throws(() => post(JSON.stringify({...command,raw:'200'})));
  const balance = db.prepare('SELECT item,qty FROM stock ORDER BY item').all();
  assert.deepEqual(balance.map(x => x.qty),[5,6]);
  assert.equal(db.prepare('SELECT count(*) AS n FROM movement').get().n,3);
  const saved = JSON.parse(db.prepare("SELECT data FROM invoice").get().data);
  assert.deepEqual(saved,preview.doc);
  assert.deepEqual(db.prepare("SELECT delta FROM movement ORDER BY n").all().map(x=>x.delta),[-2,-3,-4]);
  console.log(answer,balance);
  db.close();
})();
