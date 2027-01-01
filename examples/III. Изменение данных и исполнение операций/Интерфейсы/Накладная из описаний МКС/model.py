"""Опыт 44. Категории, данные, проекции и регистры правил на SQLite в памяти."""
from pathlib import Path
import sys

here = Path(__file__).resolve().parent
examples = here.parents[2]
sys.path[:0] = [str(path) for path in (
    examples / "Общие" / "МКС",
    examples / "I. Модель данных" / "Категории и свойства",
    examples / "I. Модель данных" / "Регистры правил",
)]

from self_description import Model
from storage import attribute, add_storage
from projections import add_projections, projection, record
from document_lines import DocumentLines, PLACE

m = Model()
add_storage(m)
add_projections(m)

# Области правил перечисляем на полной декартовой области, как в опыте 36.
yn=('Да','Нет')
axes={'Передан':yn,'Допустим':yn,'Замена':yn,'Число':('Ноль','Один','Больше'),
      'История':('Расчёт','Вручную'),'Канал':('Диалог','Загрузка'),
      'Требуется':('Отказ','Подставить','Выбор','Подтверждение')}
methods=('Проверить ввод','Взять прежний','Конфликт','Подобрать')
layouts={
 'Источник':(('Передан','Допустим','Замена'),'Способ вычисления',[
     ('Да','*','*','Проверить ввод'),('Нет','Да','*','Взять прежний'),
     ('Нет','Нет','Нет','Конфликт'),('Нет','Нет','Да','Подобрать')]),
 'Требование':(('Число','История'),'Требуется',[
     ('*','*','Отказ'),('Один','*','Подставить'),('Больше','*','Выбор'),('Один','Вручную','Подтверждение')]),
 'Исполнение':(('Требуется','Канал'),'Исполнить',[
     ('*','*','Отказ'),('Подставить','Диалог','Подставить'),('Выбор','Диалог','Выбор'),
     ('Подтверждение','Диалог','Подтверждение'),('Подставить','Загрузка','Подставить')])}

K,D,N,S,F,V = "Контрагенты","Договоры","Накладные","Склады","Организации","Валюты"
R,T = "Товарные позиции","Номенклатура"
L,P,Q = "Разрешённые отгрузки","Склады по договору","Договоры склада"
terms = {
    "Д1": ("Школа","Мебель","RUB","17"),
    "Д2": ("Клуб","Мебель","RUB","17"),
    "Д3": ("Клуб","Мебель","RUB","18"),
    "Д4": ("Клуб","Мебель","EUR","19"),
    "Д5": ("Клуб","Фабрика","RUB","20"),
    "Д6": ("Клуб","Фабрика","RUB","21"),
}
example = DocumentLines()
example.add_attribute(PLACE, "Целое число")
example.fill_example()
items = [dict(row) for row in example.rows("Н1")]
assert [r[PLACE] for r in items]==[12,15,None]
assert sum(r["Сумма"] for r in items)==520
example.db.close()

def define(p,t,*cats):
    m.prop(p,p,t)
    for c in cats:
        m.assign(c,p)

def category(c, values=()):
    m.category(c)
    for val in values:
        m.register(val,c)

def fields(c, prefix, names):
    for name,kind in names.items():
        attribute(m,c,prefix+name,name,kind)

def add(x,c,prefix,props,values):
    m.register(x,c)
    for key,val in zip(props,values,strict=True):
        m.field(x,prefix+key,val)

def members(c):
    return [x for x, in m.rows("SELECT x FROM member WHERE c=? ORDER BY x",c)]

def attrs(c):
    return [x for x, in m.rows("SELECT x FROM field WHERE a='А.Категория' AND v=? ORDER BY rowid",c)]

def dict_record(x,c):
    return {a:m.attr(x,a) for a in attrs(c)}

