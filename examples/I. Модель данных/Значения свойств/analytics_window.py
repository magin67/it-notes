"""Опыты серии «Значения свойств». Учебные базы в памяти независимы."""

from datetime import date
from queue import Empty, Queue
from statistics import median
from threading import Thread
import sqlite3
import tkinter as tk
from tkinter import font, ttk

import _value_paths
from analytics import Delivery, ALL, START, source
from classification import AGE, DAYS, LIST, Classification
import compare_totals as bench
from demo_ui import configure
from query_window import QueryTab
from positions import Ledger, FIRST, NEXT, label, number, ref
from temporal import AS_OF, STOCK_DAYS, Temporal
from totals import PULSE, PULSE_TREE, TREE, debt
from transfer import AUGUST, DOCS, JULY, JUNE, PAYMENT, Transfer
from universe import (ANY, COPIES, DEFAULT_POLICY, LOT, METHOD, NORM, NO_PRIORITY,
                      ORDER, PRODUCTS, STORE, WEIGHTS, Policy, Universe)

DELIVERY_DAYS = ("2026-06-30", START, "2026-07-02", "2026-07-03")
LEDGER_DAYS = (FIRST, NEXT, "2026-06-22", "2026-06-23")
OPERATIONS = ("Северный → Новый", "Новый → Северный", "Оплата по Д17", "Оплата по Д18")


def display(day):
    return date.fromisoformat(day).strftime("%d.%m.%Y")


def combo(parent, values, width, command):
    box = ttk.Combobox(parent, values=values, width=width, state="readonly")
    box.pack(side="left", padx=(6, 12))
    box.current(0)
    box.bind("<<ComboboxSelected>>", lambda _: command())
    return box


def bar(parent):
    box = ttk.Frame(parent)
    box.pack(fill="x", pady=6)
    return box


def table(parent, cols, rows, bold):
    tree = ttk.Treeview(parent, columns=[c for c, _ in cols], height=rows,
                        show="headings", selectmode="none")
    face = font.Font(font=bold)
    for name, sample in cols:
        width = max(face.measure(name), face.measure(sample or "1 000 000")) + 22
        tree.heading(name, text=name)
        tree.column(name, width=width, minwidth=width, anchor="w" if sample else "e")
    tree.tag_configure("odd", background="#f2f7fa")
    tree.tag_configure("total", background="#dbefeb", foreground="#005c54", font=bold)
    tree.tag_configure("empty", foreground="#915322")
    tree.pack(fill="both", expand=True, pady=5)
    return tree


def notice(widget, text, error=False):
    widget.configure(text=text, foreground="#a33318" if error else "#006e67")


class AddressTab:
    def __init__(self, book, bold):
        frame = ttk.Frame(book, padding=(14, 8))
        book.add(frame, text="  Состав аналитики  ")
        self.model = Delivery()
        self.addresses = self.model.labels("Адреса")
        self.owners = list(self.model.labels("Владельцы"))
        controls = bar(frame)
        ttk.Label(controls, text="На дату", style="Strong.TLabel").pack(side="left")
        self.date = combo(controls, list(map(display, DELIVERY_DAYS)), 12, self.refresh)
        ttk.Label(controls, text="С3   Адрес доставки     /     Тип значения — Адрес",
                  style="Strong.TLabel").pack(side="left")
        ttk.Button(controls, text="Сбросить опыт", command=self.reset).pack(side="right")
        self.info = ttk.Label(frame, style="Hint.TLabel")
        self.info.pack(anchor="w", pady=6)
        self.rows = table(frame, [
            ("Владелец", "Владелец"), ("Состав", "Филиал, Дата"), ("Филиал", "Центр"),
            ("Адрес", "А3"), ("Дом", "Заречье, Садовая, 7"), ("Источник", "все филиалы"),
            ("Действует с", "00.00.0000"),
        ], 5, bold)
        ttk.Label(frame, text="Назначить адрес с выбранной даты", style="Strong.TLabel").pack(
            anchor="w", pady=(12, 3))
        edit = bar(frame)
        ttk.Label(edit, text="Владелец").pack(side="left")
        self.owner = combo(edit, self.owners, 5, self.conditions)
        ttk.Label(edit, text="Филиал").pack(side="left")
        self.branch = combo(edit, ["—"], 16, self.explain)
        ttk.Label(edit, text="Адрес").pack(side="left")
        self.address = combo(edit, list(self.addresses), 5, self.explain)
        ttk.Button(edit, text="Назначить", style="Go.TButton", command=self.save).pack(side="left")
        ttk.Button(edit, text="Прекратить", command=lambda: self.save(True)).pack(side="left", padx=8)
        self.preview = ttk.Label(frame, style="Hint.TLabel")
        self.preview.pack(anchor="w", pady=5)
        ttk.Separator(frame).pack(fill="x", pady=8)
        ttk.Label(frame, text="Попробуйте 2 июля сменить общий адрес О1 на А1. "
                  "Затем прекратите исключение для Севера.").pack(anchor="w")
        ttk.Label(frame, text="«—» в колонке филиала означает, что он неприменим. "
                  "Для адреса прочерк означает, что назначения нет.", style="Hint.TLabel").pack(anchor="w", pady=6)
        self.status = ttk.Label(frame)
        self.status.pack(anchor="w", pady=4)
        self.defaults()

    def defaults(self):
        self.date.current(1)
        self.owner.set("О1")
        self.address.set("А1")
        self.refresh()

    def reset(self):
        self.model.close()
        self.model = Delivery()
        self.defaults()

    def refresh(self):
        self.day = DELIVERY_DAYS[self.date.current()]
        self.data = self.model.report(self.day)
        self.rows.delete(*self.rows.get_children())
        for i, row in enumerate(self.data):
            key = row["Адрес"]
            self.rows.insert("", "end", values=(row["Владелец"], row["Состав"], row["Филиал"] or "—",
                             key or "—", self.addresses.get(key, "—"), source(row),
                             display(row["ДействуетС"]) if key else "—"),
                             tags=("empty",) if not key else (("odd",) if i % 2 else ()))
        self.info.configure(text="Физические лица   ·   Дата             Организации   ·   " +
                            next(r["Состав"] for r in self.data if r["Владелец"] == "О1"))
        self.conditions()

    def conditions(self):
        choices = [r["Филиал"] for r in self.data if r["Владелец"] == self.owner.get()]
        self.keys = [""] if choices == [""] else [ALL, *choices]
        self.branch.configure(values=["Все филиалы" if x == ALL else x or "—" for x in self.keys],
                              state="disabled" if choices == [""] else "readonly")
        self.branch.current(0)
        self.explain()

    def explain(self):
        notice(self.status, "")
        owner = self.owner.get()
        branch = self.keys[self.branch.current()]
        if branch == ALL:
            text = "Общее правило для филиалов " + owner
        elif branch:
            text = f"Правило филиала «{branch}» имеет приоритет"
        else:
            text = "Условие по филиалу отсутствует"
        self.preview.configure(text=f"{text}     ·     {self.addresses[self.address.get()]}")

    def save(self, end=False):
        key = self.keys[self.branch.current()]
        value = None if end else self.address.get()
        self.model.assign(self.owner.get(), self.day, key, value)
        self.refresh()
        self.branch.current(self.keys.index(key))
        self.explain()
        what = "Правило прекращено" if end else f"Назначен адрес {value}"
        notice(self.status, f"{what} с {display(self.day)}. Переключите дату для сравнения.")


