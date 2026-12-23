"""Опыт 19. Описания категорий, атрибутов и свойств в базе SQLite.

Запустите self_description.py для двух отчётов, check_self_description.py для проверок.
Один срез, явная принадлежность, все атрибуты обязательны, значения свойств
хранимые. Пустой контекст кодируем строкой (), непустой — одной полной ссылкой.
"""

import argparse
import sqlite3
from contextlib import contextmanager


# У v нет типа столбца. SQLite сохраняет различие между целым 7 и текстом '7'.
# Для ссылок взяты уникальные во всей базе текстовые коды.
SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE ref (
    id TEXT PRIMARY KEY NOT NULL,
    issuer TEXT NOT NULL REFERENCES ref
);
CREATE TABLE field (
    x TEXT NOT NULL REFERENCES ref,
    a TEXT NOT NULL REFERENCES ref,
    v NOT NULL,
    PRIMARY KEY (x, a)
);
CREATE TABLE extra (
    x TEXT NOT NULL REFERENCES ref,
    c TEXT NOT NULL REFERENCES ref,
    PRIMARY KEY (x, c)
);
CREATE VIEW member AS SELECT id AS x, issuer AS c FROM ref UNION SELECT x, c FROM extra;
CREATE TABLE assignment (
    c TEXT NOT NULL REFERENCES ref,
    p TEXT NOT NULL REFERENCES ref,
    ctx_type TEXT NOT NULL REFERENCES ref,
    PRIMARY KEY (c, p)
);
CREATE TABLE fact (
    x TEXT NOT NULL REFERENCES ref,
    p TEXT NOT NULL REFERENCES ref,
    ctx TEXT NOT NULL,
    v NOT NULL,
    PRIMARY KEY (x, p, ctx)
);
CREATE VIEW reason AS
    SELECT m.x, a.p, a.ctx_type, m.c FROM member m JOIN assignment a USING (c);
