"""Конструктор обращений к свойствам. Вкладка в окне второй части."""

from datetime import date, timedelta
from itertools import combinations
import sqlite3
import tkinter as tk
from tkinter import ttk

from property_queries import (
    ACTIVE, ADDRESS, AGE, ANY, BRANCH, CATALOG, CHANGE, CITY, COPIES, Column,
    DEBT, EMPTY, FILLED, FIRST, HOME, LAST, LOT, METHOD, NORM, OPS, ORGS,
    OWNER, PARTNERS, PEOPLE, PRODUCTS, Query, QueryBook, RULES, SETTINGS,
    STATUS, STOCK, STORE, OUTSIDE, common_dimensions, render, state,
)

ALL = "Все"
NONE = "Без отбора"
BY = {"Без группировки": None, "Общая сумма": (), "По городам": (CITY,),
      "По складам": (STORE,), "По владельцам": (OWNER,)}
FIELD = "Поле · "
JUNE, JULY = "2026-06-10", "2026-07-01"
DAYS = [(date.fromisoformat(FIRST) + timedelta(days=n)).isoformat()
        for n in range((date.fromisoformat(LAST) - date.fromisoformat(FIRST)).days + 1)]
PARTS = "Остатки и партии"
PRESETS = {
    "Долг больше 50": Query(PARTNERS, ANY, JUNE, (DEBT, CITY), ((DEBT, ">", 50),)),
    "Долг по городам": Query(PARTNERS, ANY, JUNE, (DEBT,), group_by=(CITY,)),
    "Изменение долга за период": Query(PARTNERS, ANY, "2026-06-25", (DEBT, CHANGE),
                                         start="2026-06-11"),
    "Остаток меньше нормы": Query(PRODUCTS, ANY, JULY, (STOCK, NORM),
                                    ((STOCK, "<", Column(NORM)),)),
    "Выбор партии": Query(PRODUCTS, "Т1", JULY, (LOT,)),
    "Возраст и город проживания": Query(PEOPLE, ANY, JULY, (AGE, HOME, ADDRESS)),
    "Адреса по филиалам": Query(ORGS, ANY, JULY, (ADDRESS,)),
    "Действующие указания": Query(RULES, ANY, JULY, (ACTIVE,), ((ACTIVE, "=", 1),)),
    "Свойство без владельца": Query(SETTINGS, None, JULY, (COPIES,)),
    PARTS: Query(PRODUCTS, "Т1", JULY, (STOCK, LOT), row_dims=(STORE,), common_only=False),
    "Партия больше 20": Query(PRODUCTS, "Т1", JULY, (STOCK, LOT), ((LOT, ">", 20),),
                              row_dims=(STORE,), common_only=False),
}


def display(day):
    return date.fromisoformat(day).strftime("%d.%m.%Y")


def line(frame):
    row = ttk.Frame(frame)
    row.pack(fill="x", pady=5)
    return row


def label(frame, text, strong=False):
    item = ttk.Label(frame, text=text, style="Strong.TLabel" if strong else "TLabel")
    item.pack(side="left", padx=(0, 6))
    return item


def pick(frame, options, width, command):
    box = ttk.Combobox(frame, values=tuple(options), width=width, state="readonly")
    box.pack(side="left", padx=(0, 12))
    if options:
        box.current(0)
    box.bind("<<ComboboxSelected>>", lambda _: command())
    return box


def table(frame, height):
    tree = ttk.Treeview(frame, show="headings", height=height, selectmode="browse")
    scroll = ttk.Scrollbar(frame, command=tree.yview)
    scroll.pack(side="right", fill="y")
    tree.configure(yscrollcommand=scroll.set)
    tree.pack(side="left", fill="both", expand=True)
    tree.tag_configure("odd", background="#f2f7fa")
    tree.tag_configure("warn", foreground="#915322")
    return tree


def headings(tree, columns, spec, parts=()):
    tree.configure(columns=columns)
    for c in columns:
        unit = spec[c].kind if c in spec and spec[c].numeric and c not in parts else ""
        name = f"{c}, {unit}" if unit else c
        tree.heading(c, text=name)
        tree.column(c, width=120, minwidth=90, anchor="e" if unit else "w")


def insert(tree, i, values, warning):
    tag = "warn" if warning else "odd" if i % 2 else ""
    tree.insert("", "end", iid=str(i), values=values, tags=(tag,))