class PositionTab:
    def __init__(self, book, bold):
        frame = ttk.Frame(book, padding=(14, 8))
        book.add(frame, text="  Счета и позиции  ")
        self.model = Ledger()
        controls = bar(frame)
        ttk.Label(controls, text="На дату", style="Strong.TLabel").pack(side="left")
        self.date = combo(controls, list(map(display, LEDGER_DAYS)), 12, self.refresh)
        self.date.current(1)
        ttk.Label(controls, text="Обороты с 20 июня включительно", style="Hint.TLabel").pack(side="left")
        ttk.Button(controls, text="Сбросить опыт", command=self.reset).pack(side="right")
        ttk.Button(controls, text="Без проводок", command=lambda: self.reset(False)).pack(
            side="right", padx=8)
        self.rows = table(frame, [
            ("Счёт", "Запасы"), ("Позиция", "П6"), ("Аналитика", "Выставочный, Т1"),
            ("Ед.", "руб."), ("Входящий", ""), ("Дебет", ""), ("Кредит", ""), ("Остаток", ""),
        ], 9, bold)
        self.info = ttk.Label(frame, style="Hint.TLabel")
        self.info.pack(anchor="w", pady=4)
        edit = bar(frame)
        self.operation = combo(edit, OPERATIONS, 23, self.explain)
        self.unit = ttk.Label(edit)
        self.unit.pack(side="left")
        self.amount = ttk.Entry(edit, width=9)
        self.amount.pack(side="left", padx=8)
        self.amount.bind("<Return>", lambda _: self.save())
        ttk.Button(edit, text="Провести", style="Go.TButton", command=self.save).pack(side="left")
        self.preview = ttk.Label(edit, style="Hint.TLabel")
        self.preview.pack(side="left", padx=(12, 0))

        log = ttk.Frame(frame)
        log.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(log, orient="vertical")
        scroll.pack(side="right", fill="y")
        self.log = table(log, [
            ("№", "100"), ("Дата", "00.00.0000"), ("Основание", "Перемещение"),
            ("Дт", "П3"), ("Кт", "П1"), ("Величина", ""), ("Ед.", "руб."),
        ], 2, bold)
        self.log.configure(yscrollcommand=scroll.set)
        scroll.configure(command=self.log.yview)
        self.status = ttk.Label(frame)
        self.status.pack(anchor="w", pady=4)
        self.explain()
        self.refresh()

    def explain(self):
        stock = self.operation.current() < 2
        self.unit.configure(text="Штук" if stock else "Рублей")
        self.amount.delete(0, "end")
        self.amount.insert(0, "6" if stock else "30000")
        self.preview.configure(text="Обе стороны — Запасы, Т1" if stock else "Дт 51, Б1     Кт 62, К1, " +
                               self.operation.get()[-3:])
        notice(self.status, "")

    def reset(self, examples=True):
        self.model.close()
        self.model = Ledger(examples)
        self.operation.current(0)
        self.date.current(1)
        self.explain()
        self.refresh()

    def refresh(self):
        self.day = LEDGER_DAYS[self.date.current()]
        self.rows.delete(*self.rows.get_children())
        data = self.model.report(self.day)
        for total in self.model.report(self.day, totals=True):
            group = [r for r in data if r["Счёт"] == total["Счёт"]]
            for i, r in enumerate([*group, total]):
                last = r is total
                fields = (r["Счёт"], "" if last else ref(r["Номер"]),
                          "Итого по счёту" if last else label(r), r["Единица"],
                          *(number(r[k]) for k in ("Входящий", "Дт", "Кт", "Остаток")))
                self.rows.insert("", "end", values=fields, tags=("total",) if last else
                                 (("odd",) if i % 2 else ()))
        self.log.delete(*self.log.get_children())
        by_id = {r["Номер"]: r for r in data}
        for entry in self.model.journal(self.day):
            item = self.log.insert("", "end", values=(
                entry["Номер"], display(entry["День"]), entry["Основание"], ref(entry["Дебет"]),
                ref(entry["Кредит"]), number(entry["Величина"]), by_id[entry["Дебет"]]["Единица"]))
            self.log.see(item)
        new = next(r for r in data if r["Склад"] == "Новый")
        text = f"Новый, Т1   ·   {ref(new['Номер'])}" if new["Номер"] else "Новый, Т1   ·   ссылка ещё не выдана"
        self.info.configure(text=f"{text}      /      Зелёные строки — итоги. В журнале ниже видны обе стороны.")
        notice(self.status, "Проводка добавляется на выбранную дату. Для повторения с начала нажмите «Без проводок».")

    def save(self):
        try:
            qty = int(self.amount.get().strip())
        except ValueError:
            notice(self.status, "Введите целое число.", True)
            return
        try:
            action = self.operation.current()
            if action < 2:
                origin, target = self.operation.get().split(" → ")
                dr, cr = self.model.move(self.day, qty, origin, target)
            else:
                dr, cr = self.model.payment(self.day, qty, self.operation.get()[-3:])
        except (ValueError, sqlite3.IntegrityError) as err:
            notice(self.status, str(err), True)
            return
        self.refresh()
        notice(self.status, f"Дебет {ref(dr)}    ·    Кредит {ref(cr)}    ·    {number(qty)}    ·    {display(self.day)}")


RULE_DAYS = ("2026-06-19", "2026-06-20", "2026-06-25", "2026-06-30",
             "2026-07-01", "2026-07-02", "2026-07-14", "2026-07-15", "2026-07-16")
ALL_STORES, ALL_METHODS = "Все склады", "Все способы"


def rule_table(parent, cols, rows, bold):
    box = ttk.Frame(parent)
    box.pack(fill="both", expand=True)
    scroll = ttk.Scrollbar(box, orient="vertical")
    scroll.pack(side="right", fill="y")
    tree = table(box, cols, rows, bold)
    tree.configure(yscrollcommand=scroll.set)
    scroll.configure(command=tree.yview)
    tree.tag_configure("conflict", foreground="#932f19", background="#fff1e5")
    return tree


