"""Интерактивный опыт «Контрагенты». Запуск отдельно или из окна с составом команды."""

import sqlite3
import tkinter as tk
from tkinter import ttk

from counterparties import Counterparties
from demo_ui import configure


class PartyWindow:
    def __init__(self, root):
        self.root = root
        root.title("Категории и свойства   ·   Контрагенты")
        self.model = Counterparties()
        self.ref = None
        self.inherit = tk.BooleanVar(master=root, value=True)
        self.design()
        self.refresh("К1")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.update_idletasks()
        root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())

    def design(self):
        text, bold, page, muted = configure(self.root)
        self.root.configure(background=page)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(2, weight=1)

        def strip(row):
            frame = ttk.Frame(self.root, padding=(14, 11))
            frame.grid(row=row, column=0, sticky="nsew", padx=16, pady=(0, 10))
            return frame

        top = tk.Frame(self.root, bg=page)
        top.grid(row=0, column=0, sticky="ew", padx=17, pady=12)
        ttk.Label(top, text="Контрагенты", style="Title.TLabel").pack(side="left")
        ttk.Button(top, text="Сбросить опыт", command=self.reset).pack(side="right")
        tk.Label(top, text="Изменения только в памяти", bg=page, fg=muted,
                 font=text).pack(side="right", padx=12)

        lookup = strip(1)
        ttk.Label(lookup, text="1   Свойство «Контрагент»", style="Strong.TLabel").grid(
            row=0, column=0, columnspan=6, sticky="w", pady=(0, 8))
        ttk.Label(lookup, text="Владелец").grid(row=1, column=0, sticky="w")
        self.owner = ttk.Combobox(lookup, state="readonly", width=22, font=text)
        self.owner.grid(row=1, column=1, padx=(8, 16))
        ttk.Label(lookup, text="Фирма").grid(row=1, column=2)
        self.firm = ttk.Combobox(lookup, state="readonly", width=17, font=text)
        self.firm.grid(row=1, column=3, padx=8)
        for combo in (self.owner, self.firm):
            combo.bind("<<ComboboxSelected>>", self.find)
        self.answer = ttk.Label(lookup, style="Strong.TLabel", width=16)
        self.answer.grid(row=1, column=4, sticky="w", padx=6)
        lookup.columnconfigure(5, weight=1)
        self.add = ttk.Button(lookup, text="Зарегистрировать", command=self.register, style="Go.TButton")
        self.add.grid(row=1, column=5, sticky="e")

        panel = strip(2)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        ttk.Label(panel, text="2   Пространство значений категории «Контрагенты»",
                  style="Strong.TLabel").grid(row=0, column=0, sticky="w", pady=(0, 8))
        self.totals = ttk.Label(panel, style="Hint.TLabel")
        self.totals.grid(row=0, column=0, sticky="e", pady=(0, 8))
        cols = ("Ссылка", "Владелец", "Категория владельца", "Фирма", "Представление", "Источник", "Лимит")
        self.table = ttk.Treeview(panel, columns=cols, show="headings", selectmode="browse", height=5)
        for key, width in zip(cols, (72, 90, 163, 138, 197, 90, 74)):
            self.table.heading(key, text=key)
            self.table.column(key, width=width, anchor="center")
        self.table.tag_configure("odd", background="#f3f7fa")
        self.table.grid(row=1, column=0, sticky="nsew")
        bar = ttk.Scrollbar(panel, orient="vertical", command=self.table.yview)
        bar.grid(row=1, column=1, sticky="ns")
        self.table.configure(yscrollcommand=bar.set)
        self.table.bind("<<TreeviewSelect>>", self.pick)
        ttk.Label(panel, text="Выберите ссылку в таблице. Сверху восстановится пара «Владелец, Фирма». "
                  "Источник показывает, чьё представление видно.", style="Hint.TLabel").grid(
            row=2, column=0, sticky="w", pady=(7, 0))

        editor = strip(3)
        self.editor = editor
        self.no_card = ttk.Label(
            self.root, text="Владелец уже есть в базе. Для выбранной фирмы его роль ещё не задана.\n"
                            "Нажмите «Зарегистрировать», чтобы получить ссылку контрагента.",
            anchor="center", justify="center", style="Hint.TLabel",
        )
        editor.columnconfigure((1, 4), weight=1)
        ttk.Separator(editor, orient="vertical").grid(row=0, column=2, rowspan=5, sticky="ns", padx=17)
        self.headings, self.labels, self.entries = [], {}, {}
        for offset, keys in [(0, ("name", "detail", "site")), (3, ("title", "limit", "special"))]:
            heading = ttk.Label(editor, style="Strong.TLabel")
            heading.grid(row=0, column=offset, columnspan=2, sticky="w", pady=(0, 6))
            self.headings.append(heading)
            for i, key in enumerate(keys, 1):
                label = ttk.Label(editor, width=23)
                label.grid(row=i, column=offset, sticky="w")
                entry = ttk.Entry(editor, font=text, width=23)
                entry.grid(row=i, column=offset+1, sticky="ew", pady=3)
                self.labels[key], self.entries[key] = label, entry
        self.labels["site"].configure(text="Сайт")
        self.labels["title"].configure(text="Представление")
        self.labels["limit"].configure(text="Лимит, тыс. руб.")
        self.use_owner = ttk.Checkbutton(editor, text="Брать представление у владельца",
                                         variable=self.inherit, command=self.toggle)
        self.use_owner.grid(row=4, column=3, columnspan=2, sticky="w", pady=(7, 0))
        ttk.Label(editor, text="Изменения слева видны во всех ролях владельца.",
                  style="Hint.TLabel").grid(row=4, column=0, columnspan=2, sticky="w", pady=(7, 0))
        bottom = tk.Frame(self.root, bg=page)
        bottom.grid(row=4, column=0, sticky="ew", padx=18, pady=(0, 14))
        self.notice = tk.Label(bottom, bg=page, fg=muted, font=text, anchor="w", justify="left")
        self.notice.pack(side="left")
        self.save_button = ttk.Button(bottom, text="Применить", command=self.save, style="Go.TButton")
        self.save_button.pack(side="right")

    def refresh(self, ref):
        owners, firms = self.model.owners(), self.model.firms()
        self.owners, self.firms = list(owners), list(firms)
        self.owner.configure(values=[f"{k}  {v}" for k, v in owners.items()])
        self.firm.configure(values=[f"{k}  {v}" for k, v in firms.items()])
        self.cards = {r["Ссылка"]: r for r in self.model.cards()}
        refs, owners = self.model.counts()
        self.totals.configure(text=f"Контрагентов — {refs}     Разных владельцев — {owners}")
        self.table.delete(*self.table.get_children())
        for i, (k, r) in enumerate(self.cards.items()):
            fields = (k, r["Владелец"], r["Категория"], f"{r['Фирма']}  {r['ИмяФирмы']}",
                      r["Представление"], r["Источник"], "—" if r["Лимит"] is None else r["Лимит"])
            self.table.insert("", "end", iid=k, values=fields, tags=("odd",) if i % 2 else ())
        self.show(ref)

    def pair(self):
        return self.owners[self.owner.current()], self.firms[self.firm.current()]

    def find(self, event=None):
        self.show(self.model.lookup(*self.pair()))

    def pick(self, event=None):
        selected = self.table.selection()
        if selected and selected[0] != self.ref:
            self.show(selected[0])

    def show(self, ref):
        self.ref = ref
        active = ref is not None
        self.add.configure(state="disabled" if active else "normal")
        self.save_button.configure(state="normal" if active else "disabled")
        self.use_owner.configure(state="normal" if active else "disabled")
        self.answer.configure(text=f"→  {ref}" if active else "→  не задано")
        for field in self.entries.values():
            field.configure(state="normal")
            field.delete(0, "end")
        if not active:
            self.table.selection_remove(*self.table.selection())
            self.root.rowconfigure(3, minsize=self.editor.winfo_reqheight()+10)
            self.editor.grid_remove()
            self.no_card.grid(row=3, column=0, sticky="nsew", padx=16, pady=(0, 10))
            self.notice.configure(text="При поиске изменений в базу не вносим.", fg="#445e74")
            return

        self.no_card.grid_remove()
        self.editor.grid()
        owner, firm = self.model.key(ref)
        self.owner.current(self.owners.index(owner))
        self.firm.current(self.firms.index(firm))
        self.table.selection_set(ref)
        self.table.see(ref)
        row = self.cards[ref]
        org = row["Категория"] == "Организация"
        data = self.model.fields(ref)
        self.special, value = next(iter(self.model.specific(ref).items()))
        self.headings[0].configure(text=f"Владелец   ·   {owner}")
        self.headings[1].configure(text=f"Контрагент   ·   {ref} для фирмы «{row['ИмяФирмы']}»")
        self.labels["name"].configure(text="Наименование" if org else "ФИО")
        self.labels["detail"].configure(text="Отрасль" if org else "Дата рождения")
        self.labels["special"].configure(text=self.special)
        for key, v in (("name", row["ИмяВладельца"]), ("detail", data["Отрасль" if org else "Дата рождения"][1]),
                       ("title", row["Представление"]), ("limit", row["Лимит"]), ("special", value)):
            self.entries[key].insert(0, "" if v is None else v)
        if org:
            self.labels["site"].grid()
            self.entries["site"].grid()
            self.entries["site"].insert(0, data["Сайт"][1] or "")
        else:
            self.labels["site"].grid_remove()
            self.entries["site"].grid_remove()
        self.inherit.set(row["СвоёПредставление"] is None)
        self.toggle()
        self.notice.configure(text=f"{ref} → ({owner}, {firm})      •      ({owner}, {firm}) → {ref}", fg="#006e67")

    def toggle(self):
        field = self.entries["title"]
        field.configure(state="normal")
        if self.inherit.get():
            field.delete(0, "end")
            field.insert(0, self.entries["name"].get())
            field.configure(state="readonly")

    def register(self):
        self.refresh(self.model.register(*self.pair()))

    def save(self):
        values = {k: entry.get().strip() for k, entry in self.entries.items()}
        try:
            if not self.inherit.get() and not values["title"]:
                raise ValueError("Укажите своё представление или возьмите его у владельца.")
            limit = values["limit"]
            if limit and (not limit.isdecimal() or len(limit) > 19 or int(limit) >= 2**63):
                raise ValueError("Введите целый неотрицательный лимит или оставьте поле пустым.")
            self.model.save_card(
                self.ref, name=values["name"], detail=values["detail"], site=values["site"],
                presentation=None if self.inherit.get() else values["title"],
                limit=int(limit) if limit else None, specific={self.special: values["special"] or None},
            )
        except (ValueError, sqlite3.IntegrityError) as exc:
            self.notice.configure(text=str(exc), fg="#a33318")
            return
        self.refresh(self.ref)

    def reset(self):
        self.model.close()
        self.model = Counterparties()
        self.refresh("К1")

    def close(self):
        self.model.close()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = PartyWindow(root)
    root.mainloop()
