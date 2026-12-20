"""Конструктор обращений к свойствам. Вкладка в окне второй части."""

from datetime import date, timedelta
import sqlite3
import tkinter as tk
from tkinter import ttk

from property_queries import (
    ACTIVE, ADDRESS, AGE, ANY, BRANCH, CATALOG, CHANGE, CITY, COPIES, Column,
    DEBT, EMPTY, FILLED, FIRST, HOME, LAST, LOT, METHOD, NORM, OPS, ORGS,
    OWNER, PARTNERS, PEOPLE, PRODUCTS, Query, QueryBook, RULES, SETTINGS,
    STATUS, STOCK, STORE, render,
)

ALL = "Все"
NONE = "Без отбора"
BY = {"Без группировки": None, "Общая сумма": (), "По городам": (CITY,),
      "По складам": (STORE,), "По владельцам": (OWNER,)}
FIELD = "Поле · "
JUNE, JULY = "2026-06-10", "2026-07-01"
DAYS = [(date.fromisoformat(FIRST) + timedelta(days=n)).isoformat()
        for n in range((date.fromisoformat(LAST) - date.fromisoformat(FIRST)).days + 1)]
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


class QueryTab:
    def __init__(self, book):
        self.model = QueryBook()
        self.result = None
        self.frame = page = ttk.Frame(book, padding=(14, 8))
        book.add(page, text="  Запросы  ")
        row = line(page)
        label(row, "Пример", True)
        self.preset = pick(row, PRESETS, 29, self.load)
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
        row = line(page)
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
        grid = ttk.Frame(page)
        grid.pack(fill="both", expand=True, pady=4)
        self.rows = ttk.Treeview(grid, show="headings", height=7, selectmode="browse")
        scroll = ttk.Scrollbar(grid, command=self.rows.yview)
        scroll.pack(side="right", fill="y")
        self.rows.configure(yscrollcommand=scroll.set)
        self.rows.pack(side="left", fill="both", expand=True)
        self.rows.tag_configure("odd", background="#f2f7fa")
        self.rows.tag_configure("warn", foreground="#915322")
        ttk.Separator(page).pack(fill="x", pady=(8, 2))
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
            options = ("Коллизия", "Нет правила", "Пусто", "Нет данных", "Задано")
            self.right.configure(values=options, state="readonly")
            if self.right.get() not in options:
                self.right.current(0)
        else:
            options = [FIELD + name for name, info in spec.items()
                       if name != f and info.kind == spec[f].kind]
            self.right.configure(values=options, state="normal")
            if (self.right.get().startswith(FIELD) and self.right.get() not in options
                    or self.right.get() in ("Коллизия", "Нет правила", "Пусто", "Нет данных", "Задано")):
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
        dimensions = {d for field in used if field in spec
                      for d in self.model.dimensions(category, field, day)}
        for k in (STORE, BRANCH, METHOD):
            if k not in dimensions:
                continue
            label(self.scope, k)
            values = [ALL, *self.model.options(k, day)]
            box = pick(self.scope, values, 15, self.run)
            self.selectors[k] = box
            if previous.get(k) in values:
                box.set(previous[k])
        if not self.selectors:
            label(self.scope, "Дополнительная аналитика не требуется")
        self.run()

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
        return Query(category, owner, DAYS[self.day.current()], fields, where, context, start, group)

    def edit(self, event):
        if self.right.instate(["!readonly", "!disabled"]) and event.keysym not in (
                "Return", "Up", "Down", "Tab"):
            self.clear("Нажмите Enter или «Выполнить»")

    def clear(self, message):
        self.rows.delete(*self.rows.get_children())
        self.result = None
        self.sql.configure(state="disabled")
        self.status.configure(text=message, foreground="#915322")

    def run(self):
        try:
            q = self.request()
            result = self.model.query(q)
        except (ValueError, sqlite3.Error, OverflowError) as error:
            self.clear(str(error))
            return
        self.result = result
        self.last = q
        self.sql.configure(state="normal")
        self.rows.delete(*self.rows.get_children())
        self.rows.configure(columns=result.columns)
        spec = CATALOG[q.category]
        for c in result.columns:
            unit = spec[c].kind if c in spec and spec[c].numeric else ""
            self.rows.heading(c, text=f"{c}, {unit}" if unit else c)
            self.rows.column(c, width=120, minwidth=90, anchor="e" if unit else "w")
        for i, row in enumerate(result.rows):
            values = [render(row, c) for c in result.columns]
            tag = "warn" if "Коллизия" in values else "odd" if i % 2 else ""
            self.rows.insert("", "end", values=values, tags=(tag,))
        self.status.configure(text=f"Строк в результате — {len(result.rows)}", foreground="#006e67")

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
        text.insert("end", " · ".join(parts) + "\n\n" + result.sql + "\n\n")
        for key, value in result.params.items():
            text.insert("end", f":{key} = {value!r}\n")
        text.configure(state="disabled")