class UniverseTab:
    def __init__(self, book, bold):
        frame = ttk.Frame(book, padding=(14, 8))
        book.add(frame, text="  Универсум  ")
        self.model = Universe()
        top = bar(frame)
        ttk.Label(top, text="На дату", style="Strong.TLabel").pack(side="left")
        self.date = combo(top, list(map(display, RULE_DAYS)), 11, self.refresh)
        ttk.Label(top, text="Владелец").pack(side="left")
        self.owner = combo(top, ["Т1", "Т2", "Без владельца"], 14, self.change_owner)
        ttk.Label(top, text="Свойство").pack(side="left")
        self.prop = combo(top, [NORM, LOT], 9, self.refresh)
        ttk.Button(top, text="Сбросить опыт", command=self.reset).pack(side="right")

        self.caption = ttk.Label(frame, style="Strong.TLabel")
        self.caption.pack(anchor="w", pady=4)
        self.policy_bar = ttk.Frame(frame)
        self.mode = combo(self.policy_bar, [NO_PRIORITY, WEIGHTS, ORDER], 14, self.change_mode)
        self.weights = []
        for label in ("Вес склада", "Вес способа"):
            ttk.Label(self.policy_bar, text=label).pack(side="left")
            box = ttk.Spinbox(self.policy_bar, from_=0, to=999, width=3)
            box.pack(side="left", padx=(4, 8))
            box.bind("<Return>", lambda _: self.apply_policy())
            self.weights.append(box)
        ttk.Label(self.policy_bar, text="Первый").pack(side="left")
        self.first = combo(self.policy_bar, [STORE, METHOD], 7, self.change_mode)
        self.apply_button = ttk.Button(self.policy_bar, text="Применить", command=self.apply_policy)
        self.apply_button.pack(side="right")
        self.answers = rule_table(frame, [
            ("Склад", "Выставочный"), ("Способ", "Самовывоз"), ("Ответ", "Нет правила"),
            ("Подходят", "Р20, Р21, Р22, Р23"), ("Сравнение", "Р20 (1, 0), Р21 (0, 1)"),
            ("Выбраны", "Р20, Р21"),
        ], 5, bold)
        self.answers.bind("<Double-1>", self.pick_answer)
        heading = bar(frame)
        ttk.Label(heading, text="Действующие правила     ·     «До» исключает указанную дату",
                  style="Strong.TLabel").pack(side="left")
        self.open_button = ttk.Button(heading, text="Открыть «Речной»", command=self.open_store)
        self.open_button.pack(side="right")
        self.rules = rule_table(frame, [
            ("Код", "Р99"), ("Где", "Выставочный"), ("Как", "Все способы"),
            ("Значение", "Пусто"), ("С", "00.00.0000"), ("До", "00.00.0000"),
        ], 4, bold)
        self.rules.bind("<Double-1>", self.pick_rule)
        edit = bar(frame)
        self.store = combo(edit, [ALL_STORES], 14, self.preview)
        self.method = combo(edit, [ALL_METHODS], 13, self.preview)
        self.amount = ttk.Entry(edit, width=7)
        self.amount.pack(side="left", padx=(0, 8))
        self.amount.bind("<Return>", lambda _: self.save())
        for title, action in [("Записать", "write"), ("Пусто", "empty"), ("Снять", "stop")]:
            ttk.Button(edit, text=title, command=lambda a=action: self.save(a),
                       style="Go.TButton" if action == "write" else "TButton").pack(side="left", padx=2)
        ttk.Label(frame, text="Двойной щелчок по строке подставляет условия. "
                  "«Пусто» задаёт пустой ответ. «Снять» прекращает правило.", style="Hint.TLabel").pack(anchor="w")
        self.status = ttk.Label(frame, wraplength=720)
        self.status.pack(anchor="w", pady=(5, 0))
        self.defaults()

    def defaults(self):
        self.date.current(3)
        self.prop.set(NORM)
        self.owner.current(0)
        self.amount.delete(0, "end")
        self.amount.insert(0, "10")
        self.change_owner()

    def reset(self):
        self.model.close()
        self.model = Universe()
        self.defaults()

    def change_owner(self):
        owns = self.owner.current() != 2
        old = self.prop.get()
        self.prop.configure(values=(NORM, LOT) if owns else (COPIES,),
                            state="readonly" if owns else "disabled")
        self.prop.current(1 if owns and old == LOT else 0)
        self.refresh()

    def refresh(self):
        self.day = RULE_DAYS[self.date.current()]
        self.who = self.owner.get() if self.owner.current() != 2 else None
        self.what = self.prop.get()
        stores = self.model.stores(self.day)
        self.open_button.configure(state="normal" if self.who and not self.model.db.execute(
            "SELECT 1 FROM Склады WHERE Склад='Речной'").fetchone() else "disabled")
        for box, choices, used in (
                (self.store, [ALL_STORES, *stores], self.what != COPIES),
                (self.method, [ALL_METHODS, *self.model.methods()], self.what == LOT)):
            box.configure(values=choices if used else ["—"], state="readonly" if used else "disabled")
            box.current(0)
        self.show_policy()
        # При появлении «Сравнения» Tk сохраняет ширину растянутых колонок.
        # Вернём им исходную ширину, чтобы «Выбраны» оставалась видна и в узком окне.
        for col in self.answers["columns"]:
            self.answers.column(col, width=self.answers.column(col, "minwidth"))
        self.answers.delete(*self.answers.get_children())
        self.rules.delete(*self.rules.get_children())
        self.results = self.model.report(self.day, self.who, self.what)
        self.active = self.model.active(self.day, self.who, self.what)
        focus = None
        for i, row in enumerate(self.results):
            tags = ("odd",) if i % 2 else ()
            if len(row.scores) > 1:
                tags = ("conflict",) if row.status == "Коллизия" else ("total",)
                focus = str(i)
            elif self.what == LOT and row.warehouse == "Северный" and row.method == "Самовывоз":
                focus = str(i)
            self.answers.insert("", "end", iid=str(i), tags=tags, values=(
                row.warehouse or "—", row.method or "—", row.result,
                ", ".join(f"Р{k}" for k in row.matches) or "—", row.comparison, row.sources))
        if focus is not None:
            self.answers.see(focus)
        for i, row in enumerate(self.active):
            self.rules.insert("", "end", iid=str(i), tags=("odd",) if i % 2 else (), values=(
                f"Р{row['Код']}", ALL_STORES if row["Склад"] == ANY else row["Склад"] or "—",
                ALL_METHODS if row["Способ"] == ANY else row["Способ"] or "—",
                "Пусто" if row["Значение"] is None else row["Значение"],
                display(row["Начало"]), display(row["Конец"]) if row["Конец"] else "—"))
        self.preview()

    def show_policy(self):
        if self.what != LOT:
            self.policy_bar.pack_forget()
            self.answers.configure(height=5, displaycolumns=(
                "Склад", "Способ", "Ответ", "Подходят", "Выбраны"))
            self.caption.configure(text="Минимальный остаток, шт.     ·     Сравните Новый и Южный"
                                   if self.what == NORM else
                                   "Число копий накладной     ·     Общий параметр установки")
            return
        self.answers.configure(height=4, displaycolumns="#all")
        self.policy_bar.pack(before=self.answers.master, fill="x", pady=(0, 2))
        p = self.model.policies(self.day).get((PRODUCTS, LOT), DEFAULT_POLICY)
        self.current_policy = p
        self.mode.set(p.mode)
        self.first.set(p.first)
        for box, weight in zip(self.weights, (p.store_weight, p.method_weight)):
            box.set(weight)
        self.change_mode()
        detail = {WEIGHTS: f"Склад {p.store_weight}, Способ {p.method_weight}",
                  ORDER: "Склад → Способ" if p.first == STORE else "Способ → Склад",
                  NO_PRIORITY: "Проверьте Северный при самовывозе"}[p.mode]
        self.caption.configure(text=f"Товары   ·   Минимальная партия, шт.   ·   {p.mode}   ·   {detail}")

    def change_mode(self):
        for box in self.weights:
            box.configure(state="normal" if self.mode.get() == WEIGHTS else "disabled")
        self.first.configure(state="readonly" if self.mode.get() == ORDER else "disabled")
        notice(self.status, "«Применить» меняет выбор партии для всех товаров с указанной даты.")

    def apply_policy(self):
        if self.what != LOT:
            return
        mode = self.mode.get()
        p = self.current_policy
        try:
            weights = (p.store_weight, p.method_weight)
            if mode == WEIGHTS:
                weights = tuple(int(box.get()) for box in self.weights)
            policy = Policy(mode, *weights, self.first.get() if mode == ORDER else p.first)
        except ValueError:
            notice(self.status, "Введите целые веса от 0 до 999. Настройка не изменена.", True)
            return
        store, method = self.store.get(), self.method.get()
        self.model.set_policy(self.day, PRODUCTS, LOT, policy)
        self.refresh()
        self.store.set(store)
        self.method.set(method)
        notice(self.status, f"С {display(self.day)} для всех товаров действует выбор «{mode}». "
               "Значения в правилах прежние.")

    def preview(self):
        where = " / ".join(x for x in (self.store.get(), self.method.get()) if x != "—")
        notice(self.status, f"С {display(self.day)}     ·     {self.owner.get()}     ·     {where or 'Без аналитики'}")

    def pick_answer(self, event):
        item = self.answers.identify_row(event.y)
        if item:
            row = self.results[int(item)]
            self.store.set(row.warehouse or "—")
            self.method.set(row.method or "—")
            self.preview()

    def pick_rule(self, event):
        item = self.rules.identify_row(event.y)
        if item:
            row = self.active[int(item)]
            self.store.set(ALL_STORES if row["Склад"] == ANY else row["Склад"] or "—")
            self.method.set(ALL_METHODS if row["Способ"] == ANY else row["Способ"] or "—")
            self.amount.delete(0, "end")
            if row["Значение"] is not None:
                self.amount.insert(0, row["Значение"])
            self.preview()

    def open_store(self):
        self.model.open_store("Речной", self.day)
        self.refresh()
        notice(self.status, f"Склад «Речной» открыт {display(self.day)}. Новых правил при открытии не вводили.")

    def save(self, action="write"):
        store, method = self.store.get(), self.method.get()
        warehouse = {ALL_STORES: ANY, "—": None}.get(store, store)
        channel = {ALL_METHODS: ANY, "—": None}.get(method, method)
        if action == "stop" and not any(
                (r["Склад"], r["Способ"]) == (warehouse or "", channel or "") for r in self.active):
            notice(self.status, "Для выбранных условий собственного правила нет. Снимать нечего.", True)
            return
        try:
            value = int(self.amount.get()) if action == "write" else None
        except ValueError:
            notice(self.status, "Введите целое число от 0 до 999 999.", True)
            return
        try:
            self.model.set_rule(self.day, self.who, self.what, warehouse, channel, value,
                                stop=action == "stop")
        except (ValueError, sqlite3.IntegrityError) as err:
            notice(self.status, str(err), True)
            return
        self.refresh()
        self.store.set(store)
        self.method.set(method)
        text = {"write": "Значение записано", "empty": "Задано пустое значение", "stop": "Правило прекращено"}
        notice(self.status, f"{text[action]} с {display(self.day)}     ·     {store}     ·     {method}")