class QueryTab:
    def __init__(self, book):
        self.model = QueryBook()
        self.result = None
        self.frame = page = ttk.Frame(book, padding=(14, 8))
        book.add(page, text="  Запросы  ")
        row = line(page)
        label(row, "Пример", True)
        self.preset = pick(row, PRESETS, 29, self.load)
        self.preset.set(PARTS)
        ttk.Button(row, text="Вернуть запрос", command=self.load).pack(side="left")
        self.sql = ttk.Button(row, text="Показать SQL", command=self.show_sql)
        self.sql.pack(side="right")
        row = line(page)
        label(row, "Владелец", True)
        self.category = pick(row, CATALOG, 18, self.change_category)
        self.owner = pick(row, (), 10, self.run)
        dates = list(map(display, DAYS))
        label(row, "На дату")
        self.day = pick(row, dates, 11, self.configure)
        label(row, "С")
        self.start = pick(row, dates, 11, self.run)
        self.fields = line(page)
        self.scope = line(page)
        self.layout = row = ttk.Frame(page)
        label(row, "Строка", True)
        self.shape = pick(row, (), 29, self.shape_changed)
        self.only = tk.BooleanVar(master=page)
        self.shared = ttk.Checkbutton(row, text="Только общие сочетания",
                                      variable=self.only, command=self.run)
        self.shared.pack(side="left")
        self.spread = tk.BooleanVar(master=page)
        self.pivot = ttk.Checkbutton(row, variable=self.spread, command=self.draw)
        self.filter_bar = row = line(page)
        label(row, "Где", True)
        self.left = pick(row, (), 18, self.configure)
        self.op = pick(row, (*OPS, EMPTY, FILLED, STATUS), 13, self.configure)
        self.right = pick(row, (), 19, self.configure)
        self.right.bind("<Return>", lambda _: self.run())
        self.right.bind("<KeyRelease>", self.edit)
        ttk.Button(row, text="Выполнить", command=self.run, style="Go.TButton").pack(side="right")
        row = line(page)
        self.group = pick(row, BY, 18, self.group_changed)
        self.status = label(row, "")
        self.area = ttk.Frame(page)
        self.area.pack(fill="both", expand=True)
        grid = ttk.Frame(self.area)
        grid.pack(fill="both", expand=True, pady=3)
        self.rows = table(grid, 7)
        self.rows.bind("<<TreeviewSelect>>", lambda _: self.show_detail())
        self.rows.bind("<ButtonRelease-1>", self.pick_cell)
        self.details = ttk.Frame(self.area)
        row = line(self.details)
        label(row, "Табличная часть", True)
        self.part = pick(row, (), 19, self.show_detail)
        self.detail_key = label(row, "")
        grid = ttk.Frame(self.details)
        grid.pack(fill="both", expand=True)
        self.detail = table(grid, 2)
        ttk.Separator(page).pack(fill="x", pady=(6, 2))
        self.actions = row = line(page)
        label(row, "Опыт с РиК", True)
        self.payment = ttk.Button(row, text="Внести оплату 30 от 7 июня", command=self.post)
        self.payment.pack(side="left")
        self.recalc = ttk.Button(row, text="Пересчитать итог на 10 июня", command=self.settle)
        self.recalc.pack(side="left", padx=8)
        ttk.Button(row, text="Сбросить данные", command=self.reset).pack(side="right")
        self.phase = ttk.Label(page, style="Hint.TLabel")
        self.phase.pack(anchor="w", pady=3)
        self.set_phase(0)
        self.load()

    def set_phase(self, phase):
        self.payment.configure(state="normal" if phase == 0 else "disabled")
        self.recalc.configure(state="normal" if phase == 1 else "disabled")
        self.stage = phase
        self.phase.configure(text=(
            "Независимый пример. На 10 июня долг РиК равен 70. Внесите пропущенную оплату.",
            "На 10 июня в итоге ещё 70, но долг уже 40. Пересчёт не должен изменить ответ.",
            "Итог пересчитан. Долг РиК на 10 июня остался равен 40.",
        )[phase])

    def post(self):
        self.model.register.post(DEBT, "РиК", "2026-06-07", -30)
        self.set_phase(1)
        self.run()

    def settle(self):
        self.model.register.settle(JUNE)
        self.set_phase(2)
        self.run()

    def reset(self):
        self.model.close()
        self.model = QueryBook()
        self.set_phase(0)
        self.run()

    def load(self):
        self.use(PRESETS[self.preset.get()])

    def change_category(self):
        category = self.category.get()
        self.preset.set(next(name for name, q in PRESETS.items() if q.category == category))
        self.load()

    def use(self, q):
        self.category.set(q.category)
        if q.category == PARTNERS:
            self.actions.pack(fill="x", pady=5, before=self.phase)
            self.set_phase(self.stage)
        else:
            self.actions.pack_forget()
            self.phase.configure(text={
                PEOPLE: "У Ф1 день рождения 1 июля. В тот же день Ф2 меняет город проживания.",
                ORGS: "С 1 июля у организаций появляется ещё одно измерение — филиал.",
                PRODUCTS: "Проверьте 1 и 15 июля. На Северном заканчивается срок особой нормы.",
                RULES: "Одна строка соответствует одному указанию. Несколько указаний могут действовать сразу.",
                SETTINGS: "Здесь владелец отсутствует. Значение относится ко всей установке.",
            }[q.category])
        self.day.current(DAYS.index(q.day))
        self.start.current(DAYS.index(q.start or ("2026-06-20" if q.category == PRODUCTS else FIRST)))
        self.owner.configure(values=self.model.owners(q.category) if q.category == SETTINGS
                             else [ALL, *self.model.owners(q.category)])
        self.owner.set(ALL if q.owner == ANY else q.owner or SETTINGS)
        for widget in self.fields.winfo_children():
            widget.destroy()
        label(self.fields, "Свойства", True)
        self.flags = {}
        for f in CATALOG[q.category]:
            flag = tk.BooleanVar(master=self.fields, value=f in q.fields)
            self.flags[f] = flag
            ttk.Checkbutton(self.fields, text=f, variable=flag, command=self.configure).pack(
                side="left", padx=(0, 11))
        self.left.configure(values=(NONE, *self.flags))
        field, op, rhs = q.where[0] if q.where else (NONE, "=", "")
        self.left.set(field)
        self.op.set(op)
        self.right.set(FIELD + rhs.name if isinstance(rhs, Column) else str(rhs))
        groups = [name for name, by in BY.items()
                  if by is None or (q.category in (PARTNERS, PRODUCTS, RULES)
                                    and (by != (CITY,) or q.category == PARTNERS)
                                    and (by != (STORE,) or q.category == PRODUCTS))]
        self.group.configure(values=groups)
        self.group.set(next(k for k, v in BY.items() if v == q.group_by))
        self.selectors = {}
        self.chosen_dims = q.row_dims
        self.only.set(bool(q.common_only))
        self.spread.set(False)
        self.configure()

    def configure(self):
        category, day = self.category.get(), DAYS[self.day.current()]
        spec = CATALOG[category]
        f = self.left.get()
        enabled = f != NONE
        op = self.op.get()
        self.op.configure(state="readonly" if enabled else "disabled")
        if not enabled or op in (EMPTY, FILLED):
            self.right.configure(state="disabled")
        elif op == STATUS:
            options = ("Коллизия", "Нет правила", "Пусто", "Нет данных", "Задано", OUTSIDE)
            self.right.configure(values=options, state="readonly")
            if self.right.get() not in options:
                self.right.current(0)
        else:
            options = [FIELD + name for name, info in spec.items()
                       if name != f and info.kind == spec[f].kind]
            self.right.configure(values=options, state="normal")
            if (self.right.get().startswith(FIELD) and self.right.get() not in options
                    or self.right.get() in ("Коллизия", "Нет правила", "Пусто", "Нет данных", "Задано", OUTSIDE)):
                self.right.set("")
            if not self.right.get() and spec[f].numeric:
                self.right.set("0")
        used = set(self.selected())
        if enabled:
            used.add(f)
            if self.right.get().startswith(FIELD) and op not in (EMPTY, FILLED, STATUS):
                used.add(self.right.get()[len(FIELD):])
        self.start.configure(state="readonly" if CHANGE in used else "disabled")
        previous = {k: v.get() for k, v in self.selectors.items()}
        for widget in self.scope.winfo_children():
            widget.destroy()
        self.selectors = {}
        self.layouts = [self.model.dimensions(category, field, day) for field in spec if field in used]
        dimensions = {d for layout in self.layouts for d in layout}
        for k in (STORE, BRANCH, METHOD):
            if k not in dimensions:
                continue
            label(self.scope, k)
            values = [ALL, *self.model.options(k, day)]
            box = pick(self.scope, values, 15, self.run)
            self.selectors[k] = box
            if previous.get(k) in values:
                box.set(previous[k])
        if self.selectors:
            self.layout.pack(fill="x", pady=4, before=self.filter_bar)
            self.shared.configure(state="normal" if len(self.layouts) > 1 else "disabled")
        else:
            self.layout.pack_forget()
            label(self.scope, "Дополнительная аналитика не требуется")
        self.run()

    def shape_changed(self):
        self.chosen_dims = self.shapes[self.shape.get()]
        self.run()

    def update_shape(self):
        context = {k: v.get() for k, v in self.selectors.items() if v.get() != ALL}
        dims = common_dimensions(self.layouts, context)
        owner = {PRODUCTS: "Товар", ORGS: "Организация"}.get(self.category.get(), OWNER)
        self.shapes = {", ".join((owner, *row)): row for n in range(len(dims), -1, -1)
                       for row in combinations(dims, n)}
        grouped = BY[self.group.get()] is not None
        if grouped or self.chosen_dims not in self.shapes.values():
            self.chosen_dims = None
        self.shape.configure(values=list(self.shapes), state=(
            "readonly" if dims and not grouped else "disabled"))
        current = dims if self.chosen_dims is None else self.chosen_dims
        self.shape.set(next(name for name, row in self.shapes.items() if row == current))

    def group_changed(self):
        if BY[self.group.get()] is not None:
            for field, flag in self.flags.items():
                if not CATALOG[self.category.get()][field].additive:
                    flag.set(False)
        self.configure()

    def selected(self):
        return tuple(f for f, flag in self.flags.items() if flag.get())

    def request(self):
        category = self.category.get()
        owner = None if category == SETTINGS else ANY if self.owner.get() == ALL else self.owner.get()
        fields = self.selected()
        where = ()
        f, op = self.left.get(), self.op.get()
        if f != NONE:
            rhs = self.right.get().strip()
            if op in (EMPTY, FILLED):
                rhs = None
            elif op != STATUS:
                if rhs.startswith(FIELD):
                    rhs = Column(rhs[len(FIELD):])
                elif CATALOG[category][f].numeric:
                    try:
                        rhs = int(rhs)
                    except ValueError:
                        raise ValueError("Укажите целое число или выберите другое поле") from None
            where = ((f, op, rhs),)
        context = tuple((k, v.get()) for k, v in self.selectors.items() if v.get() != ALL)
        group = BY[self.group.get()]
        start = DAYS[self.start.current()] if self.start.instate(["readonly"]) else None
        return Query(category, owner, DAYS[self.day.current()], fields, where, context, start, group,
                     row_dims=self.shapes[self.shape.get()], common_only=self.only.get())

    def edit(self, event):
        if self.right.instate(["!readonly", "!disabled"]) and event.keysym not in (
                "Return", "Up", "Down", "Tab"):
            self.clear("Нажмите Enter или «Выполнить»")

    def clear(self, message):
        self.result = None
        self.rows.delete(*self.rows.get_children())
        self.details.pack_forget()
        self.detail.delete(*self.detail.get_children())
        self.detail_key.configure(text="")
        self.pivot.pack_forget()
        self.sql.configure(state="disabled")
        self.status.configure(text=message, foreground="#915322")

    def run(self):
        self.update_shape()
        try:
            q = self.request()
            result = self.model.query(q)
        except (ValueError, sqlite3.Error, OverflowError) as error:
            self.clear(str(error))
            return
        self.result = result
        self.last = q
        self.sql.configure(state="normal")
        self.axis = None
        self.pivot.pack_forget()
        if len(result.parts) == 1 and result.rows:
            field = result.parts[0]
            columns = result.rows[0][field].columns
            if len(columns) == 2 and any(row[field].rows for row in result.rows):
                self.axis = columns[0]
                label = {STORE: "Склады", METHOD: "Способы", BRANCH: "Филиалы"}[self.axis]
                self.pivot.configure(text=label + " по колонкам")
                self.pivot.pack(side="left", padx=(16, 0))
        if not self.axis:
            self.spread.set(False)
        self.draw()

    def draw(self):
        result, q = self.result, self.last
        current = self.rows.selection()
        self.rows.delete(*self.rows.get_children())
        columns = result.columns
        self.labels = {}
        if self.spread.get():
            field = result.parts[0]
            # Подписи приходят из данных, у колонок свои уникальные имена.
            scope = sorted({r[self.axis] for row in result.rows for r in row[field].rows})
            self.labels = {f"pivot_{i}": value for i, value in enumerate(scope)}
            if self.labels:
                pos = columns.index(field)
                columns = columns[:pos] + tuple(self.labels) + columns[pos+1:]
        nested = result.parts and not self.labels
        self.rows.configure(height=4 if nested else 7)
        spec = CATALOG[q.category]
        headings(self.rows, columns, spec, result.parts)
        for key, title in self.labels.items():
            unit = spec[field].kind if spec[field].numeric else ""
            self.rows.heading(key, text=f"{title}, {unit}" if unit else title)
            self.rows.column(key, anchor="e" if unit else "w")
        for i, row in enumerate(result.rows):
            values, warning = [], False
            for c in result.columns:
                if c in result.parts and self.labels:
                    index = {r[self.axis]: render(r, c) for r in row[c].rows}
                    values.extend(index.get(title, "—") for title in self.labels.values())
                    warning |= "Коллизия" in index.values()
                elif c in result.parts:
                    children = row[c].rows
                    problem = any(r[state(c)] == "Коллизия" for r in children)
                    warning |= problem
                    values.append(f"{len(children)} · Коллизия" if problem else
                                  f"Строк — {len(children)}")
                else:
                    value = render(row, c)
                    values.append(value)
                    warning |= value == "Коллизия"
            insert(self.rows, i, values, warning)
        info = [f"Строк — {len(result.rows)}"]
        for field, amount in result.totals.items():
            value = "—" if amount is None else f"{amount} {spec[field].kind}"
            info.append(f"{field} всего — {value}")
        self.status.configure(text="     ·     ".join(info), foreground="#006e67")
        if q.category == PRODUCTS:
            self.phase.configure(text=(
                "Выберите строку и табличную часть. Прочерк в остатке означает, что позиция не предусмотрена."
                if nested else
                "Прочерк означает неприменимость свойства. На Северном с 15 июля меняется норма."))
        elif q.category == ORGS:
            self.phase.configure(text="С 1 июля у организаций появляется ещё одно измерение — филиал.")
        if self.labels:
            self.phase.configure(text=f"В колонках показана табличная часть «{result.parts[0]}». "
                                      "Прочерк означает отсутствие строки в результате.")
        if q.where and q.where[0][0] in result.parts:
            self.phase.configure(text=f"Отбор внутри таблицы «{q.where[0][0]}». "
                                      "Пустая таблица сохраняет основную строку.")
        if nested and result.rows:
            self.details.pack(fill="both", expand=True)
            self.part.configure(values=result.parts,
                                state="readonly" if len(result.parts) > 1 else "disabled")
            if self.part.get() not in result.parts:
                self.part.current(0)
        else:
            self.details.pack_forget()
        if result.rows and result.parts:
            item = current[0] if current and self.rows.exists(current[0]) else "0"
            self.rows.selection_set(item)
            self.rows.focus(item)
            self.rows.see(item)
        self.show_detail()

    def pick_cell(self, event):
        if not self.result or self.labels or self.rows.identify_region(event.x, event.y) != "cell":
            return
        index = int(self.rows.identify_column(event.x)[1:]) - 1
        field = self.result.columns[index]
        if field in self.result.parts:
            self.part.set(field)
            self.show_detail()

    def show_detail(self):
        self.detail.delete(*self.detail.get_children())
        self.detail_key.configure(text="")
        current = self.rows.selection()
        if not current or not self.result or not self.result.parts or self.labels:
            return
        row = self.result.rows[int(current[0])]
        field = self.part.get()
        part = row[field]
        spec = CATALOG[self.last.category]
        keys = [render(row, c) for c in self.result.columns if c not in spec]
        keys.append(f"Строк — {len(part.rows)}")
        self.detail_key.configure(text="   ·   ".join(keys))
        headings(self.detail, part.columns, spec)
        for i, child in enumerate(part.rows):
            values = [render(child, c) for c in part.columns]
            insert(self.detail, i, values, child[state(field)] == "Коллизия")

    def show_sql(self):
        result, q = self.result, self.last
        box = tk.Toplevel(self.frame)
        box.title("Запрос к срезу свойств")
        text = tk.Text(box, width=88, height=14, font=("Consolas", 11), wrap="word",
                       padx=14, pady=12, foreground="#172f49", relief="flat")
        text.pack(fill="both", expand=True)
        parts = [f"На дату {display(q.day)}", f"Владелец {q.owner or SETTINGS}"]
        if q.start:
            parts.append(f"С {display(q.start)}")
        parts.extend(f"{k} = {v}" for k, v in q.context)
        text.insert("end", " · ".join(parts) + "\n")
        if self.selectors:
            scope = "только общие сочетания" if q.common_only else "все допустимые сочетания"
            text.insert("end", f"Строка — {self.shape.get()} · {scope}\n")
        for field in result.parts:
            dims = self.model.dimensions(q.category, field, q.day)
            extra = [k for k in dims if k not in q.row_dims and k not in dict(q.context)]
            text.insert("end", f"Табличная часть — {field} ({', '.join((*extra, field))})\n")
        text.insert("end", "\n" + result.sql + "\n\n")
        for key, value in result.params.items():
            text.insert("end", f":{key} = {value!r}\n")
        text.configure(state="disabled")
