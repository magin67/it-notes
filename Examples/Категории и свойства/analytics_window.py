"""Две задачи о составе аналитики. У каждой вкладки своя база в памяти."""

from datetime import date
import sqlite3
import tkinter as tk
from tkinter import font, ttk

from analytics import Delivery, ALL, START, source
from demo_ui import configure
from positions import Ledger, FIRST, NEXT, label, number, ref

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
        book.add(frame, text="  9. Состав аналитики  ")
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
        book.add(frame, text="  10. Счета и позиции  ")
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


class AnalyticsWindow:
    def __init__(self, root):
        self.root = root
        root.title("Категории и свойства   ·   Аналитика и счета")
        text, bold, page, muted = configure(root)
        root.configure(background=page)
        top = tk.Frame(root, bg=page)
        top.pack(fill="x", padx=15, pady=10)
        ttk.Label(top, text="Аналитика и счета", style="Title.TLabel").pack(side="left")
        tk.Label(top, text="Часть II     /     Изменения только в памяти", bg=page,
                 font=text, fg=muted).pack(side="right")
        self.book = ttk.Notebook(root)
        self.book.pack(fill="both", expand=True, padx=14, pady=(0, 12))
        self.delivery = AddressTab(self.book, bold)
        self.ledger = PositionTab(self.book, bold)
        root.protocol("WM_DELETE_WINDOW", self.close)

    def close(self):
        self.delivery.model.close()
        self.ledger.model.close()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = AnalyticsWindow(root)
    root.update_idletasks()
    root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())
    root.mainloop()