class ClassificationTab:
    def __init__(self, book, bold):
        frame = ttk.Frame(book, padding=(14, 8))
        book.add(frame, text="  Классификация  ")
        top = bar(frame)
        ttk.Label(top, text="На дату", style="Strong.TLabel").pack(side="left")
        self.date = combo(top, list(map(display, DAYS)), 11, self.refresh)
        ttk.Label(top, text="Группа").pack(side="left")
        self.source = combo(top, [AGE, LIST], 13, self.refresh)
        ttk.Label(top, text="Услуга").pack(side="left")
        self.model = Classification()
        self.service = combo(top, self.model.services(), 5, self.refresh)
        ttk.Button(top, text="Сбросить опыт", command=self.reset).pack(side="right")

        self.rates = ttk.Label(frame, style="Strong.TLabel")
        self.rates.pack(anchor="w", pady=3)
        self.people = table(frame, [
            ("Гость", "Ф1"), ("Лет", "14"), (AGE, "Старшая"), (LIST, "Младшая, Старшая"),
            ("Скидка", "20 %"), ("Основание", "Нет правила скидки"),
        ], 4, bold)
        self.people.tag_configure("problem", foreground="#932f19", background="#fff1e5")
        edit = bar(frame)
        ttk.Label(edit, text="Черновик списка").pack(side="left")
        self.person = combo(edit, [r["id"] for r in self.model.team.report(DAYS[0])], 5, self.pick)
        self.names = self.model.bands()
        self.flags = {}
        for key, name in self.names.items():
            flag = tk.BooleanVar(master=frame)
            self.flags[key] = flag
            ttk.Checkbutton(edit, text=name, variable=flag).pack(side="left", padx=(0, 10))
        ttk.Button(edit, text="Записать в список", style="Go.TButton", command=self.assign).pack(side="left")
        self.hint = ttk.Label(frame, style="Hint.TLabel")
        self.hint.pack(anchor="w", pady=(1, 6))

        ttk.Separator(frame).pack(fill="x", pady=6)
        ttk.Label(frame, text="Банки    ·    Что останется, если стереть код?",
                  style="Strong.TLabel").pack(anchor="w", pady=4)
        self.orgs = table(frame, [
            ("Организация", "О1"), ("Код", "Б1234567"), ("По карточке", "нет"),
            ("По коду", "нет"), ("Проверка", "Не заполнен код"),
        ], 3, bold)
        bank = bar(frame)
        ttk.Label(bank, text="Организация").pack(side="left")
        self.org = combo(bank, [r["id"] for r in self.model.banks()], 5, self.pick_bank)
        ttk.Label(bank, text="Код").pack(side="left")
        self.code = ttk.Entry(bank, width=9)
        self.code.pack(side="left", padx=8)
        self.code.bind("<Return>", lambda _: self.save_bank())
        ttk.Button(bank, text="Записать карточку", style="Go.TButton", command=self.save_bank).pack(side="left")
        ttk.Button(bank, text="Убрать из списка", command=lambda: self.save_bank(True)).pack(
            side="left", padx=8)
        self.bank_info = ttk.Label(frame, style="Hint.TLabel")
        self.bank_info.pack(anchor="w", pady=3)
        self.defaults()

    def defaults(self):
        self.date.current(1)
        self.source.set(LIST)
        self.service.set("У2")
        self.person.set("Ф2")
        self.org.set("О2")
        self.refresh()
        self.refresh_banks()

    def reset(self):
        self.model.close()
        self.model = Classification()
        self.defaults()

    def refresh(self):
        day = DAYS[self.date.current()]
        service = self.service.get()
        rules = [f"{r['rule']}   {r['label']} — {r['pct']} %" for r in self.model.rules(service)]
        self.rates.configure(text=f"{service}   ·   Скидка     /     " + "       ".join(rules))
        self.rows = self.model.report(day, self.source.get(), service)
        self.people.delete(*self.people.get_children())
        for i, row in enumerate(self.rows):
            age = row.years if row.years is not None else "?"
            draft = ", ".join(self.names[k] for k in row.draft)
            reason = row.problem or f"{row.rule}   ·   {self.names[row.band]}"
            self.people.insert("", "end", values=(row.person, age, self.names.get(row.by_age, "—"),
                               draft or "—", row.discount, reason),
                               tags=("problem",) if row.problem else (("odd",) if i % 2 else ()))
        self.pick()
        errors = [r.person for r in self.rows if len(r.draft) != 1]
        if self.source.get() == LIST and errors:
            self.hint.configure(text="Нужна ровно одна группа. Проверьте черновик для " +
                                ", ".join(errors) + ".")
        else:
            self.hint.configure(text="Список действует весь заезд. Возраст вычисляется на выбранную дату.")

    def pick(self):
        row = next(r for r in self.rows if r.person == self.person.get())
        for key, flag in self.flags.items():
            flag.set(key in row.draft)

    def assign(self):
        self.model.assign(self.person.get(), [k for k, flag in self.flags.items() if flag.get()])
        self.refresh()

    def refresh_banks(self):
        self.cards = self.model.banks()
        self.orgs.delete(*self.orgs.get_children())
        for i, r in enumerate(self.cards):
            self.orgs.insert("", "end", values=(r["id"], r["code"] or "—",
                             "да" if r["listed"] else "нет", "да" if r["by_code"] else "нет",
                             "Не заполнен код" if r["missing"] else "—"),
                             tags=("empty",) if r["missing"] else (("odd",) if i % 2 else ()))
        self.pick_bank()

    def pick_bank(self):
        self.code.delete(0, "end")
        self.code.insert(0, self.cards[self.org.current()]["code"] or "")
        notice(self.bank_info, "Пустой код сохраняет карточку банка. «Убрать из списка» удаляет карточку вместе с кодом.")

    def save_bank(self, remove=False):
        if remove:
            self.model.remove_bank(self.org.get())
        else:
            self.model.set_bank(self.org.get(), self.code.get())
        self.refresh_banks()


