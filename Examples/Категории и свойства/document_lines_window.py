"""Окно опыта с табличной частью. Запускается отдельно или из окна с составом команды."""

import sqlite3
import tkinter as tk
from tkinter import font, simpledialog, ttk

from demo_ui import configure
from document_lines import DocumentLines, MergeConflict, TYPES

PLACE = "Грузовое место"


class NewLine(simpledialog.Dialog):
    def body(self, frame):
        self.items = []
        for i, (name, value) in enumerate([("Номенклатура", ""), ("Количество", "1"), ("Цена, руб.", "100")]):
            ttk.Label(frame, text=name).grid(row=i, column=0, sticky="w", padx=8)
            entry = ttk.Entry(frame, width=26)
            entry.grid(row=i, column=1, padx=8, pady=4)
            entry.insert(0, value)
            self.items.append(entry)
        self.note = ttk.Label(frame, foreground="#a33318")
        self.note.grid(row=3, column=0, columnspan=2)
        return self.items[0]

    def buttonbox(self):
        bar = ttk.Frame(self)
        ttk.Button(bar, text="Добавить", command=self.ok, style="Go.TButton").pack(side="left", padx=5)
        ttk.Button(bar, text="Отмена", command=self.cancel).pack(side="left")
        bar.pack(pady=8)
        self.bind("<Return>", self.ok)
        self.bind("<Escape>", self.cancel)

    def validate(self):
        product, qty, price = (w.get().strip() for w in self.items)
        if not product or len(product) > 40:
            error = "Укажите товар, до 40 знаков."
        elif not qty.isdecimal() or len(qty) > 7 or not 1 <= int(qty) <= 1_000_000:
            error = "Количество — от 1 до 1 000 000."
        elif not price.isdecimal() or len(price) > 10 or int(price) > 1_000_000_000:
            error = "Цена — от 0 до 1 000 000 000 руб."
        else:
            self.result = (product, int(qty), int(price))
            return True
        self.note.configure(text=error)
        return False


