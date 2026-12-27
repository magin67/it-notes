// Сценарии работают с обычными DOM-событиями, без доступа к внутреннему состоянию формы.
(()=>{
 const out=document.createElement('output');
 out.id='qa';out.hidden=true;document.body.append(out);
 let n=0;
 function assert(value,msg){if(!value)throw Error(msg);n++}
 const $=s=>document.querySelector(s);
 const get=s=>{const node=$(s);if(!node)throw Error('Нет элемента '+s);return node};
 const click=s=>{const x=get(s);assert(!x.disabled,'Недоступно '+s);x.click()};
 const put=(s,v)=>{
   const el=get(s);
   assert(!el.disabled,'Не разрешено '+s);
   el.value=v;assert(el.value===String(v),s+' не содержит '+v);
   el.dispatchEvent(new Event('input',{bubbles:true}));
   el.dispatchEvent(new Event('change',{bubbles:true}));
 };
 const f=k=>'[data-head="Н.'+k+'"]';
 const set=(k,v)=>put(f(k),v);
 const val=k=>get(f(k)).value;
 const pos=(n,k)=>'tr[data-position="'+n+'"] [data-key="'+k+'"]';
 const tab=i=>click('nav [data-index="'+i+'"]');
 const total=()=>get('#m-total').textContent;
 const org=()=>set('Организация','Фабрика');
 const d='Договор',w='Склад',x='Запасной',y='Отгрузочный',a='Д5',b='Д6';
 const three='[data-left="Д5"][data-right="Отгрузочный"]';
 const derived=()=>assert(val(d)===a&&val(w)===x,'Д5 и Запасной');
 const initial=()=>assert(val(d)==='Д2'&&val(w)==='Основной'&&total()==='520,00 ₽','Состояние Н2');
 const checkWidth=()=>assert(document.documentElement.scrollWidth<=window.innerWidth+1,'Выход за ширину страницы');
 const result=()=>{checkWidth();out.textContent='OK · '+n+' проверок · '+document.documentElement.clientWidth};
 try{
  initial();
  if(CASE==='settings'){org();set(d,a);tab(1);click(three);return result()}
  if(CASE==='mobile'){
    get('#app-shell').style.cssText='width:320px;margin:0;padding:0';
    org();
    for(const i of [0,1,2,0]){
      tab(i);
      const frame=get('.frame');
      assert(frame.scrollWidth<=frame.clientWidth+1,'Панель шире 320 px, вкладка '+i);
    }
    return result()
  }
  if(CASE==='trace'){org();set(w,y);tab(2);return result()}
  if(CASE==='lesson'){
    // Три опыта из заметки 44 с проверкой числа доступных значений.
    const choices=k=>[...get(f(k)).options].map(o=>o.value).filter(Boolean).sort().join('/');
    org();set(d,a);derived();
    tab(1);click(three);tab(0);
    assert(val(w)===''&&choices(w)===[x,y].join('/'),'для Д5 появилось два склада');
    click('[data-act="release"][data-field="Н.Договор"]');
    set(w,y);
    assert(val(d)===''&&choices(d)===[a,b].join('/'),'по складу доступны два договора');
    tab(1);click('[data-left="Д5"][data-right="Основной"]');tab(0);
    click('[data-act="release"][data-field="Н.Склад"]');
    set(d,a);
    assert(choices(w)===[x,y].join('/'),'условие организации действует и после разрешения');
    tab(1);click('[data-act="defaults"]');tab(0);
    click('#m-cancel');
    org();set(w,x);derived();click('#m-save');
    set('Организация','Мебель');set('Покупатель','Школа');
    assert(val(d)==='Д1'&&val(w)==='Основной','возврат к договору и складу «Мебели»');
    assert(!$('[data-act="confirm"][data-field="Н.Договор"]'),'Д5 был вычислен');
    assert(get('#m-save').disabled&&$('[data-act="confirm"][data-field="Н.Склад"]'),'подтверждение замены ручного склада');
    click('[data-act="confirm"][data-field="Н.Склад"]');
    assert(!get('#m-save').disabled,'подтверждение склада завершает подбор');
    put('#m-doc','Н1');
    tab(1);put('#cfg-pin','П.Количество');tab(0);
    put(pos(2,'Сумма'),'250');
    assert(total()==='570,00 ₽'&&get(pos(2,'П.Цена')).value==='125,00','два стола по 125');
    return result();
  }
  if(CASE==='demo'){
    const storageName='it-notes.invoice.44.v1';
    assert(get('#m-store').textContent.includes('Повтор опыта'),'временный режим');
    org();set(d,a);derived();click('#m-save');
    assert(get('#m-flag').textContent.includes('v8'),'временная версия');
    tab(1);click(three);
    assert(localStorage.getItem(storageName)===null,'временная версия не должна записываться');
    return result();
  }
  org();
  assert(val(d)===''&&val(w)===''&&get('#m-save').disabled,'ожидание выбора');
  set(d,a);derived();set(d,b);
  assert(val(w)===y,'повторный выбор договора');
  click('[data-act="release"][data-field="Н.Договор"]');
  set(w,x);derived();set(w,y);
  assert(val(d)===b,'обратное направление');
  click('#m-cancel');initial();
  click('[data-act="lock"][data-field="Н.Склад"]');
  org();assert(get('#m-save').disabled&&val(w)==='Основной','закрепление');
  click('#m-cancel');org();set(d,a);derived();
  tab(1);click(three);tab(0);
  assert(val(d)===a&&val(w)===''&&get('#m-save').disabled,'добавление разрешения');
  set(w,y);assert(!get('#m-save').disabled,'пара');
  tab(2);assert(get('main').textContent.includes('Путь по регистрам'),'трассировка');
  tab(1);click(three);tab(0);
  assert(get('#m-save').disabled&&get('[role="alert"]'),'ответ устарел');
  click('[data-act="release"][data-field="Н.Склад"]');derived();
  click('#m-cancel');initial();
  put('#m-doc','Н1');
  set('Покупатель','Клуб');
  assert(val(d)===''&&val(w)==='Основной','выбрать договор');
  tab(1);put('#cfg-source','Н.Плательщик');tab(0);
  assert(val(d)==='Д1','источник владельца');
  tab(1);click('[data-act="defaults"]');tab(0);click('#m-cancel');
  put(pos(2,'П.Количество'),'3');
  assert(total()==='620,00 ₽'&&get(pos(2,'Сумма')).value==='300,00','сумма и итог');
  click('#m-cancel');
  put(pos(2,'Сумма'),'250');
  assert(get('#m-save').disabled&&total()==='520,00 ₽'&&get(pos(2,'Сумма')).value==='250','некратная сумма');
  put(pos(2,'Сумма'),'300');
  assert(get(pos(2,'П.Количество')).value==='3'&&total()==='620,00 ₽','ввод суммы');
  click('[data-act="sort"][data-field="Грузовое место"]');
  put(pos(2,'Грузовое место'),'16');
  assert(get(pos(1,'Грузовое место')).value==='12','ключ строки');
  tab(1);click('[data-column="Грузовое место"]');tab(0);
  assert(!$(pos(2,'Грузовое место')),'скрытие');
  tab(1);click('[data-column="Грузовое место"]');tab(0);
  assert(get(pos(2,'Грузовое место')).value==='16','возврат колонки');
  click('#m-cancel');
  tab(1);put('#cfg-pin','П.Количество');tab(0);put(pos(2,'Сумма'),'300');
  assert(get(pos(2,'П.Цена')).value==='150,00'&&get(pos(2,'П.Количество')).value==='2','обратный расчёт цены');
  click('[data-act="add"]');
  put(pos(4,'П.Цена'),'10,15');assert(total()==='630,15 ₽','копейки');
  click('[data-act="remove"][data-pos="4"]');assert(total()==='620,00 ₽','удаление');
  click('#m-save');assert(get('#m-flag').textContent.includes('v8'),'версия');
  const stored=JSON.parse(localStorage.getItem('it-notes.invoice.44.v1'));
  assert(stored.docs.Н1.version===8&&stored.docs.Н1.rows[1].values['П.Цена']===15000,'сохранение');
  assert(Object.keys(stored.drafts).length===0,'записываем только принятые изменения');
  put('#m-doc','Н2');initial();put('#m-doc','Н1');assert(total()==='620,00 ₽','запись независимого документа');
  set('Покупатель','Секция');assert(get('#m-save').disabled,'нет вариантов');click('#m-cancel');
  put('#m-doc','Н2');org();set(d,a);click('#m-save');
  set('Организация','Мебель');set('Покупатель','Школа');
  assert(get('#m-save').disabled&&$('[data-act="confirm"][data-field="Н.Договор"]'),'защита ручного договора');
  assert(!$('[data-act="confirm"][data-field="Н.Склад"]'),'склад был вычислен');
  click('[data-act=confirm]');assert(!get('#m-save').disabled,'подтвердили');
  click('#m-cancel');
  set('Организация','Мебель');set('Покупатель','Школа');
  tab(1);put('#cfg-manual','Подставить');tab(0);
  assert(!get('#m-save').disabled&&!$('[data-act=confirm]'),'макет Р3');
  click('#m-cancel');tab(1);click('[data-act=defaults]');tab(0);
  set('Организация','Мебель');set('Покупатель','Школа');
  assert(!!$('[data-act=confirm]'),'вернули защиту');
  click('[data-act=confirm]');
  const external=JSON.parse(localStorage.getItem('it-notes.invoice.44.v1'));
  external.docs.Н2.version++;
  localStorage.setItem('it-notes.invoice.44.v1',JSON.stringify(external));
  click('#m-save');
  assert(get('#m-feedback').textContent.includes('новая версия'),'конфликт версий');
  result();
 }catch(err){out.textContent='FAIL '+n+' '+err.message+' '+String(err.stack).slice(0,450)}
})();
