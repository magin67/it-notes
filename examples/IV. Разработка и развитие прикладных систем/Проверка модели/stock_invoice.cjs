// Четыре стола на складе. Какой способ пересчёта позволит провести Н2?
(() => {
  const assert = require('node:assert/strict');
  const {DatabaseSync} = require('node:sqlite');
  const path = require('node:path');
  const dir = path.join(__dirname, '..', '..', 'III. Изменение данных и исполнение операций', 'Интерфейсы', 'Накладная из описаний МКС');
  const read = name => require('node:fs').readFileSync(path.join(dir, name),'utf8').replace(/\r\n/g,'\n');
  const page = read('Накладная.html'), source = read('engine.js');
  assert(page.includes(source));
  const model = JSON.parse(page.split('id="m-model">')[1].split('</script>')[0]);
  const create = require('node:vm').runInThisContext(source + ';createEngine');
  function test(pin, fixed) {
    const client = create(model), server = create(model);
    const initial = model.docs.Н2;
    const command = {id:'К1', doc:'Н2', version:7, row:'Н2.2',
                     field:'Сумма', raw:'300', pin, fixed};

    function prepare(engine, doc, c) {
      const cfg = {...engine.defaults(), pin}, draft = engine.start(doc);
      const row = draft.rows.find(x => x.key === c.row);
      assert.equal(doc.version, c.version);
      assert.equal(c.doc, 'Н2');
      assert.equal(c.field, 'Сумма');
      assert.equal(c.pin, cfg.pin);
      assert.equal(row.values[c.pin], c.fixed);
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
      INSERT INTO stock VALUES ('Стол',4),('Стул',4);`);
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
    const stock = () => db.prepare('SELECT qty FROM stock ORDER BY item').all().map(r => r.qty);
    const count = () => db.prepare('SELECT count(*) AS n FROM movement').get().n;
    const invoice = () => db.prepare('SELECT data,posted FROM invoice').get();
    if (pin === 'П.Цена') {
      assert.throws(() => post(message), /Нехватка/);
      assert.deepEqual(stock(), [4,4]);
      assert.equal(count(), 0);
      assert.equal(invoice().posted, 0);
      assert.deepEqual(JSON.parse(invoice().data), initial);
      assert.equal(db.prepare('SELECT count(*) AS n FROM accepted').get().n, 0);
    } else {
      const result = post(message);
      assert.deepEqual(post(message), result);
      assert.deepEqual(result, {version:8,total:62000});
      assert.deepEqual(stock(), [0,0]);
      assert.equal(count(), 3);
      const changes = db.prepare('SELECT delta FROM movement ORDER BY n').all();
      assert.deepEqual(changes.map(r => r.delta), [-2,-2,-4]);
      assert.equal(invoice().posted, 1);
      assert.deepEqual(JSON.parse(invoice().data), preview.doc);
    }
    console.log(command.pin, stock(), count(), JSON.parse(invoice().data).version);
    db.close();
  }

  test('П.Цена', 10000);
  test('П.Количество', 2);
})();