class TemporalTab:
    def __init__(self, book, bold):
        frame = ttk.Frame(book, padding=(14, 8))
        book.add(frame, text="  Время  ")
        self.model = Temporal()
        controls = bar(frame)
        ttk.Label(controls, text="Гость").pack(side="left")
        people = [r["id"] for r in self.model.guests.team.report(DAYS[0])]
        self.person = combo(controls, people, 5, self.show_group)
        ttk.Label(controls, text="Возраст на дату").pack(side="left")
        self.age = combo(controls, list(map(display, DAYS)), 11, self.show_group)
        ttk.Label(controls, text="Правила на дату").pack(side="left")
        self.rule = combo(controls, list(map(display, DAYS)), 11, self.show_group)
        ttk.Button(controls, text="Сбросить опыт", command=self.reset).pack(side="right")

        history = bar(frame)
        ttk.Label(history, text="Учесть записи по").pack(side="left")
        moments = [f"{display(t[:10])}  {t[11:]}" for t in AS_OF]
        self.known = combo(history, moments, 19, self.show_group)
        self.caption = ttk.Label(history, style="Strong.TLabel")
        self.caption.pack(side="left")
        self.groups = table(frame, [
            ("Способ выбора", "Редакция целиком"), ("Границы", "0, 14, 15"),
            ("Пол", "14"), ("Группа", "Младшая"), ("У1", "20 %"), ("Правило", "Р2"),
        ], 3, bold)
        self.groups.tag_configure("wrong", foreground="#932f19", background="#fff1e5")
        self.info = ttk.Label(frame, style="Hint.TLabel")
        self.info.pack(anchor="w", pady=4)
        ttk.Separator(frame).pack(fill="x", pady=6)

        edit = bar(frame)
        ttk.Label(edit, text="Т1   ·   Северный     /     Общая норма с 1 июля, шт.",
                  style="Strong.TLabel").pack(side="left")
        self.qty = ttk.Entry(edit, width=8)
        self.qty.pack(side="left", padx=10)
        self.qty.bind("<Return>", lambda _: self.save())
        self.apply = ttk.Button(edit, text="Изменить норму", style="Go.TButton", command=self.save)
        self.apply.pack(side="left")
        self.stock = table(frame, [
            ("На дату", "00.00.0000"), ("Общая", "999999"), ("Своя", "50"),
            ("Активны", "Р2, Р4"), ("По записям", "999999"), ("По границам", "999999"),
            ("Выбрано", "Р4"),
        ], 4, bold)
        self.status = ttk.Label(frame)
        self.status.pack(anchor="w", pady=4)
        self.defaults()

    def defaults(self):
        self.person.current(0)
        self.age.current(1)
        self.rule.current(1)
        self.known.current(3)
        self.qty.delete(0, "end")
        self.qty.insert(0, "12")
        self.show_group()
        self.show_stock()

    def reset(self):
        self.model.close()
        self.model = Temporal()
        self.defaults()

    def show_group(self):
        self.result = g = self.model.guest(self.person.get(), DAYS[self.age.current()],
                                           DAYS[self.rule.current()], AS_OF[self.known.current()])
        names = self.model.guests.bands()
        age = "?" if g.years is None else str(g.years)
        self.caption.configure(text=f"Полных лет — {age}     ·     Редакция {g.edition or '—'}")
        self.groups.delete(*self.groups.get_children())
        for i, (name, value) in enumerate(g.variants()):
            tags = ("odd",) if i == 1 else ()
            if i == 2 and value.bounds != g.full.bounds:
                tags = ("wrong",)
            floor = "—" if value.floor is None else value.floor
            self.groups.insert("", "end", tags=tags, values=(
                name, ", ".join(map(str, value.bounds)) or "—", floor, names.get(value.band, "—"),
                value.discount, value.rule or "—"))
        if g.problem:
            notice(self.info, g.problem + ". Скидка по группе не определена.", True)
        elif g.mistake.band != g.full.band:
            notice(self.info, "Если забыть снять границу 14, гость останется в старшей группе.", True)
        elif g.mistake.bounds != g.full.bounds:
            notice(self.info, "Ответы совпали, хотя границы разные. Проверьте Ф1 на 1 июля.")
        else:
            notice(self.info, "Исправление ввели 3 июля в 10:00. Сравните с ответом на минуту раньше.")

    def show_stock(self):
        self.rows = [self.model.warehouse(day) for day in STOCK_DAYS]
        self.stock.delete(*self.stock.get_children())
        for i, row in enumerate(self.rows):
            self.stock.insert("", "end", values=(
                display(row.day), row.common, "—" if row.private is None else row.private,
                ", ".join(f"Р{k}" for k in row.active), row.by_assignment, row.by_activity,
                f"Р{row.chosen}"), tags=("total",) if i == 3 else (("odd",) if i % 2 else ()))
        notice(self.status, f"15 июля прекращается Р2. Уже действует Р4 с нормой {self.rows[-1].by_activity} шт.")

    def save(self):
        try:
            self.model.set_common(int(self.qty.get()))
        except ValueError:
            notice(self.status, "Введите целое число от 0 до 999 999.", True)
            return
        self.show_stock()


