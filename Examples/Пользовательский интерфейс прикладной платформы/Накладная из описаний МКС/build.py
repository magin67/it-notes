"""Из SQLite в переносимый снимок. Источник атрибутов и назначенных свойств — Model."""
import argparse
from itertools import product
import json

from model import (L, N, attrs, axes, define, dict_record, eqprops, here,
                   layouts, m, members)
from check_rules import maximal
from projections import project


form="Расходная накладная"
with m.change():
    m.register(form,"Формы")
    define("Категория объекта","Категории","Формы")
    m.put(form,"Категория объекта",N)
    for k,t in (("Порядок","Целые"),("Редактор","Представления"),("Область","Строки"),
                ("Доступен ввод","Логические"),("Обязателен","Логические")):
        m.prop(k,k,t)
        for cls in ("Атрибуты","Свойства"):
            m.assign(cls,k,"Формы")
    # Порядок и редакторы задаются только там, где недостаточно общих соглашений.
    for i,f in enumerate(["Н.Номер","Н.Дата","Н.Организация","Н.Покупатель","Н.Плательщик",
                          "Н.Договор","Н.Склад","Н.Валюта","П.Товар","Грузовое место",
                          "Ед.","П.Количество","П.Цена","Сумма"],1):
        m.put(f,"Порядок",i,form)
    for f,k in [("Н.Дата","Дата"),("П.Цена","Рубли"),("Сумма","Рубли"),("Сумма документа","Рубли")]:
        m.put(f,"Редактор",k,form)
    for f,k in [("Н.Номер","Номер"),("Н.Дата","Дата"),("Н.Валюта","Валюта"),("Комментарий","Примечание")]:
        m.put(f,"Область",k,form)
    m.put("Н.Валюта","Доступен ввод","Нет",form)
    m.put("Сумма","Доступен ввод","Да",form)
    # Границы из опыта 8. Цена здесь в копейках.
    for bound in ("Минимум значения","Максимум значения"):
        define(bound,"Целые","Атрибуты","Свойства")
    for field,minimum,maximum in [("П.Количество",1,1_000_000),("П.Цена",0,100_000_000_000),
                                  ("Грузовое место",1,9_999_999)]:
        m.put(field,"Минимум значения",minimum)
        m.put(field,"Максимум значения",maximum)
    define("Способ расчёта","Операции","Свойства")
    define("Первый аргумент","Атрибуты","Свойства")
    define("Второй аргумент","Атрибуты","Свойства")
    define("Суммировать","Свойства","Свойства")
    for k,op,l,r in [("Ед.","Связь","П.Товар","Т.Единица"),("Сумма","Умножение","П.Количество","П.Цена")]:
        m.put(k,"Способ расчёта",op)
        m.put(k,"Первый аргумент",l)
        m.put(k,"Второй аргумент",r)
    m.put("Сумма документа","Способ расчёта","Свёртка")
    m.put("Сумма документа","Суммировать","Сумма")
    # В текущей форме для суммы инвертируем произведение с заданным множителем.
    define("Закрепить при вводе суммы","Атрибуты","Формы")
    m.put(form,"Закрепить при вводе суммы","П.Цена")

def compile_rules(reg):
    dims,out,_=layouts[reg]
    points=list(product(*(axes[d] for d in dims)))
    rows=[]
    areas=[]
    for r in members(reg):
        row=[m.read(r,d) or "*" for d in dims]
        rows.append(row+[m.read(r,out)])
        areas.append({pt for pt in points if all(v=="*" or v==x for v,x in zip(row,pt))})
    table={}
    for pt in points:
        best=maximal(areas,pt)
        answers={rows[i][-1] for i in best}
        if len(answers)!=1 or None in answers:
            raise ValueError((reg,pt,answers))
        table["/".join(pt)]=[answers.pop(),min(best)]
    prefix,offset={"Источник":("В",1),"Требование":("Р",0),"Исполнение":("И",0)}[reg]
    return dict(name=reg,cols=list(dims)+[out],rows=rows,table=table,
                codes=[prefix+str(i+offset) for i in range(len(rows))])

def describe_fields(c):
    parts=[]
    assigned=m.rows("SELECT p,ctx_type FROM assignment WHERE c=? ORDER BY rowid",c)
    for f,ctx in [(a,None) for a in attrs(c)]+assigned:
        prefix="А." if ctx is None else "С."
        label=m.attr(f,prefix+"Имя")
        typ=m.attr(f,prefix+"Тип")
        op=(m.read(f,"Способ расчёта") if ctx else None) or "Хранимое"
        widget=m.read(f,"Редактор",form) or {"Строки":"Текст","Целые":"Натуральное"}.get(typ,"Справочник")
        part=dict(id=f,title=label,type=typ,ctx=ctx,kind=widget,op=op,
                  order=m.read(f,"Порядок",form) or 100,area=m.read(f,"Область",form),
                  required=ctx is None,editable=m.read(f,"Доступен ввод",form)=="Да" if
                  m.read(f,"Доступен ввод",form) else op=="Хранимое")
        part["min"]=m.read(f,"Минимум значения")
        part["max"]=m.read(f,"Максимум значения")
        if op in ("Связь","Умножение"):
            part["args"]=[m.read(f,k) for k in ("Первый аргумент","Второй аргумент")]
        if op=="Свёртка":
            part["arg"]=m.read(f,"Суммировать")
        parts.append(part)
    return sorted(parts,key=lambda t:t["order"])