class LinesWindow:
    def __init__(self, root):
        self.root = root
        root.title("Категории и свойства   ·   Табличные части")
        self.model = DocumentLines()
        self.docs = list(self.model.documents())
        self.service = tk.BooleanVar(master=root)
        self.design()
        self.refresh()
        self.message("Начните с «Добавить атрибут». Колонка появится в обоих документах.")
        root.protocol("WM_DELETE_WINDOW", self.close)
        root.update_idletasks()
        root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())
        root.geometry(f"{max(928, root.winfo_reqwidth())}x{root.winfo_reqheight()+24}")

    def design(self):
        text, bold, page, muted = configure(self.root)
        self.measure = font.Font(font=bold).measure
        self.root.configure(bg=page)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(1, weight=1)

        def strip(row):
            frame = ttk.Frame(self.root, padding=(14, 11))
            frame.grid(row=row, column=0, sticky="nsew", padx=16, pady=(0, 9))
            return frame

        top = tk.Frame(self.root, bg=page)
        top.grid(row=0, column=0, sticky="ew", padx=17, pady=12)
        ttk.Label(top, text="Табличные части", style="Title.TLabel").pack(side="left")
        ttk.Button(top, text="Сбросить опыт", command=self.reset).pack(side="right")
        tk.Label(top, text="Изменения только в памяти", bg=page, fg=muted,
                 font=text).pack(side="right", padx=12)

        main = strip(1)
        main.columnconfigure(0, weight=1)
        main.rowconfigure(1, weight=1)
        bar = ttk.Frame(main)
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.document = ttk.Combobox(bar, state="readonly", width=22, font=text,
                                     values=("Н1   ·   Накладная", "СФ1   ·   Счёт-фактура"))
        self.document.current(0)
        self.document.pack(side="left", padx=(0, 16))
        self.document.bind("<<ComboboxSelected>>", lambda e: self.refresh())
        ttk.Label(bar, text="Товары   /   Тип значения «Товарная позиция»",
                  style="Strong.TLabel").pack(side="left")
        self.projection = ttk.Checkbutton(bar, text="Служебная проекция", variable=self.service,
                                          command=lambda: self.refresh(self.index()))
        self.projection.pack(side="right")
        self.table = ttk.Treeview(main, show="headings", selectmode="browse", height=4)
        self.table.grid(row=1, column=0, sticky="nsew")
        self.table.tag_configure("odd", background="#f3f7fa")
        for axis, side, row, col in [("x", "horizontal", 2, 0), ("y", "vertical", 1, 1)]:
            scroll = ttk.Scrollbar(main, orient=side, command=getattr(self.table, axis+"view"))
            scroll.grid(row=row, column=col, sticky="ew" if axis == "x" else "ns")
            self.table.configure(**{axis+"scrollcommand": scroll.set})
        self.table.bind("<<TreeviewSelect>>", lambda e: self.pick())
        self.table.bind("<Double-1>", self.choose_column)
        stats = ttk.Frame(main)
        stats.grid(row=3, column=0, sticky="ew", pady=(7, 0))
        self.totals = ttk.Label(stats, style="Strong.TLabel")
        self.totals.pack(side="left")
        ttk.Button(stats, text="+ Строка", command=self.add_line).pack(side="right")
        self.schema = ttk.Label(stats, style="Hint.TLabel")
        self.schema.pack(side="right", padx=14)

        edit = strip(2)
        edit.columnconfigure(5, weight=1)
        self.line = ttk.Label(edit, style="Strong.TLabel")
        self.line.grid(row=0, column=0, columnspan=7, sticky="w", pady=(0, 7))
        for i, label in enumerate(["Количество", "Атрибут", "Значение"]):
            ttk.Label(edit, text=label).grid(row=1, column=2*i, padx=(0, 7))
        self.quantity = ttk.Entry(edit, width=9, font=text)
        self.field = ttk.Combobox(edit, state="readonly", width=22, font=text)
        self.field.bind("<<ComboboxSelected>>", lambda e: self.read_extra())
        self.value = ttk.Entry(edit, font=text, width=20)
        for i, w in enumerate([self.quantity, self.field, self.value]):
            w.grid(row=1, column=2*i+1, sticky="ew", padx=(0, 14))
        self.apply = ttk.Button(edit, text="Применить", command=self.save, style="Go.TButton")
        self.apply.grid(row=1, column=6)
        for w in (self.quantity, self.value):
            w.bind("<Return>", lambda e: self.save())

        ext = strip(3)
        ext.columnconfigure(1, weight=1)
        ttk.Label(ext, text="Новый атрибут", style="Strong.TLabel").grid(row=0, column=0)
        self.name = ttk.Entry(ext, width=22, font=text)
        self.name.grid(row=0, column=1, sticky="ew", padx=10)
        self.name.insert(0, PLACE)
        self.kind = ttk.Combobox(ext, state="readonly", width=13, font=text, values=list(TYPES))
        self.kind.current(0)
        self.kind.grid(row=0, column=2)
        self.add = ttk.Button(ext, text="Добавить атрибут", command=self.add_attribute)
        self.add.grid(row=0, column=3, padx=10)
        self.fill = ttk.Button(ext, text="Заполнить 12 и 15", command=self.fill_places)
        self.fill.grid(row=0, column=4)
        ttk.Label(ext, text="Поля расширения можно оставлять пустыми. Ключ регистра при добавлении не меняется.",
                  style="Hint.TLabel").grid(row=1, column=0, columnspan=5, sticky="w", pady=(7, 0))

        bottom = strip(4)
        bottom.columnconfigure(0, weight=1)
        self.key = ttk.Label(bottom, style="Strong.TLabel")
        self.key.grid(row=0, column=0, sticky="w")
        self.effect = ttk.Label(bottom, style="Hint.TLabel")
        self.effect.grid(row=1, column=0, sticky="w", pady=(5, 0))
        self.upgrade = ttk.Button(bottom, text="Перейти к версии 2", style="Go.TButton", command=self.migrate)
        self.upgrade.grid(row=0, column=1, rowspan=2)
        report = tk.Frame(self.root, bg=page)
        report.grid(row=5, column=0, sticky="ew", padx=19, pady=(0, 10))
        report.columnconfigure(0, weight=1)
        self.notice = tk.Text(report, width=1, height=3, wrap="word", font=text, bg=page,
                              borderwidth=0, highlightthickness=0, state="disabled")
        self.notice.grid(row=0, column=0, sticky="ew")
        scroll = ttk.Scrollbar(report, command=self.notice.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.notice.configure(yscrollcommand=scroll.set)

    def message(self, text, error=False):
        self.notice.configure(state="normal", fg="#a33318" if error else "#006e67")
        self.notice.delete("1.0", "end")
        self.notice.insert("1.0", text)
        self.notice.yview_moveto(0)
        self.notice.configure(state="disabled")

    def index(self):
        selected = self.table.selection()
        return int(selected[0]) if selected else 0

    def choose_column(self, event):
        col = self.table.identify_column(event.x)
        if col and self.table.identify_region(event.x, event.y) == "cell":
            field = self.columns[int(col[1:])-1]
            if field in self.attrs:
                self.field.set(field)
                self.read_extra()
                self.value.focus_set()
                self.value.selection_range(0, "end")

    def refresh(self, index=0, field=None):
        self.owner = self.docs[self.document.current()]
        self.attrs = self.model.attributes()
        self.keys = self.model.key()
        v1 = self.model.version == 1
        self.rows = self.model.rows(self.owner, service=self.service.get())
        self.columns = self.rows[0].keys()[1:]
        self.table.delete(*self.table.get_children())
        self.table.configure(columns=self.columns)
        for name in self.columns:
            label = {"НомерСтроки": "№", "Цена": "Цена, руб.", "Сумма": "Сумма, руб."}.get(name, name)
            width = max(self.measure(label)+28, {"НомерСтроки": 52, "Номенклатура": 186}.get(name, 104))
            self.table.heading(name, text=label)
            self.table.column(name, anchor="w" if name == "Номенклатура" else "center",
                              width=width, minwidth=width, stretch=True)
        for i, row in enumerate(self.rows):
            self.table.insert("", "end", iid=str(i), tags=("odd",) if i % 2 else (),
                              values=["—" if row[n] is None else row[n] for n in self.columns])
        self.table.selection_set(str(index))
        self.table.see(str(index))
        self.totals.configure(text=f"Строк — {len(self.rows)}      Итого — {sum(r['Сумма'] for r in self.rows)} руб.")
        self.schema.configure(text=f"Добавлено колонок в SQLite — {len(self.attrs)}")
        choices = [] if self.service.get() else list(self.attrs)
        selected = field or self.field.get()
        self.field.configure(values=choices, state="readonly" if choices else "disabled")
        self.field.set(selected if selected in choices else (choices[0] if choices else ""))
        self.key.configure(text=f"Версия {self.model.version}    ·    Детерминант — " +
                           ", ".join(self.keys).replace("НомерСтроки", "Номер строки"))
        self.effect.configure(text="В обоих документах строки с одинаковыми товаром и ценой объединятся."
                              if v1 else "Строки сгруппированы внутри каждого документа. Для повтора сбросьте опыт.")
        self.upgrade.configure(state="normal" if v1 else "disabled")
        self.fill.configure(state="normal" if v1 and self.attrs.get(PLACE) == "Целое число" else "disabled")
        self.pick()
        self.message("Служебная проекция скрывает дополнительные поля. Измените количество и проверьте полную запись."
                     if self.service.get() else "Перед переходом на другую строку нажмите «Применить».")

    @staticmethod
    def put(entry, value):
        entry.delete(0, "end")
        if value is not None:
            entry.insert(0, value)

    def pick(self):
        row = self.rows[self.index()]
        self.put(self.quantity, row["Количество"])
        title = f"Строка № {row['НомерСтроки']}" if "НомерСтроки" in row.keys() else self.owner
        self.line.configure(text=f"{title}    ·    {row['Номенклатура']} по {row['Цена']} руб.")
        self.read_extra()

    def read_extra(self):
        name = self.field.get()
        self.value.configure(state="normal")
        self.put(self.value, self.rows[self.index()][name] if name else None)
        if not name:
            self.value.configure(state="disabled")

    def save(self):
        index = self.index()
        row = self.rows[index]
        key = tuple(row[name] for name in self.keys)
        name = self.field.get()
        changes = {}
        if name and self.value.get() != ("" if row[name] is None else str(row[name])):
            changes[name] = self.value.get()
        try:
            qty = parse_quantity(self.quantity.get())
            self.model.edit(key, quantity=qty, extra=changes)
        except (ValueError, sqlite3.IntegrityError) as e:
            self.message(str(e), True)
            return
        self.refresh(index)
        self.message("Количество записано. Проверьте пользовательские поля, отключив проекцию."
                     if self.service.get() else "Изменения строки сохранены в памяти.")

    def add_attribute(self):
        try:
            field = self.model.add_attribute(self.name.get(), self.kind.get())
        except (ValueError, sqlite3.Error) as e:
            self.message(str(e), True)
            return
        self.put(self.name, "")
        self.kind.set("Строка")
        self.service.set(False)
        self.refresh(self.index(), field)
        self.table.xview_moveto(1)
        self.message(f"Добавлена колонка «{field}» в обоих документах. " +
                     ("Для примера нажмите «Заполнить 12 и 15»." if field == PLACE else "Введите значение для строки."))

    def fill_places(self):
        try:
            self.model.fill_example()
        except ValueError as e:
            self.message(str(e), True)
            return
        self.document.current(0)
        self.service.set(False)
        self.refresh(field=PLACE)
        self.message("В Н1 первая строка получила место 12, вторая — 15. Попробуйте перейти к версии 2.")

    def add_line(self):
        dialog = NewLine(self.root, title=f"Добавить строку в {self.owner}")
        if dialog.result:
            try:
                self.model.add_line(self.owner, *dialog.result)
            except sqlite3.IntegrityError:
                self.message("Для этого товара и цены уже есть строка. Измените её количество.", True)
                return
            product, _, price = dialog.result
            index = len(self.rows) if self.model.version == 1 else next(
                i for i, r in enumerate(self.model.rows(self.owner))
                if (r["Номенклатура"], r["Цена"]) == (product, price))
            self.refresh(index)
            self.message("Строка добавлена. Новые поля пока пусты.")

    def migrate(self):
        try:
            self.model.upgrade()
        except MergeConflict as e:
            count = len(e.conflicts)
            self.message(f"Перенос отменён. Коллизий — {count}. Исходные данные сохранены.\n{e}", True)
            return
        except sqlite3.IntegrityError:
            self.message("Итоговое количество выходит за допустимые пределы. Перенос отменён.", True)
            return
        self.refresh()
        self.message("Версия 2. Суммы сохранены. Сравните документы и значения дополнительных колонок.")

    def reset(self):
        self.model.close()
        self.model = DocumentLines()
        self.document.current(0)
        self.service.set(False)
        self.kind.current(0)
        self.put(self.name, PLACE)
        self.refresh()
        self.message("Восстановлены исходные документы без пользовательских колонок.")

    def close(self):
        self.model.close()
        self.root.destroy()


def parse_quantity(text):
    text = text.strip()
    if not text.isdecimal() or len(text) > 7:
        raise ValueError("Введите целое положительное количество.")
    return int(text)


if __name__ == "__main__":
    root = tk.Tk()
    app = LinesWindow(root)
    root.mainloop()