class TransferTab:
    def __init__(self, book, bold):
        frame = ttk.Frame(book, padding=(14, 8))
        book.add(frame, text="  Перенос  ")
        self.model = Transfer()
        head = bar(frame)
        ttk.Label(head, text="Счёт 62   ·   К1   ·   Остаток на 30 июня — 110 000 руб.",
                  style="Strong.TLabel").pack(side="left")
        ttk.Button(head, text="Сбросить опыт", command=self.reset).pack(side="right")
        edit = bar(frame)
        self.fields = []
        for name, width in (("Д17", 10), ("Д18", 10), ("Основание", 18)):
            ttk.Label(edit, text=name).pack(side="left")
            field = ttk.Entry(edit, width=width)
            field.pack(side="left", padx=(5, 12))
            self.fields.append(field)
        self.presets = []
        for title, amounts in (("Сверка", (70000, 40000)), ("Гипотеза", (60000, 50000))):
            button = ttk.Button(edit, text=title,
                                command=lambda a=amounts, t=title: self.fill(*a, t))
            button.pack(side="left", padx=3)
            self.presets.append(button)

        actions = bar(frame)
        self.split = ttk.Button(actions, text="1 июля · Перенести", style="Go.TButton",
                                command=self.distribute)
        self.split.pack(side="left", padx=(0, 18))
        self.amounts = (PAYMENT, 110000)
        self.amount = combo(actions, [number(n) for n in self.amounts], 9, self.show_payment)
        self.pay = ttk.Button(actions, text="Оплатить Д17",
                              command=lambda: self.run(self.model.payment, JULY,
                                                       self.amounts[self.amount.current()], "Д17"))
        self.merge = ttk.Button(actions, text="1 августа · Свернуть",
                                command=lambda: self.run(self.model.merge))
        for button in (self.pay, self.merge):
            button.pack(side="left", padx=(0, 10))
        self.status = ttk.Label(frame)
        self.status.pack(anchor="w", pady=4)
        self.rows = table(frame, [
            ("На дату", "01.07 · после переноса"), ("П7 · К1", ""), ("П4 · Д17", ""),
            ("П5 · Д18", ""), ("Итого 62", ""), ("П3 · Банк", ""),
        ], 4, bold)
        self.info = ttk.Label(frame, style="Hint.TLabel")
        self.info.pack(anchor="w", pady=5)
        ttk.Label(frame, text="Проводки по порядку проведения, руб.", style="Strong.TLabel").pack(
            anchor="w", pady=(6, 0))
        self.log = table(frame, [
            ("Дата", "00.00.0000"), ("Вид", "Перенос"), ("Дт", "П7"), ("Кт", "П7"),
            ("Сумма", ""), ("Основание", "Свёртка по контрагенту"),
        ], 6, bold)
        self.refresh()
        self.fill(70000, 0, "Только Д17")

    def fill(self, first, second, basis):
        for field, value in zip(self.fields, (first, second, basis)):
            field.delete(0, "end")
            field.insert(0, str(value))
        notice(self.status, "Нажмите «Перенести». Можно изменить суммы и основание.")

    def show_payment(self):
        before = self.model.balances(JULY, opening=True)
        amount = self.amounts[self.amount.current()]
        notice(self.status, f"После оплаты на Д17 будет {number(before[4] - amount)} руб., "
               f"на счёте 62 всего {number(before[4] + before[5] - amount)} руб.")

    def distribute(self):
        try:
            values = [int(field.get().replace(" ", "")) for field in self.fields[:2]]
        except ValueError:
            notice(self.status, "Укажите обе суммы в целых рублях.", True)
            return
        shares = {("К1", doc): value for doc, value in zip(DOCS, values)}
        self.run(self.model.split, shares, self.fields[2].get())

    def run(self, action, *args):
        try:
            action(*args)
        except (ValueError, sqlite3.IntegrityError) as exc:
            notice(self.status, str(exc), True)
            return
        self.refresh()

    def reset(self):
        self.model.close()
        self.model = Transfer()
        self.amount.current(0)
        self.refresh()
        self.fill(70000, 0, "Только Д17")

    def refresh(self):
        opening = self.model.balances(JULY, opening=True)
        end = self.model.balances(JULY)
        merged = self.model.balances(AUGUST, opening=True)
        stages = (("30.06 · конец дня", self.model.balances(JUNE)), ("01.07 · после переноса", opening),
                  ("01.07 · конец дня", end), ("01.08 · после свёртки", merged))
        self.rows.delete(*self.rows.get_children())
        for title, row in stages:
            amounts = ("—",) * 5 if row is None else tuple(map(number, (
                row[7], row[4], row[5], row[7] + row[4] + row[5], row[3])))
            self.rows.insert("", "end", values=(title, *amounts),
                             tags=("empty",) if row is None else ("total",) if row is merged else ())

        self.log.delete(*self.log.get_children())
        for line in self.model.journal():
            self.log.insert("", "end", values=(
                display(line["День"]), line["Вид"], ref(line["Дебет"]), ref(line["Кредит"]),
                number(line["Сумма"]), line["Основание"] or "Поступление в банк"),
                tags=("odd",) if line["Вид"] == "Перенос" else ())

        turnover = self.model.turnover(JULY)
        for widget in (*self.fields, *self.presets, self.split):
            widget.configure(state="normal" if opening is None else "disabled")
        july_open = opening is not None and merged is None
        can_pay = july_open and "Оплата" not in turnover
        self.amount.configure(state="readonly" if can_pay else "disabled")
        self.pay.configure(state="normal" if can_pay else "disabled")
        self.merge.configure(state="normal" if july_open else "disabled")
        if turnover is None:
            self.info.configure(text="Прочерк — переход ещё не выполнен. Ноль — остаток известен.")
            return
        debit, credit = turnover.get("Перенос", (0, 0))
        paid = turnover.get("Оплата", (0, 0))[1]
        self.info.configure(text=f"1 июля   ·   Обороты 62   ·   Перенос  Дт {number(debit)}  "
                                 f"Кт {number(credit)}   ·   Оплата  Кт {number(paid)}")
        if merged:
            notice(self.status, "Снова П7. Июльские суммы по документам сохранились. Сравните оба варианта.")
        elif paid and end[4] and end[4] + end[5] == 0:
            notice(self.status, "Итого по счёту ноль. Сверните остатки и посмотрите, сколько будет проводок.")
        elif paid:
            notice(self.status, f"После оплаты на Д17 осталось {number(end[4])} руб. "
                   "Теперь сверните остатки по К1.")
        else:
            notice(self.status, "Перенос выполнен. Сравните остатки до и после оплаты по Д17.")