CREATE VIEW applicable AS SELECT DISTINCT x, p, ctx_type FROM reason;
"""

# Эти ссылки и их смысл известны программе до чтения базы.
BASIC = ("Категории", "Атрибуты", "Свойства", "Строки", "Целые", "Пустой контекст")
STRUCTURE = {
    "А.Категория": "Атрибуты",  # какую категорию описывает атрибут
    "А.Тип": "Атрибуты",        # категория значений атрибута
    "С.Тип": "Свойства",        # категория значений свойства
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


class Model:
    def __init__(self):
        self.db = sqlite3.connect(":memory:")
        self.db.executescript(SCHEMA)
        self.bootstrap()

    def rows(self, sql, *args):
        return self.db.execute(sql, args).fetchall()

    @contextmanager
    def change(self):
        """Взаимно зависимые описания проверяем вместе, до фиксации изменений."""
        with self.db:
            yield
            self.validate()

    def register(self, code, issuer):
        self.db.execute("INSERT INTO ref VALUES (?, ?)", (code, issuer))

    def field(self, x, a, value):
        self.db.execute("INSERT INTO field VALUES (?, ?, ?)", (x, a, value))

    def _stored_attribute(self, x, a):
        # В опыте 21 одна ссылка выступает и атрибутом, и свойством.
        # Имя и тип задаём один раз, в описании атрибута.
        if a in ("С.Имя", "С.Тип") and self.fits(x, "Атрибуты") and self.fits(x, "Свойства"):
            return "А.Имя" if a == "С.Имя" else "А.Тип"
        return a

    def attr(self, x, a):
        a = self._stored_attribute(x, a)
        result = self.rows("SELECT v FROM field WHERE x=? AND a=?", x, a)
        require(result, f"Отсутствует атрибут {a} у {x}")
        return result[0][0]

    def bootstrap(self):
        # Сначала выдаём все ссылки. В первой строке id и issuer совпадают.
        names = {"К.Имя": "Категории", "А.Имя": "Атрибуты", "С.Имя": "Свойства"}
        with self.change():
            for c in BASIC:
                self.register(c, "Категории")
            for a in (*STRUCTURE, *names):
                self.register(a, "Атрибуты")
            for c in BASIC:
                self.field(c, "К.Имя", c)
            for a, c in STRUCTURE.items():
                name = "Категория" if a == "А.Категория" else "Тип значения"
                self.describe(a, c, name, "Категории")
            for a, c in names.items():
                self.describe(a, c, "Наименование", "Строки")

    def describe(self, a, owner_category, name, value_type):
        self.field(a, "А.Категория", owner_category)
        self.field(a, "А.Имя", name)
        self.field(a, "А.Тип", value_type)

    def category(self, code):
        self.register(code, "Категории")
        self.field(code, "К.Имя", code)

    def prop(self, code, name, value_type):
        self.register(code, "Свойства")
        self.field(code, "С.Имя", name)
        self.field(code, "С.Тип", value_type)

    def include(self, x, c):
        self.db.execute("INSERT INTO extra VALUES (?, ?)", (x, c))

    def assign(self, c, p, context="Пустой контекст"):
        self.db.execute("INSERT INTO assignment VALUES (?, ?, ?)", (c, p, context))

    def put(self, x, p, value, context="()"):
        self.db.execute("INSERT INTO fact VALUES (?, ?, ?, ?)", (x, p, context, value))

    def fits(self, v, c):
        if c == "Целые":
            return type(v) is int
        if c == "Строки":
            return type(v) is str
        if c == "Пустой контекст":
            return v == "()"
        return isinstance(v, str) and bool(self.rows("SELECT 1 FROM member WHERE x=? AND c=?", v, c))

    def check_context(self, x, p, ctx):
        types = self.rows("SELECT ctx_type FROM applicable WHERE x=? AND p=?", x, p)
        require(types, f"Свойство {p} неприменимо к {x}")
        require(len(types) == 1, f"У {x} для {p} разные описания контекста")
        require(self.fits(ctx, types[0][0]), f"Недопустимый контекст {ctx} для {x}, {p}")

    def read(self, x, p, context="()"):
        self.check_context(x, p, context)
        result = self.rows("SELECT v FROM fact WHERE x=? AND p=? AND ctx=?", x, p, context)
        return result[0][0] if result else None

    def validate(self):
        # Проверяем соглашение о первом чтении даже при отсутствии прикладных данных.
        for c in BASIC:
            require(self.rows("SELECT 1 FROM ref WHERE id=? AND issuer='Категории'", c),
                    f"Нет исходной категории {c}")
        for a, c in STRUCTURE.items():
            require(self.rows("SELECT 1 FROM ref WHERE id=? AND issuer='Атрибуты'", a),
                    f"Нет исходного атрибута {a}")
            require(self.attr(a, "А.Категория") == c and self.attr(a, "А.Тип") == "Категории",
                    f"Неверное исходное описание {a}")

        # Общая проверка охватывает и описания, и ранее введённые значения.
        for x, c in self.rows("SELECT x, c FROM member"):
            require(self.fits(c, "Категории"), f"{c} не является категорией")
            require(c not in ("Строки", "Целые", "Пустой контекст"),
                    f"Нельзя включить ссылку {x} в {c}")
        for x, a, v in self.rows("SELECT x, a, v FROM field"):
            require(self.fits(a, "Атрибуты"), f"{a} не является атрибутом")
            require(a == self._stored_attribute(x, a), f"Повторное описание {a} у {x}")
            require(self.fits(x, self.attr(a, "А.Категория")), f"Чужой атрибут {a} у {x}")
            require(self.fits(v, self.attr(a, "А.Тип")), f"Неверный тип атрибута {a} у {x}")
        for (a,) in self.rows("SELECT x FROM member WHERE c='Атрибуты'"):
            for (x,) in self.rows("SELECT x FROM member WHERE c=?", self.attr(a, "А.Категория")):
                self.attr(x, a)
        for c, p, t in self.rows("SELECT c, p, ctx_type FROM assignment"):
            require(self.fits(c, "Категории") and self.fits(p, "Свойства") and self.fits(t, "Категории"),
                    f"Неверное назначение {c}, {p}, {t}")
        for x, p, n in self.rows("SELECT x, p, count(*) FROM applicable GROUP BY x, p"):
            require(n == 1, f"У {x} для {p} разные описания контекста")
        for x, p, ctx, v in self.rows("SELECT x, p, ctx, v FROM fact"):
            self.check_context(x, p, ctx)
            require(self.fits(v, self.attr(p, "С.Тип")), f"Значение {v!r} не соответствует типу {p}")


# Начиная отсюда — две прикладные настройки и обработчик отчётов.
def add_orders(m, second=7):
    with m.change():
        for c in ("Заказы", "Срочные", "Оплаченные"):
            m.category(c)
        m.prop("Дом", "Номер дома", "Целые")
        m.prop("Количество", "Количество к выдаче", "Целые")
        m.assign("Заказы", "Дом")
        for c in ("Срочные", "Оплаченные"):
            m.assign(c, "Количество")
        for x in ("З1", "З2"):
            m.register(x, "Заказы")
            m.include(x, "Оплаченные")
            m.put(x, "Дом", 7)
            m.put(x, "Количество", 7 if x == "З1" else second)
        m.include("З1", "Срочные")


def add_reports(m):
    with m.change():
        for c in ("Отчёты", "Роли в отчёте", "Суммируемые по заказам"):
            m.category(c)
        for role in ("Группа", "Сумма"):
            m.register(role, "Роли в отчёте")
        for form in ("Доставка", "Комплектация"):
            m.register(form, "Отчёты")
        m.prop("Роль", "Роль в отчёте", "Роли в отчёте")
        m.assign("Свойства", "Роль", "Отчёты")
        m.put("Дом", "Роль", "Группа", "Доставка")
        m.put("Количество", "Роль", "Сумма", "Доставка")
        m.put("Количество", "Роль", "Группа", "Комплектация")
        m.include("Количество", "Суммируемые по заказам")


def report(m, form, owners, check_sums=True):
    """Одна группировка, подсчёт заказов и суммы выбранных целых показателей."""
    roles = {p: m.read(p, "Роль", form)
             for (p,) in m.rows("SELECT x FROM member WHERE c='Свойства' ORDER BY x")}
    require(all(r in (None, "Группа", "Сумма") for r in roles.values()), "Неизвестная роль")
    groups = [p for p, r in roles.items() if r == "Группа"]
    sums = [p for p, r in roles.items() if r == "Сумма"]
    require(len(groups) == 1, "Нужно одно поле группировки")
    for p in sums:
        require(m.attr(p, "С.Тип") == "Целые", f"Не умеем складывать значения {p}")
        if check_sums:
            require(m.fits(p, "Суммируемые по заказам"), f"{p} нельзя суммировать по заказам")
    result = {}
    for x in sorted(set(owners)):
        key = m.read(x, groups[0])
        require(key is not None, f"Не заполнена группировка у {x}")
        row = result.setdefault(key, {"Заказов": 0, **{p: 0 for p in sums}})
        row["Заказов"] += 1
        for p in sums:
            v = m.read(x, p)
            require(v is not None, f"Не заполнено {p} у {x}")
            row[p] += v
    return result


def orders(m):
    # Списки могут пересекаться. В отчёте оставляем по одной строке на заказ.
    return [x for (x,) in m.rows("SELECT x FROM member WHERE c IN ('Срочные','Оплаченные')")]


def show(m, name):
    result = report(m, name, orders(m))
    print(f"\n{name}. Роль количества — {m.read('Количество', 'Роль', name)}")
    group = next(p for (p,) in m.rows("SELECT x FROM member WHERE c='Свойства'")
                 if m.read(p, "Роль", name) == "Группа")
    for key, row in result.items():
        fields = [f"{m.attr(group, 'С.Имя')} — {key}", f"Заказов — {row['Заказов']}"]
        fields.extend(f"{m.attr(p, 'С.Имя')} — {v}" for p, v in row.items() if p != "Заказов")
        print("  " + " | ".join(fields))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Опыт 19. Две ведомости по одним заказам.")
    parser.add_argument("second", nargs="?", type=int, default=7, help="количество в З2 (по умолчанию 7)")
    args = parser.parse_args()
    if args.second < 0:
        parser.error("Для опыта задайте неотрицательное количество")
    model = Model()
    try:
        add_orders(model, args.second)
        add_reports(model)
        for x, a in [("Количество", "С.Тип"), ("С.Тип", "А.Тип"), ("А.Тип", "А.Тип")]:
            print(f"{x} → {a} → {model.attr(x, a)}")
        for name in ("Доставка", "Комплектация"):
            show(model, name)
    finally:
        model.db.close()
