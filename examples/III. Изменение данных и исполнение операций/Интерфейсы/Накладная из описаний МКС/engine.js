/* Снимок МКС плоский. В движке нет имён документов, договоров, складов и товаров. */
function createEngine(M) {
  const copy=x=>JSON.parse(JSON.stringify(x));
  const owns=(x,k)=>Object.prototype.hasOwnProperty.call(x,k);
  const spec=Object.fromEntries([...M.fields,...M.columns].map(f=>[f.id,f]));
  const keys=M.relation.fields;
  const [first,last]=keys;
  const ref=k=>M.refs[spec[k].type];
  const product=M.columns.find(f=>f.id===M.aggregate.arg);
  const fixed=()=>M.fields.filter(f=>!keys.includes(f.id));
  const defaults=()=>({pairs:copy(M.relation.pairs),pin:M.pinned,hidden:[],sources:Object.fromEntries(M.bindings.map(([k,,src])=>[k,src])),manual:M.registers[1].rows[3].at(-1)});
  function start(doc) {
    return {delta:{},rows:copy(doc.rows),locks:{},confirmed:{},bad:{},seq:doc.rows.length};
  }
  function rule(level,...args) {
    const reg=M.registers[level];
    const result=reg.table[args.join('/')];
    if(!result)throw Error('Не определён способ для '+args.join(', '));
    return {value:result[0],index:result[1],key:reg.codes[result[1]]};
  }
  const yn=v=>v?'Да':'Нет';
  function decision(given,valid,locked,n,origin,channel='Диалог',manual){
    const source=rule(0,yn(given),yn(valid),yn(!locked));
    const path=[source];
    if(source.value!=='Подобрать')return {path,action:source.value};
    const need=rule(1,n===0?'Ноль':n===1?'Один':'Больше',origin);
    if(need.index===3&&manual)need.value=manual;
    const via=rule(2,need.value,channel);
    return {path:[source,need,via],action:via.value};
  }
  const constraints=cfg=>[...M.bindings.map(([k,a])=>[k,a,cfg.sources[k]]),...M.equals];
  const textFor=(p)=>p.join(' / ');
  function pairsFor(h,cfg) {
    const conditions=constraints(cfg);
    const good=[],audit=[];
    for(const pair of cfg.pairs){
      const state={...h,[first]:pair[0],[last]:pair[1]};
      const failed=conditions.filter(([k,a,s])=>ref(k)[state[k]]?.[a]!==state[s]);
      if(!failed.length)good.push(pair);
      audit.push({pair,failed});
    }
    return {good,audit};
  }
  function evaluate(doc,draft,cfg) {
    const delta=draft.delta, h={...doc.head,...delta}, status={},errors=[],pending=[];
    const {good,audit}=pairsFor(h,cfg);
    const given=k=>owns(delta,k);
    const locked=k=>!!draft.locks[k];
    const typed=k=>given(k)||locked(k);
    const fits=(p,skip)=>keys.every((k,i)=>k===skip||!typed(k)||p[i]===h[k]);
    const allowed=good.filter(p=>fits(p));
    const oldStillPossible=keys.map((k,i)=>allowed.some(p=>p[i]===doc.head[k]));
    const incompatibleOld=oldStillPossible.every(Boolean)&&!allowed.some(p=>keys.every((k,i)=>p[i]===doc.head[k]));
    if(!allowed.length){
      if(!good.length){
        const base=cfg.pairs.length?audit:[];
        let failed=base.length?base[0].failed.filter(c=>base.every(x=>x.failed.includes(c))):[];
        const keysUsed=[...new Set((failed.length?failed:constraints(cfg)).map(c=>c[2]))];
        errors.push('Нет разрешённых пар для выбранных условий. '+keysUsed.map(k=>spec[k].title+' — '+h[k]).join(', ')+'.');
      }else{
        errors.push('Указанные значения несовместимы. Снимите закрепление или освободите один из введённых реквизитов.');
      }
    }
    for(const [i,k] of keys.entries()){
      const choices=[...new Set(good.filter(p=>fits(p,k)).map(p=>p[i]))].sort((a,b)=>a.localeCompare(b,'ru'));
      const projection=[...new Set(allowed.map(p=>p[i]))];
      const prev=doc.head[k], origin=doc.origins[k]||'Расчёт';
      const valid=oldStillPossible[i]&&!incompatibleOld;
      const answer=decision(given(k),valid,locked(k),projection.length,origin,'Диалог',cfg.manual);
      const batch=decision(given(k),valid,locked(k),projection.length,origin,'Загрузка',cfg.manual);
      let value=null,source='',waiting=false;
      if(given(k)){
        value=delta[k];source='Ввод';
      }else if(locked(k)){
        value=prev;source='Закреплено';
      }else if(answer.action==='Взять прежний'){
        value=prev;source=origin==='Вручную'?'Вручную':'Сохранено';
      }else if(answer.action==='Подставить'){
        value=projection[0];source='Авто';
      }else if(answer.action==='Подтверждение'){
        value=projection[0];
        waiting=draft.confirmed[k]!==value;
        source=waiting?'Подтвердите':'Подтверждено';
        if(waiting)pending.push(spec[k].title+' — подтвердите замену '+prev+' на '+value);
      }else if(answer.action==='Выбор'){
        source='Выбор';
      }
      h[k]=value;
      status[k]={...answer,batch:batch.action,value,source,waiting,prev,given:given(k),locked:locked(k),choices,projection,origin};
    }
    if(allowed.length&&keys.some(k=>!h[k])){
      const missing=keys.filter(k=>!h[k]).map(k=>spec[k].title);
      pending.push('Выберите '+missing.map(x=>'«'+x+'»').join(' или ')+'.');
    }
    for(const f of fixed()){
      if(f.required&&!String(h[f.id]??'').trim())errors.push('Заполните поле «'+f.title+'».');
      if(f.area==='Дата'&&h[f.id]&&!/^\d{4}-\d\d-\d\d$/.test(h[f.id]))errors.push('Проверьте дату документа.');
      if(f.kind==='Справочник'&&!owns(ref(f.id),h[f.id]))errors.push('Недопустимая ссылка в поле «'+f.title+'».');
    }
    const pair=keys.map(k=>h[k]);
    if(pair.every(Boolean)&&allowed.length&&!allowed.some(p=>p.every((x,i)=>x===pair[i]))){
      errors.push('Сочетание не разрешено. Проверьте оба значения.');
    }
    if(!draft.rows.length)errors.push('В накладной нужна хотя бы одна товарная позиция.');
    for(const item of Object.values(draft.bad))errors.push(item.reason);
    const total=draft.rows.reduce((s,r)=>s+read(r,M.aggregate.arg),0);
    if(!Number.isSafeInteger(total))errors.push('Слишком большая сумма документа.');
    const changed=Object.keys(delta).length>0||JSON.stringify(draft.rows)!==JSON.stringify(doc.rows)||
      keys.some(k=>h[k]!==doc.head[k])||Object.keys(draft.bad).length>0;
    return {h,status,good,allowed,audit,errors,pending,total,changed,ok:!errors.length&&!pending.length};
  }
  function change(d,k,v){
    if(d.locks[k])return;
    if(v===undefined)delete d.delta[k];
    else d.delta[k]=v;
    if(keys.includes(k)||M.fields.find(f=>f.id===k)?.kind==='Справочник')d.confirmed={};
  }
  function read(row,key){
    const f=spec[key],v=row.values;
    if(f.op==='Умножение')return v[f.args[0]]*v[f.args[1]];
    if(f.op==='Связь')return ref(f.args[0])[v[f.args[0]]][f.args[1]];
    return v[key];
  }
  const errKey=(id,key)=>id+'/'+key;
  function editRow(d,id,key,raw,cfg){
    const row=d.rows.find(r=>r.key===id), f=spec[key];
    if(!row||!f?.editable)throw Error('Позиция недоступна.');
    let dest=key,value=String(raw).trim(),message='';
    const fail=reason=>{d.bad[errKey(id,key)]={id,key,raw,reason:'Строка '+(d.rows.indexOf(row)+1)+'. '+reason};return false};
    if(!value&&!f.required&&f.op==='Хранимое')value=null;
    else if(f.kind==='Справочник'){
      if(!owns(ref(key),value))return fail('Выберите значение из списка.');
    }else if(f.kind==='Натуральное'){
      if(!/^\d+$/.test(value))return fail(f.title+' — нужно целое число.');
      value=Number(value);
    }else if(f.kind==='Рубли'){
      const match=/^(\d{1,14})(?:[,.](\d{1,2}))?$/.exec(value.replace(/\s/g,''));
      if(!match)return fail('Нужна неотрицательная сумма, не более двух цифр после запятой.');
      value=Number(match[1])*100+Number((match[2]||'').padEnd(2,'0'));
      if(!Number.isSafeInteger(value))return fail('Слишком большая сумма для точного расчёта.');
    }
    if(f.op==='Умножение'){
      const pin=cfg.pin, divisor=row.values[pin];
      dest=f.args.find(a=>a!==pin);
      if(!divisor)return fail('При нулевой цене сумма не определяет количество. Введите количество напрямую.');
      if(value%divisor)return fail(spec[dest].kind==='Натуральное'?'При этой цене не получается целое количество. Измените сумму.':'Цена не выражается целым числом копеек.');
      value=value/divisor;
    }
    const limit=spec[dest];
    if(value!=null&&limit.min!=null&&(value<limit.min||value>limit.max)){
      const show=x=>(limit.kind==='Рубли'?x/100:x).toLocaleString('ru-RU');
      return fail(limit.title+' — от '+show(limit.min)+' до '+show(limit.max)+'.');
    }
    const next={...row.values,[dest]:value};
    if(!Number.isSafeInteger(read({values:next},product.id)))return fail('Слишком большая сумма строки.');
    if(value!==row.values[dest])row.values=next;
    delete d.bad[errKey(id,key)];
    if(f.op==='Умножение')delete d.bad[errKey(id,dest)];
    if(product.args.includes(key))delete d.bad[errKey(id,product.id)];
    return true;
  }
  function add(d){
    const vals={};
    for(const f of M.columns.filter(f=>f.op==='Хранимое')){
      vals[f.id]=!f.required?null:f.kind==='Справочник'?Object.keys(ref(f.id))[0]:f.kind==='Рубли'?0:1;
    }
    const key='new.'+(++d.seq);
    d.rows.push({key,values:vals});
    return key;
  }
  function remove(d,id){
    d.rows=d.rows.filter(r=>r.key!==id);
    for(const [k,v] of Object.entries(d.bad))if(v.id===id)delete d.bad[k];
  }
  function accept(doc,d,cfg,ver){
    if(ver!==doc.version)throw Error('Версия документа изменилась. Сверьте изменения.');
    const r=evaluate(doc,d,cfg);
    if(!r.ok)throw Error([...r.errors,...r.pending].join(' '));
    const origins={...doc.origins};
    for(const k of keys){
      if(owns(d.delta,k)||d.confirmed[k]===r.h[k])origins[k]='Вручную';
      else if(r.h[k]!==doc.head[k])origins[k]='Расчёт';
    }
    return {head:copy(r.h),rows:copy(d.rows).map((o,i)=>({...o,key:'line.'+(i+1)})),origins,version:ver+1};
  }
  return {copy,spec,keys,first,last,ref,product,defaults,start,rule,decision,constraints,evaluate,change,read,errKey,editRow,add,remove,accept};
}
