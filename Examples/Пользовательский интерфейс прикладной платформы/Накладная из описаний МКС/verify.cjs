// Проверяем именно встроенный снимок и тот же движок, что запускается в окне.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const file=p=>fs.readFileSync(path.join(__dirname,p),'utf8').replace(/\r\n/g,'\n');
const html=file('Накладная.html'),engine=file('engine.js');
assert(html.includes(engine));
const model=JSON.parse(html.split('id="m-model">')[1].split('</script>')[0]);
const E=require('node:vm').runInThisContext(engine+';createEngine')(model);
const cfg=E.defaults(),doc=model.docs.Н2;
const [d,w]=E.keys;
const [a,b,x,y]=['Д5','Д6','Запасной','Отгрузочный'];
const universe=[[a,x],[a,y],[b,x],[b,y]];
const ref=JSON.stringify(model);
let checks=0;
function test(pairs,chosen){
  const draft=E.start(doc);
  E.change(draft,'Н.Организация','Фабрика');
  for(const [k,v] of Object.entries(chosen)) E.change(draft,k,v);
  const c={...cfg,pairs};
  const r=E.evaluate(doc,draft,c);
  const valid=pairs.filter(([p,q])=>(!chosen[d]||chosen[d]===p)&&(!chosen[w]||chosen[w]===q));
  for(const [i,key] of E.keys.entries()) {
    if(chosen[key]) continue;
    const expect=[...new Set(valid.map(z=>z[i]))].sort();
    const f=r.status[key];
    assert.deepEqual([...f.projection].sort(),expect);
    assert.equal(f.action,['Отказ','Подставить','Выбор'][expect.length]);
    if(expect.length===1)assert.equal(f.value,expect[0]);
    checks++;
  }
  assert.equal(r.ok,valid.length===1);
  if(r.ok){
    const after=E.accept(doc,draft,c,doc.version);
    assert.equal(after.version,doc.version+1);
    assert.deepEqual(E.keys.map(t=>after.head[t]),valid[0]);
  }else assert.throws(()=>E.accept(doc,draft,c,doc.version));
}
for(let mask=0;mask<16;mask++){
  const pairs=universe.filter((_,i)=>mask&(1<<i));
  test(pairs,{});
  for(const p of [a,b])test(pairs,{[d]:p});
  for(const q of [x,y])test(pairs,{[w]:q});
  for(const [p,q] of universe)test(pairs,{[d]:p,[w]:q});
}
assert.equal(checks,96);
console.log('Проверены 96 проекций и 64 явные пары');
const draft=E.start(doc);
E.change(draft,'Н.Организация','Фабрика');
E.change(draft,d,a);
assert.equal(E.evaluate(doc,draft,cfg).h[w],x);
const manual={...doc,origins:{[w]:'Вручную'}};
assert.equal(E.evaluate(manual,draft,cfg).status[w].waiting,true);
assert.equal(E.evaluate(manual,draft,cfg).status[w].batch,'Отказ');
assert.equal(E.evaluate(manual,draft,{...cfg,manual:'Подставить'}).ok,true);
assert.throws(()=>E.accept(doc,draft,cfg,doc.version-1));
const stale={...cfg,pairs:cfg.pairs.filter(p=>p[0]!==a)};
assert.throws(()=>E.accept(doc,draft,stale,doc.version));
const row=draft.rows[1];
assert(!E.editRow(draft,row.key,'Сумма','250',cfg));
assert.equal(E.evaluate(doc,draft,cfg).total,52000);
assert(E.editRow(draft,row.key,'Сумма','300',cfg));
assert.equal(E.evaluate(doc,draft,cfg).total,62000);
assert.equal(row.values['П.Количество'],3);
assert.equal(E.read(draft.rows[0],'Сумма'),20000);
assert.equal(E.read(draft.rows[1],'Грузовое место'),15);
const bounds=E.start(doc);
const key=bounds.rows[0].key;
assert(E.editRow(bounds,key,'П.Количество','1000000',cfg));
assert(!E.editRow(bounds,key,'П.Количество','1000001',cfg));
assert(!E.editRow(bounds,key,'Сумма','100000100',cfg));
assert(E.editRow(bounds,key,'Сумма','100000000',cfg));
assert(E.editRow(bounds,key,'П.Количество','2',cfg));
assert(E.editRow(bounds,key,'П.Цена','1000000000',cfg));
assert(!E.editRow(bounds,key,'П.Цена','1000000000.01',cfg));
assert(!E.editRow(bounds,key,'Сумма','2000000000.02',{...cfg,pin:'П.Количество'}));
assert.equal(JSON.stringify(model),ref);
console.log('Проверены ручное значение, устаревшая версия и отозванное разрешение, строки и итоги');