class TotalsTab:
    def __init__(self, book, bold):
        frame = ttk.Frame(book, padding=(14, 8))
        book.add(frame, text="  Итоги  ")
        self.model = debt()
        self.tree = debt(TREE)
        self.pulse_tree = debt(PULSE_TREE)
        edit = bar(frame)
        ttk.Label(edit, text="Долг РиК", style="Strong.TLabel").pack(side="left", padx=(0, 12))
        self.early = ttk.Button(edit, text="7-е · −30", command=lambda: self.post(7, -30))
        self.extra = ttk.Button(edit, text="15-е · +5", command=lambda: self.post(15, 5))
        self.recalc = ttk.Button(edit, command=self.settle)
        for button in (self.early, self.extra, self.recalc):
            button.pack(side="left", padx=(0, 8))
        self.mode = combo(edit, [PULSE, PULSE_TREE, TREE], 19, self.refresh)
        ttk.Button(edit, text="Сбросить опыт", command=self.reset).pack(side="right")
        self.rows = table(frame, [
            ("Граница", "25-е"), ("Оборот", ""), ("Хранимый итог", ""),
            ("Амплитуда", ""), ("Поправка", ""), ("Остаток", ""),
        ], 4, bold)
        read = bar(frame)
        ttk.Label(read, text="На дату").pack(side="left")
        self.day = combo(read, [f"{i}-е" for i in range(1, 26)], 6, self.refresh)
        self.day.current(7)
        self.answer = ttk.Label(read, style="Strong.TLabel")
        self.answer.pack(side="left")
        self.refresh()

        ttk.Separator(frame).pack(fill="x", pady=6)
        controls = bar(frame)
        ttk.Label(controls, text="Вставки задним числом", style="Strong.TLabel").pack(side="left")
        self.case = combo(controls, list(bench.CASES.values()), 15, self.clear)
        self.case.current(1)
        ttk.Label(controls, text="Записей").pack(side="left")
        self.size = combo(controls, [12, bench.EDITS, 2400], 6, self.clear)
        self.size.current(1)
        ttk.Label(controls, text="Шаг, дней").pack(side="left")
        self.step = combo(controls, [1, 7, bench.STEP, 90], 5, self.clear)
        self.step.current(2)
        self.measure = ttk.Button(controls, text="Сравнить", command=self.start, style="Go.TButton")
        self.measure.pack(side="right")
        self.status = ttk.Label(frame, style="Hint.TLabel")
        self.status.pack(anchor="w", pady=2)
        self.timings = table(frame, [
            ("Способ", "Остатки на границах"), ("Запись, мкс", ""), ("На дату, мкс", ""),
            ("За 90 дней, мкс", ""), ("Правок итогов", ""),
            ("Строк поправок", ""), ("Пересчёт, мкс", ""),
        ], len(bench.METHODS), bold)
        self.clear()

    def post(self, day, amount):
        self.model.post([(day, amount)])
        self.tree.post([(day, amount)])
        self.pulse_tree.post([(day, amount)])
        (self.early if day == 7 else self.extra).configure(state="disabled")
        self.refresh()

    def settle(self):
        self.model.settle(self.next_edge)
        self.pulse_tree.settle(self.next_edge)
        self.refresh()

    def reset(self):
        self.model.close()
        self.tree.close()
        self.pulse_tree.close()
        self.model = debt()
        self.tree = debt(TREE)
        self.pulse_tree = debt(PULSE_TREE)
        self.mode.current(0)
        self.early.configure(state="normal")
        self.extra.configure(state="normal")
        self.day.current(7)
        self.refresh()

    def refresh(self):
        self.rows.delete(*self.rows.get_children())
        day = self.day.current() + 1
        mode = self.mode.get()
        if mode == TREE:
            self.recalc.configure(text="Пересчитать итог", state="disabled")
            self.headings(("№", "С дня", "По день", "Интервалов", "Оборот", "В расчёт"))
            rows, tail = self.tree.blocks(day)
            parts = []
            for j, left, right, value, used in rows:
                self.rows.insert("", "end", values=(j, left + 1, right, j & -j, value,
                                                     value if used else "—"),
                                 tags=("total",) if used else ())
                if used:
                    parts.append(f"{value:+}")
            terms = " ".join(parts) or "0"
            self.answer.configure(text=f"Блоки   {terms}       Журнал   {tail:+}       "
                                  f"Остаток   {self.tree.balance(day)}")
            return

        model = self.pulse_tree if mode == PULSE_TREE else self.model
        data = model.trace()
        self.next_edge = next((r[0] for r in data if r[4]), None)
        self.recalc.configure(text=f"Пересчитать {self.next_edge}-е" if self.next_edge else "Пересчитать итог",
                              state="normal" if self.next_edge else "disabled")
        if mode == PULSE_TREE:
            self.show_pulse_blocks(day, data)
            return
        self.headings(self.rows["columns"])
        for edge, flow, base, impulse, shift, result in data:
            self.rows.insert("", "end", values=(f"{edge}-е", flow, base, impulse, shift, result),
                             tags=("total",) if shift else ())
        self.show_balance()

    def headings(self, titles):
        for column, title in zip(self.rows["columns"], titles):
            self.rows.heading(column, text=title)

    def show_pulse_blocks(self, day, data):
        self.headings(("Граница", "Блок", "Амплитуда", "В блоке", "В расчёт", "Итог"))
        rows, tail = self.pulse_tree.blocks(day)
        stored = self.pulse_tree.opening
        shift = 0
        for (_, lo, hi, value, used), (_, _, base, impulse, _, _) in zip(rows, data):
            self.rows.insert("", "end", values=(f"{hi}-е", f"({lo}, {hi}]", impulse, value,
                                                 value if used else "—", base),
                             tags=("total",) if used else ())
            if hi <= day:
                stored = base
            if used:
                shift += value
        self.answer.configure(text=f"Итог   {stored}       Поправка   {shift:+}       Журнал   {tail:+}"
                              f"       Остаток   {self.pulse_tree.balance(day)}")

    def show_balance(self):
        amount = self.model.balance(self.day.current() + 1)
        change = self.model.turnover(10, 25)
        self.answer.configure(text=f"Остаток   {amount}       ·       Изменение с конца 10-го по 25-е   {change:+}")

    def clear(self):
        self.timings.delete(*self.timings.get_children())
        for method in bench.METHODS:
            self.timings.insert("", "end", values=(method, *("—",) * 6))
        notice(self.status, "Отдельный журнал · 43 200 движений. Правки итогов считаем за весь пакет.")

    def start(self):
        case = tuple(bench.CASES)[self.case.current()]
        size, step = int(self.size.get()), int(self.step.get())
        self.clear()
        for widget in (self.case, self.size, self.step, self.measure):
            widget.configure(state="disabled")
        notice(self.status, "Сравниваем восемь способов на копиях журнала. Проверяем каждый ответ…")
        # Рабочий поток создаёт собственные соединения SQLite и не обращается к Tk.
        replies = Queue()

        def run():
            try:
                replies.put(bench.compare(case, edits=size, step=step))
            except Exception as error:
                replies.put(error)

        Thread(target=run, daemon=True).start()
        self.status.after(100, self.poll, replies)

    def poll(self, replies):
        try:
            result = replies.get_nowait()
        except Empty:
            self.status.after(100, self.poll, replies)
            return
        for widget in (self.case, self.size, self.step):
            widget.configure(state="readonly")
        self.measure.configure(state="normal")
        if isinstance(result, Exception):
            notice(self.status, str(result), True)
            return
        self.timings.delete(*self.timings.get_children())
        for i, row in enumerate(result):
            values = [f"{median(times):.2f}".replace(".", ",") for times in
                      (row.writes, row.balances, row.turnovers)]
            extra = "—" if row.corrections is None else number(row.corrections)
            recalc = f"{median(row.settlements):.2f}".replace(".", ",") if row.settlements else "—"
            cells = (row.method, *values, number(row.updates), extra, recalc)
            self.timings.insert("", "end", values=cells, tags=("odd",) if i % 2 else ())
        notice(self.status, f"Ответы совпали · медиана {bench.RUNS} прогонов. "
               "Строки до пересчёта. Время пересчёта одной границы.")