with m.change():
    category(K,("Школа","Клуб","Секция"))
    category(F,("Мебель","Фабрика"))
    category(V,("RUB","EUR"))
    category("Единицы",("шт.",))
    for c in (S,D,N,T,R,"Равенства","Условия включения","Входы","Формы"):
        category(c)
    category("Представления",("Дата","Рубли","Текст","Справочник","Натуральное","Только чтение"))
    category("Операции",("Связь","Умножение","Свёртка","Хранимое"))
    category("Способы",methods)
    category("Логические",yn)
    category("Числа решений",axes["Число"])
    category("Происхождение",axes["История"])
    category("Каналы",axes["Канал"])
    category("Действия",axes["Требуется"])
    m.register("У1","Установки")

    dcols={"Контрагент":K,"Организация":F,"Валюта":V,"Номер":"Строки"}
    header={"Номер":"Строки","Дата":"Строки","Организация":F,"Покупатель":K,"Плательщик":K,
            "Договор":D,"Склад":S,"Валюта":V}
    detail={"Товар":T,"Количество":"Целые","Цена":"Целые"}
    fields(N,"Н.",header)
    fields(D,"Д.",dcols)
    fields(S,"С.",{"Организация":F})
    fields(T,"Т.",{"Единица":"Единицы"})
    fields(R,"П.",detail)
    for contract, vals in terms.items():
        add(contract,D,"Д.",dcols,vals)
    for store,firm in [("Основной","Мебель"),("Запасной","Фабрика"),("Отгрузочный","Фабрика")]:
        add(store,S,"С.",["Организация"],[firm])
    for item in sorted({r["Номенклатура"] for r in items}):
        add(item,T,"Т.",["Единица"],["шт."])

    # В прототипе самоописания контекст текстовый. Позицию определяет устойчивая
    # ссылка на ключ документа и строки. Код места не используется как ключ.
    category("Ключи строк")
    m.prop("Товары","Товары",R)
    m.assign(N,"Товары","Ключи строк")
    define("Комментарий","Строки",N)
    define("Грузовое место","Целые",R)
    define("Ед.","Единицы",R)
    define("Сумма","Целые",R)
    define("Сумма документа","Целые",N)
    for ref,num,partner,contract in [("Н1","0017","Школа","Д1"),("Н2","0018","Клуб","Д2")]:
        add(ref,N,"Н.",header,(num,"2026-12-26","Мебель",partner,partner,contract,"Основной","RUB"))
        for r in items:
            key=ref+"."+str(r["НомерСтроки"])
            row="стр."+key
            m.register(key,"Ключи строк")
            add(row,R,"П.",detail,(r["Номенклатура"],r["Количество"],r["Цена"]*100))
            if r[PLACE] is not None:
                m.put(row,PLACE,r[PLACE])
            m.put(ref,"Товары",row,key)

    define("Атрибут владельца","Атрибуты","Категории")
    define("Источник владельца","Атрибуты","Атрибуты")
    define("Атрибут документа","Атрибуты","Входы")
    for cat,via,field,source in [(D,"Д.Контрагент","Н.Договор","Н.Покупатель"),
                                (S,"С.Организация","Н.Склад","Н.Организация")]:
        m.put(cat,"Атрибут владельца",via)
        m.put(field,"Источник владельца",source)
        inp="Вход "+field
        m.register(inp,"Входы")
        m.put(inp,"Атрибут документа",field)
    eqprops=("По ссылке","Узнать","Сравнить")
    for p in eqprops:
        define(p,"Атрибуты","Равенства")
    for i,rel in enumerate([("Н.Договор","Д.Организация","Н.Организация"),
                             ("Н.Договор","Д.Валюта","Н.Валюта")]):
        constraint="Равенство"+str(i)
        m.register(constraint,"Равенства")
        for p,val in zip(eqprops,rel):
            m.put(constraint,p,val)
    record(m,L,"ро.",{"Договор":D,"Склад":S})
    m.put(L,"Таблица","Отгрузки","У1")
    projection(m,P,L,"ро.Договор","ро.Склад")
    projection(m,Q,L,"ро.Склад","ро.Договор")
    rule="Разрешение на отгрузку"
    m.register(rule,"Условия включения")
    for p,kind,val in [("Аргумент","Атрибуты","Н.Договор"),("Результат","Атрибуты","Н.Склад"),
                       ("Проекция","Проекции",P),("Обратная проекция","Проекции",Q)]:
        define(p,kind,"Условия включения")
        m.put(rule,p,val)
    m.db.execute("CREATE TABLE Отгрузки(Договор TEXT NOT NULL, Склад TEXT NOT NULL, PRIMARY KEY(Договор,Склад))")
    m.db.executemany("INSERT INTO Отгрузки VALUES (?,?)", [(v,"Основной") for v in list(terms)[:4]]+
                     [("Д5","Запасной"),("Д6","Отгрузочный")])

    # Макеты регистров из опытов 36 и 41. Пропуски означают любое значение.
    types=dict(zip(axes,["Логические"]*3+["Числа решений","Происхождение","Каналы","Действия"]))
    types.update({"Способ вычисления":"Способы","Исполнить":"Действия"})
    for reg in layouts:
        category(reg)
    for p,t in types.items():
        define(p,t,*(reg for reg,(dims,out,_) in layouts.items() if p in dims or p==out))
    for reg,(dims,out,rows) in layouts.items():
        for i,row in enumerate(rows):
            r=reg+str(i)
            m.register(r,reg)
            for p,v in zip((*dims,out),row,strict=True):
                if v!="*":
                    m.put(r,p,v)
