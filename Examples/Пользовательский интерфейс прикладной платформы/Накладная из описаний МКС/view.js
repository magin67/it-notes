const root=document.getElementById('mks-study');
const $=id=>root.querySelector('#'+id);
const M=JSON.parse($('m-model').textContent);
const E=createEngine(M);
const {keys,first,last,spec}=E;
const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const paths={
 save:'M5 3h11l5 5v12H3V3h2z M7 3v6h9V3 M7 20v-7h10v7',
 undo:'M3 11h11a6 6 0 1 1 0 12 M3 11l6-6 M3 11l6 6',
 add:'M12 5v14M5 12h14', remove:'M4 6h16M9 6V3h6v3M6 6l1 15h10l1-15M10 11v5M14 11v5',
 lock:'M6 10h12v11H6z M8 10V7a4 4 0 0 1 8 0v3 M12 14v3',
 open:'M6 10h12v11H6z M8 10V7a4 4 0 0 1 8 0 M12 14v3',
 clear:'M6 6l12 12 M6 18L18 6', check:'M4 12l5 5L20 6',
 file:'M6 3h8l5 5v13H6z M13 3v6h6 M9 13h7 M9 17h5',
 grid:'M3 4h18v16H3z M3 9h18 M3 14h18 M10 4v16',
 logic:'M3 3h6v6H3z M15 15h6v6h-6z M3 15h6v6H3z M6 9v6 M6 12h12v3'
};
const icon=name=>'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+paths[name]+'"/></svg>';
const fmt=(v,edit=false)=>edit?(v/100).toFixed(2).replace('.',','):new Intl.NumberFormat('ru-RU',{minimumFractionDigits:2,maximumFractionDigits:2}).format(v/100);
const options=(list,v,labels)=>list.map(x=>'<option value="'+esc(x)+'"'+(x===v?' selected':'')+'>'+esc(labels?.[x]??x)+'</option>').join('');
const btn=(action,text,cls='',attrs='')=>'<button type="button" class="cursor-interaction '+cls+'" data-act="'+action+'" '+attrs+'>'+text+'</button>';
const ico=(action,pic,name,extra='',cls='')=>btn(action,icon(pic),'ghost icon '+cls,'aria-label="'+esc(name)+'" title="'+esc(name)+'" '+extra);
const area=a=>M.fields.find(f=>f.area===a);
const number=area('Номер').id;
const currency=area('Валюта').id;
const comment=area('Примечание').id;
const unit=()=>M.currencies[doc().head[currency]]||doc().head[currency];
const allIds=Object.keys(M.docs);
// В отдельном примере не читаем и не перезаписываем сохранённые документы.
const demo=location.hash==='#demo';
const storageName='it-notes.invoice.44.v1';
let persist=!demo;
const readLocal=()=>{if(!persist)return null;try{return JSON.parse(localStorage.getItem(storageName)||'null')}catch{persist=false;return null}};
function fresh(){
  return {schema:1,docs:E.copy(M.docs),cfg:E.defaults(),current:M.initial,drafts:{},section:0,sort:null};
}
function restore(input){
  const def=fresh();
  if(input?.schema!==1||!input.cfg||!allIds.includes(input.current))return def;
  try{
    for(const key of allIds)E.evaluate(input.docs[key],input.drafts?.[key]||E.start(input.docs[key]),input.cfg);
    return {...def,...input};
  }catch{return def}
}
let state=restore(readLocal());
const doc=()=>state.docs[state.current];
const current=()=>state.drafts[state.current]??(state.drafts[state.current]=E.start(doc()));
const result=()=>E.evaluate(doc(),current(),state.cfg);
const page=$('m-page');
const picker=$('m-doc');
let message='';
function remember(){
  if(persist){
    try{localStorage.setItem(storageName,JSON.stringify({...state,drafts:{},section:0,sort:null}))}
    catch{persist=false}
  }
}
function note(s=''){message=s;$('m-feedback').textContent=s}
function bar(){
  const r=result();
  const sections=[['file','Документ'],['grid','Макеты'],['logic','Расчёт']];
  $('mnav').innerHTML=sections.map(([pic,t],i)=>btn('section',icon(pic)+t,'','data-index="'+i+'" aria-pressed="'+(state.section===i)+'"')).join('');
  picker.innerHTML=allIds.map(id=>{
    const mark=state.drafts[id]&&E.evaluate(state.docs[id],state.drafts[id],state.cfg).changed?' •':'';
    return options([id],state.current,{[id]:id+' · № '+state.docs[id].head[number]+mark});
  }).join('');
  $('m-store').textContent=demo?'Повтор опыта · данные до перезагрузки':persist?'Учебные данные · на этом устройстве':'Учебные данные · до перезагрузки';
  note(message);
}
function render(preserveFocus=false){
  const active=preserveFocus&&root.contains(document.activeElement)?document.activeElement.id:null;
  bar();
  page.innerHTML=[documentPage,settingsPage,logicPage][state.section](result());
  if(active)document.getElementById(active)?.focus({preventScroll:true});
}
function headField(f,r){
  const k=f.id,h=r.h,s=r.status[k],v=h[k],i=M.fields.indexOf(f);
  const id='mf'+i;
  const flag=(s?.waiting||!v&&s)?'need':doc().head[k]!==v?'edited':'';
  let control,aux='';
  if(s){
    aux='<span class="row"><span class="origin">'+esc(s.source)+'</span>';
    if(s.given&&!s.locked)aux+=ico('release','clear','Снять ручной выбор. '+f.title,'data-field="'+k+'"','mini');
    aux+=ico('lock',s.locked?'lock':'open',(s.locked?'Освободить':'Закрепить')+' · '+f.title,
      'data-field="'+k+'" aria-pressed="'+s.locked+'" '+(!v?'disabled':''),'mini')+'</span>';
  }
  if(!f.editable){
    control='<div class="val" id="'+id+'">'+esc(v)+(M.currencies[v]?' · '+esc(M.currencies[v]):'')+'</div>';
  }else if(f.kind==='Справочник'){
    const vals=s?[...s.choices]:Object.keys(E.ref(k));
    if(v&&!vals.includes(v))vals.unshift(v);
    const names={};
    if(s){
      const attrs=Object.keys(Object.values(E.ref(k))[0]||{});
      if(attrs.length>1)for(const x of vals)names[x]=x+' · № '+E.ref(k)[x][attrs.at(-1)];
      if(v&&!s.choices.includes(v))names[v]=v+' · недопустимо';
    }
    const empty=!v?'<option value="" selected disabled>'+(vals.length?'Выберите…':'Нет вариантов')+'</option>':'';
    control='<select class="cursor-interaction" data-head="'+k+'" id="'+id+'" '+(s?.locked||!vals.length?'disabled':'')+'>'+empty+options(vals,v,names)+'</select>';
  }else{
    control='<input id="'+id+'" data-head="'+k+'" maxlength="140" value="'+esc(v)+'">';
  }
  return '<div class="'+flag+(s&&v&&!s.choices.includes(v)?' invalid':'')+'"><div class="label"><label for="'+id+'">'+esc(f.title)+'</label>'+aux+'</div>'+control+'</div>';
}
function notices(r){
  const msgs=[...new Set([...r.errors,...r.pending])];
  const buttons=keys.filter(k=>r.status[k].waiting).map(k=>btn('confirm',icon('check')+'Принять '+esc(r.h[k]),'small','data-field="'+k+'"')).join('');
  if(msgs.length)return '<div class="notice '+(r.errors.length?'bad':'warn')+'" role="'+(r.errors.length?'alert':'status')+'">'+msgs.map(t=>'<p>'+esc(t)+'</p>').join('')+(buttons?'<div class="row" style="margin-top:6px">'+buttons+'</div>':'')+'</div>';
  const changed=keys.filter(k=>r.status[k].source==='Авто').map(k=>spec[k].title+' — '+r.h[k]);
  return changed.length?'<div class="notice good" role="status">Подставлено автоматически. '+esc(changed.join(' · '))+'</div>':'';
}
function documentPage(r){
  const meta=M.fields.filter(f=>['Дата','Номер'].includes(f.area)).map(f=>'<label>'+f.title+' <input data-head="'+f.id+'" type="'+(f.area==='Дата'?'date':'text')+'" maxlength="18" value="'+esc(r.h[f.id])+'"></label>').join('');
  return '<div class="spread"><div><div class="row"><h1>'+esc(M.title)+'</h1><span id="m-flag"></span></div><div class="row meta">'+meta+'</div></div>'+
    '<div class="actions">'+btn('cancel',icon('undo')+'Отменить','ghost','id="m-cancel"')+btn('save',icon('save')+'Сохранить','main','id="m-save"')+'</div></div>'+
    '<div class="fields">'+M.fields.filter(f=>!['Дата','Номер','Примечание'].includes(f.area)).map(f=>headField(f,r)).join('')+'</div>'+
    '<div id="m-note" aria-live="polite">'+notices(r)+'</div>'+
    '<div class="panel"><div class="spread"><div class="row"><h2>'+M.lines.title+'</h2><span class="badge">'+current().rows.length+'</span></div>'+
    btn('add',icon('add')+'Добавить строку')+'</div><div class="scroll">'+itemsTable()+'</div></div>'+
    '<div class="spread totals"><label class="comment"><span class="label">'+spec[comment].title+'</span><input data-head="'+comment+'" maxlength="140" placeholder="Необязательно" value="'+esc(r.h[comment])+'"></label>'+
    '<div class="end"><span class="muted">'+esc(M.aggregate.title)+'</span><strong class="total" id="m-total" aria-live="polite"></strong></div></div>';
}
function refresh(r=result()){
  if(state.section!==0)return;
  $('m-total').textContent=fmt(r.total)+' '+unit();
  $('m-note').innerHTML=notices(r);
  $('m-flag').innerHTML='<span class="badge '+(!r.ok?'warn':'')+'">'+(!r.ok?'Проверка':r.changed?'Черновик':'Сохранено')+' · v'+doc().version+'</span>';
  $('m-save').disabled=!r.ok||!r.changed;
  $('m-cancel').disabled=!r.changed&&!Object.keys(current().locks).length;
}
function itemsTable(){
  const cols=M.columns.filter(f=>!state.cfg.hidden.includes(f.id));
  const sort=state.sort;
  const d=current(),sorted=d.rows.slice();
  if(sort)sorted.sort((a,b)=>{
    const u=E.read(a,sort.id),v=E.read(b,sort.id);
    return sort.sign*(typeof u==='number'||typeof v==='number'?(u??-1)-(v??-1):String(u||'').localeCompare(String(v||''),'ru'));
  });
  const sizes=cols.map(f=>f.op==='Связь'?7:f.kind==='Справочник'?21:!f.required&&f.op==='Хранимое'?15:f.op==='Умножение'?17:14);
  const sum=sizes.reduce((x,y)=>x+y,0);
  const title=f=>esc(f.title)+(f.kind==='Рубли'?', '+unit():'');
  const numeric=f=>['Натуральное','Рубли'].includes(f.kind);
  const header=cols.map(f=>{
    const mode=sort?.id===f.id?sort.sign>0?'ascending':'descending':'none';
    return '<th class="'+(numeric(f)?'num':'')+'" aria-sort="'+mode+'">'+btn('sort',title(f)+(mode==='none'?'':mode==='ascending'?' ↑':' ↓'),'ghost','data-field="'+f.id+'"')+'</th>';
  }).join('');
  return '<table class="items" aria-label="'+M.lines.title+'"><colgroup><col style="width:5%">'+sizes.map(n=>'<col style="width:'+(89*n/sum)+'%">').join('')+'<col style="width:6%"></colgroup><thead><tr><th>№</th>'+header+'<th aria-label="Действия"></th></tr></thead><tbody>'+
    sorted.map(row=>{
      const pos=d.rows.indexOf(row)+1;
      const cells=cols.map(f=>{
        const k=f.id,v=E.read(row,k),bad=d.bad[E.errKey(row.key,k)];
        const attrs=' data-line="'+row.key+'" data-key="'+k+'" aria-label="'+f.title+', строка '+pos+'"';
        const val=bad?bad.raw:f.kind==='Рубли'?fmt(v,true):v;
        const cell=!f.editable?esc(val):f.kind==='Справочник'?'<select class="cursor-interaction"'+attrs+'>'+options(Object.keys(E.ref(k)),v)+'</select>':'<input inputmode="'+(f.kind==='Рубли'?'decimal':'numeric')+'" maxlength="18"'+attrs+' value="'+esc(val)+'" aria-invalid="'+!!bad+'">';
        return '<td class="'+(numeric(f)?'num':'')+'">'+cell+'</td>';
      }).join('');
      return '<tr data-position="'+pos+'"><td class="muted">'+pos+'</td>'+cells+'<td>'+ico('remove','remove','Удалить строку '+pos,'data-pos="'+pos+'"','danger')+'</td></tr>';
    }).join('')+'</tbody></table>';
}
function sectionTop(t){
  return '<div class="spread"><h1>'+t+'</h1>'+btn('section',icon('file')+'К документу','main','data-index="0"')+'</div>';
}
function setting(id,label,body){
  return '<label><span class="label">'+esc(label)+'</span><select class="cursor-interaction" data-config="'+id+'" id="cfg-'+id+'">'+body+'</select></label>';
}
const labelMap=list=>Object.fromEntries(list.map(k=>[k,spec[k].title]));
function settingsPage(r){
  const cfg=state.cfg, lefts=Object.keys(E.ref(first)),rights=Object.keys(E.ref(last));
  const sourceFields=M.fields.filter(f=>f.type===spec[cfg.sources[first]].type).map(f=>f.id);
  const warehouses=rights.map(t=>'<th class="matrix">'+esc(t)+'</th>').join('');
  const matrix=lefts.map(u=>{
    const values=Object.values(E.ref(first)[u]).slice(0,3);
    const row=rights.map(v=>{
      const yes=cfg.pairs.some(p=>p[0]===u&&p[1]===v);
      return '<td class="matrix '+(yes?'yes':'')+'"><input class="cursor-interaction" type="checkbox" data-left="'+esc(u)+'" data-right="'+esc(v)+'" aria-label="'+esc(u+' · '+v)+'" '+(yes?'checked':'')+'></td>';
    }).join('');
    return '<tr><td><b>'+esc(u)+'</b></td><td class="muted">'+esc(values.join(' · '))+'</td>'+row+'</tr>';
  }).join('');
  const toggles=M.columns.filter(f=>f.op==='Связь'||(!f.required&&f.op==='Хранимое')).map(f=>{
    return '<label class="check"><input class="cursor-interaction" type="checkbox" data-column="'+f.id+'" '+(cfg.hidden.includes(f.id)?'':'checked')+'>Показывать «'+esc(f.title)+'»</label>';
  }).join('');
  const source=setting('source','Источник владельца · '+spec[first].title,options(sourceFields,cfg.sources[first],labelMap(sourceFields)));
  const pin=setting('pin','Что закреплено при вводе суммы',options(E.product.args,cfg.pin,labelMap(E.product.args)));
  const manual=setting('manual','Единственная замена ручного значения · Р3',options(['Подтверждение','Подставить'],cfg.manual,{'Подтверждение':'Запрашивать подтверждение','Подставить':'Подставлять автоматически'}));
  return sectionTop('Макеты')+'<div class="muted" style="margin-top:8px">Настройки действуют на обе накладные. Изменения видны сразу.</div>'+
   '<div class="panel"><div class="spread"><h2>'+esc(M.relation.name)+'</h2><span class="badge">'+esc(M.relation.fields.map(k=>spec[k].title).join(' × '))+'</span></div>'+
   '<div class="scroll"><table style="min-width:570px"><thead><tr><th>'+spec[first].title+'</th><th>Контрагент · Организация · Валюта</th>'+warehouses+'</tr></thead><tbody>'+matrix+'</tbody></table></div>'+
   '<div class="row" style="margin-top:10px" aria-live="polite"><span class="muted">'+state.current+' · Возможные пары</span>'+summaryPairs(r.good)+'</div></div>'+
   '<div class="cols2">'+source+pin+manual+'<div>'+toggles+'</div></div><div class="panel spread">'+
   btn('defaults',icon('undo')+'Исходные настройки','ghost')+'<span class="hint">Документы сохраняются отдельно от макетов.</span></div>';
}
const summaryPairs=list=>list.length?list.map(p=>'<span class="badge">'+esc(p.join(' · '))+'</span>').join(''):'<span class="badge bad">Нет решений</span>';
function logicPage(r){
  const reg=M.registers;
  const row=(a)=>'<tr>'+a.map(x=>'<td>'+esc(x)+'</td>').join('')+'</tr>';
  const table=(heads,rows)=>'<div class="scroll"><table style="min-width:480px"><thead><tr>'+heads.map(x=>'<th>'+esc(x)+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row).join('')+'</tbody></table></div>';
  const describe=k=>spec[k]?.title||k;
  const trace=keys.map(k=>{
    const s=r.status[k];
    const steps=s.path.map(a=>a.key+' → '+a.value);
    const conflict=!r.allowed.length;
    const verdict=conflict?'Несовместимо':s.value||s.projection.join(', ')||'—';
    const batch=s.batch==='Проверить ввод'||s.batch==='Взять прежний'?'Принять':s.batch;
    return [describe(k),s.prev+' · '+s.origin,steps.join(' / '),verdict,conflict?'Отказ':batch];
  });
  const rules=reg.map((t,i)=>'<details><summary class="cursor-interaction">'+esc(t.name)+' · '+t.rows.length+'</summary>'+
    table(['Код',...t.cols],t.rows.map((row,j)=>[t.codes[j],...row.slice(0,-1),i===1&&j===3?state.cfg.manual:row.at(-1)]))+'</details>').join('');
  const audit=r.audit.map(({pair,failed})=>{
    const reason=failed.map(([k,a,s])=>{
      const ref=pair[keys.indexOf(k)],actual=E.ref(k)[ref]?.[a];
      return ref+' · '+a.slice(a.indexOf('.')+1)+' «'+actual+'» ≠ «'+r.h[s]+'»';
    }).join(' / ');
    return [...pair,reason||(!r.allowed.includes(pair)?'Ограничено ручным выбором':'Подходит')];
  });
  const bindings=E.constraints(state.cfg).map(([k,a,s])=>[k,a,s,r.h[s]]);
  return sectionTop('Расчёт по описаниям')+'<div class="row" style="margin-top:14px">'+summaryPairs(r.allowed)+'</div>'+
    '<div class="panel"><h2>Выбор способа</h2>'+table(['Вход','Было','Путь по регистрам','Результат','При загрузке'],trace)+'</div>'+
    '<div class="panel"><h2>Проверка разрешённых пар</h2>'+table([spec[first].title,spec[last].title,'Результат'],audit)+'</div>'+
    '<details><summary class="cursor-interaction">Подчинённость и равенства</summary>'+table(['Атрибут','По ссылке','Источник','Значение'],bindings)+'</details>'+
    '<details><summary class="cursor-interaction">Атрибуты и свойства</summary>'+table(['Категория','Поле','Тип','Получение'],[...M.fields,...M.columns,M.aggregate].map(f=>[M.columns.includes(f)?M.lines.type:M.category,f.title,f.type,f.op+(f.args?' · '+f.args.join(', '):f.arg?' · '+f.arg:'')]))+'</details>'+
    '<div class="panel"><h2>Регистры правил</h2>'+rules+'</div>';
}
function commit(){
  const disk=readLocal();
  if(disk?.docs&&disk.docs[state.current].version!==doc().version){
    note('В другом окне уже есть новая версия. Текущая правка не записана.');return false;
  }
  if(disk?.cfg&&JSON.stringify(disk.cfg)!==JSON.stringify(state.cfg)){
    note('Макеты изменены в другом окне. Обновите форму перед сохранением.');return false;
  }
  const id=state.current, next=E.accept(doc(),current(),state.cfg,doc().version);
  if(disk)for(const key of allIds){
    if(key===id||disk.docs[key].version===state.docs[key].version)continue;
    if(state.drafts[key]&&E.evaluate(state.docs[key],state.drafts[key],state.cfg).changed){
      note('Документ '+key+' был изменён в другом окне. Сначала сверьте правки.');return false;
    }
    state.docs[key]=disk.docs[key];delete state.drafts[key];
  }
  state.docs[id]=next;
  delete state.drafts[id];
  state.sort=null;
  note('Сохранена версия '+next.version);
  return true;
}
function updateConfig(){
  for(const draft of Object.values(state.drafts))draft.confirmed={};
  note('Макеты применены');
  const disk=readLocal();
  if(disk?.docs&&allIds.some(id=>state.docs[id].version!==disk.docs[id].version)){
    note('Изменения макета действуют в этом окне. На устройстве есть более новая версия.');
    return;
  }
  remember();
}
function normalizeRowInput(el,final){
  const key=el.dataset.key,id=el.dataset.line, d=current(),row=d.rows.find(x=>x.key===id);
  const good=E.editRow(d,id,key,el.value,state.cfg);
  const tr=el.closest('tr');
  for(const input of tr.querySelectorAll('input[data-line]')){
    const k=input.dataset.key;
    const invalid=d.bad[E.errKey(id,k)];
    input.setAttribute('aria-invalid',String(!!invalid));
    if(invalid||input===el&&!final)continue;
    const val=E.read(row,k);
    input.value=spec[k].kind==='Рубли'?fmt(val,true):val??'';
  }
  if(good&&spec[key].op==='Умножение')note('Сохранено значение поля «'+spec[state.cfg.pin].title+'»');
  return good;
}
function paint(focus=false){render(focus);refresh()}
root.addEventListener('input',e=>{
  const el=e.target;
  if(el.tagName!=='INPUT'||el.type==='checkbox')return;
  note();
  if(el.dataset.line)normalizeRowInput(el,false);
  else if(el.dataset.head)E.change(current(),el.dataset.head,el.value);
  else return;
  refresh();
});
root.addEventListener('change',e=>{
  const t=e.target,a=t.dataset,d=current();
  if(t===picker){
    state.current=t.value;state.sort=null;note();
  }else if(a.head){
    if(t.tagName==='INPUT'){refresh();return}
    E.change(d,a.head,t.value);note();
  }else if(a.line){
    normalizeRowInput(t,true);
    if(t.tagName==='INPUT'){refresh();return}
  }else if(a.left){
    const pair=[a.left,a.right];
    if(t.checked)state.cfg.pairs.push(pair);
    else state.cfg.pairs=state.cfg.pairs.filter(p=>p[0]!==a.left||p[1]!==a.right);
    updateConfig();
  }else if(a.column){
    if(!t.checked&&Object.values(state.drafts).some(d=>Object.values(d.bad).some(e=>e.key===a.column))){
      t.checked=true;note('Сначала исправьте ошибку в этой колонке.');return;
    }
    state.cfg.hidden=state.cfg.hidden.filter(k=>k!==a.column);
    if(!t.checked)state.cfg.hidden.push(a.column);
    updateConfig();
  }else if(a.config){
    if(a.config==='source')state.cfg.sources[first]=t.value;
    else state.cfg[a.config]=t.value;
    updateConfig();
  }else return;
  paint(true);
});
root.addEventListener('click',e=>{
  const el=e.target.closest('button[data-act]');
  if(!el||el.disabled)return;
  const {act,field:k,index,pos}=el.dataset,d=current(),r=result();
  note();
  switch(act){
    case 'section':state.section=Number(index);break;
    case 'release':E.change(d,k,undefined);break;
    case 'lock':
      if(d.locks[k])delete d.locks[k];
      else{
        if(r.h[k]!==doc().head[k]&&!r.status[k].given)E.change(d,k,r.h[k]);
        d.locks[k]=true;
      }
      break;
    case 'confirm':d.confirmed[k]=r.h[k];break;
    case 'sort':
      state.sort=state.sort?.id===k?(state.sort.sign===1?{id:k,sign:-1}:null):{id:k,sign:1};
      break;
    case 'add':E.add(d);state.sort=null;break;
    case 'remove':E.remove(d,d.rows[+pos-1].key);break;
    case 'cancel':delete state.drafts[state.current];state.sort=null;note('Правка отменена');break;
    case 'defaults':state.cfg=E.defaults();updateConfig();break;
    case 'save':
      try{if(!commit())return;remember()}catch(error){note(error.message);return}
      break;
  }
  paint();
});
paint();