def load_values(x,parts):
    return {p["id"]:(m.read(x,p["id"]) if p["ctx"] else m.attr(x,p["id"])) for p in parts
            if p["op"]=="Хранимое" and p["ctx"] in (None,"Пустой контекст")}

cat=m.read(form,"Категория объекта")
all_fields=describe_fields(cat)
lines,=[f for f in all_fields if f["ctx"] not in (None,"Пустой контекст")]
columns=describe_fields(lines["type"])
top=[f for f in all_fields if f!=lines and f["op"]!="Свёртка"]
aggregate,=[f for f in all_fields if f["op"]=="Свёртка"]
refs={p["type"]:{v:dict_record(v,p["type"]) for v in members(p["type"])}
      for p in top+columns if p["kind"]=="Справочник"}
docs={}
for x in members(cat):
    values=load_values(x,top)
    entries=m.rows("SELECT ctx,v FROM fact WHERE x=? AND p=? ORDER BY ctx",x,lines["id"])
    rows=[dict(key=key,values=load_values(ref,columns)) for key,ref in entries]
    docs[x]=dict(head=values,rows=rows,version=7,origins={})
free=[m.read(i,"Атрибут документа") for i in members("Входы")]
bindings=[]
for f in top:
    if f["ctx"]:continue
    src=m.read(f["id"],"Источник владельца")
    if src:
        via=m.read(f["type"],"Атрибут владельца")
        assert m.attr(via,"А.Категория")==f["type"] and m.attr(via,"А.Тип")==m.attr(src,"А.Тип")
        bindings.append([f["id"],via,src])
eq=[[m.read(u,p) for p in eqprops] for u in members("Равенства")]
inc,=members("Условия включения")
left,right,forward,reverse=[m.read(inc,p) for p in ("Аргумент","Результат","Проекция","Обратная проекция")]
pairs=[[a,b] for a in refs[m.attr(left,"А.Тип")] for b in project(m,forward,a)]
assert set(map(tuple,pairs))=={(a,b) for b in refs[m.attr(right,"А.Тип")] for a in project(m,reverse,b)}
assert set(free)=={left,right}
assert len(bindings)==2 and len(eq)==2
registers=[compile_rules(reg) for reg in layouts]
assert sum(len(reg["rows"]) for reg in registers)==13
m.validate()
# Отображение кодов договоров с покупателем в редакторе макета.
data=dict(title=form,category=cat,fields=top,columns=columns,lines=lines,aggregate=aggregate,
          refs=refs,docs=docs,bindings=bindings,equals=eq,relation=dict(name=L,fields=[left,right],pairs=pairs,
          roles=[forward,reverse]),registers=registers,pinned=m.read(form,"Закрепить при вводе суммы"),
          initial="Н2", currencies={"RUB":"₽","EUR":"€"})
m.db.close()
encoded=json.dumps(data,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")

def assemble():
    markup = (here / "template.html.in").read_text(encoding="utf-8")
    values = {"MODEL": encoded}
    for key, name in (("STYLE", "style.css"), ("ENGINE", "engine.js"), ("VIEW", "view.js")):
        values[key] = (here / name).read_text(encoding="utf-8")
    for key, value in values.items():
        tag = "@@" + key + "@@"
        if markup.count(tag) != 1:
            raise ValueError(f"В шаблоне ожидается одна метка {tag}")
        markup = markup.replace(tag, value)
    return markup


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Собрать автономную форму накладной")
    parser.add_argument("--check", action="store_true",
                        help="сверить готовый файл со сборкой в памяти, не меняя его")
    args = parser.parse_args()
    target = here / "Накладная.html"
    page = assemble()
    print(f"{len(top)} реквизитов, {len(columns)} колонок, {len(pairs)} разрешений, {len(docs)} документа")
    if args.check:
        if not target.is_file() or page != target.read_text(encoding="utf-8"):
            raise SystemExit("Готовая форма отличается от исходников. Повторите сборку без --check.")
        print("Готовая форма совпала с результатом сборки.")
    else:
        target.write_bytes(page.encode("utf-8"))
        print("Собрана", target.name)