class AnalyticsWindow:
    def __init__(self, root):
        self.root = root
        root.title("Категории и свойства   ·   Аналитика и счета")
        text, bold, page, muted = configure(root)
        root.configure(background=page)
        top = tk.Frame(root, bg=page)
        top.pack(fill="x", padx=15, pady=10)
        ttk.Label(top, text="Аналитика и счета", style="Title.TLabel").pack(side="left")
        tk.Label(top, text="Значения свойств     /     Изменения только в памяти", bg=page,
                 font=text, fg=muted).pack(side="right")
        self.book = ttk.Notebook(root)
        self.book.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        self.delivery = AddressTab(self.book, bold)
        self.ledger = PositionTab(self.book, bold)
        self.universe = UniverseTab(self.book, bold)
        self.classification = ClassificationTab(self.book, bold)
        self.temporal = TemporalTab(self.book, bold)
        self.transfer = TransferTab(self.book, bold)
        self.totals = TotalsTab(self.book, bold)
        self.queries = QueryTab(self.book)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        self.delivery.model.close()
        self.ledger.model.close()
        self.universe.model.close()
        self.classification.model.close()
        self.temporal.model.close()
        self.transfer.model.close()
        self.totals.model.close()
        self.totals.tree.close()
        self.totals.pulse_tree.close()
        self.queries.model.close()
        self.root.destroy()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Аналитика и счета")
    start = parser.add_mutually_exclusive_group()
    start.add_argument("--universe", action="store_true", help="сразу открыть вкладку «Универсум»")
    start.add_argument("--classification", action="store_true", help="сразу открыть вкладку «Классификация»")
    start.add_argument("--temporal", action="store_true", help="сразу открыть вкладку «Время»")
    start.add_argument("--transfer", action="store_true", help="сразу открыть вкладку «Перенос»")
    start.add_argument("--totals", action="store_true", help="сразу открыть вкладку «Итоги»")
    start.add_argument("--queries", action="store_true", help="сразу открыть запросы к свойствам")
    options = parser.parse_args()
    root = tk.Tk()
    app = AnalyticsWindow(root)
    if options.universe:
        app.book.select(2)
    elif options.classification:
        app.book.select(3)
    elif options.temporal:
        app.book.select(4)
    elif options.transfer:
        app.book.select(5)
    elif options.totals:
        app.book.select(6)
    elif options.queries:
        app.book.select(7)
    root.update_idletasks()
    root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())
    root.mainloop()
