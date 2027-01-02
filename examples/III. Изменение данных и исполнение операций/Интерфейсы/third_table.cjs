// Какой стол считать третьим при расчёте скидки.
(() => {
  const assert = require('node:assert/strict');
  const path = require('node:path');
  const dir = path.join(__dirname, 'Накладная из описаний МКС');
  const read = name => require('node:fs').readFileSync(path.join(dir, name), 'utf8').replace(/\r\n/g, '\n');
  const html = read('Накладная.html');
  const source = read('engine.js');
  assert(html.includes(source));
  const model = JSON.parse(html.split('id="m-model">')[1].split('</script>')[0]);
  const engine = require('node:vm').runInThisContext(source + ';createEngine')(model);
  const doc = model.docs.Н2;
  const cfg = {...engine.defaults(), pin: 'П.Количество'};
  const draft = engine.start(doc);
  assert(engine.editRow(draft, 'Н2.2', 'Сумма', '300', cfg));
  const changed = engine.accept(doc, draft, cfg, doc.version);

  function due(rows, percent, byPlace = true) {
    const items = rows.map(row => row.values);
    const total = items.reduce((sum, v) => sum + v['П.Количество'] * v['П.Цена'], 0);
    const lines = items.filter(v => v['П.Товар'] === 'Стол');
    if (byPlace) lines.sort((a, b) => a['Грузовое место'] - b['Грузовое место']);
    const tables = lines.flatMap(v => Array(v['П.Количество']).fill(v['П.Цена']));
    assert.equal(tables.length, 4);
    return total - tables[2] * percent / 100;
  }

  for (const [rows, rate, cents] of [
    [doc.rows, 50, 47000], [doc.rows, 25, 49500],
    [changed.rows, 50, 54500], [changed.rows, 25, 58250]
  ]) {
    assert.equal(due(rows, rate), cents);
    assert.equal(due([...rows].reverse(), rate), cents);
    console.log(rate, (cents / 100).toFixed(2));
  }
  assert.equal(due([...doc.rows].reverse(), 50, false), 47000);
  assert.equal(due([...changed.rows].reverse(), 50, false), 57000);
})();
