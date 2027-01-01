"""Одна таблица накладной, разные настройки. Python 3.10+, все данные в памяти.

Без параметров выполняются проверки. Ключ --window открывает окно Tkinter.
В одной форме за раз разрешаем ввод в одной колонке. Работаем с версией 1
накладной из опыта 8. Цены и суммы в ней целые, в рублях.
"""

import argparse
from contextlib import closing
from pathlib import Path
import sys

examples = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(path) for path in (
    examples / "Общие" / "МКС",
    examples / "I. Модель данных" / "Категории и свойства",
    examples / "III. Изменение данных и исполнение операций" / "Поддержка инвариантов",
)]
from document_lines import DocumentLines, PLACE
from edit_history import Row, edit, NoPlan
from self_description import Model, require


# Данные для заполнения трёх свойств. Порядок колонок, итог, способ ввода.
BASE = ("НомерСтроки", "Номенклатура", "Количество", "Цена", "Сумма")
FORMS = {
    "Просмотр": (BASE, "Сумма", {}),
    "По количеству": (BASE, "Сумма", {"Количество": "Ввести количество"}),
    "По сумме": (BASE, "Сумма", {"Сумма": "Сохранить цену"}),
    "Упаковка": (("НомерСтроки", "Номенклатура", PLACE, "Количество"),
                 "Количество", {PLACE: "Ввести место"}),
}


def integer(text):
    try:
        return int(text)
    except ValueError:
        raise ValueError("Введите целое число.") from None


def quantity(row, text):
    return {"quantity": integer(text)}


def package(row, text):
    return {"extra": {PLACE: text}}


def keep_price(row, text):
    # Методы из опыта с ручным вводом получают суммы в копейках.
    before = Row(row["Цена"] * 100, row["Количество"], row["Сумма"] * 100)
    after = edit(before, "S", integer(text) * 100, pinned=("P",))
    return {"quantity": after.Q}


# Программы, которые уже должен уметь вызывать исполнитель.
METHODS = {
    "Ввести количество": ("Количество", quantity),
    "Ввести место": (PLACE, package),
    "Сохранить цену": ("Сумма", keep_price),
}


def describe(m):
    with m.change():
        for c in ("Формы", "Колонки", "Способы ввода"):
            m.category(c)
        for field in (*BASE, PLACE):
            m.register(field, "Колонки")
        for method in METHODS:
            m.register(method, "Способы ввода")
        for prop, kind in (("Порядок", "Целые"), ("Ввод", "Способы ввода")):
            m.prop(prop, prop, kind)
            m.assign("Колонки", prop, "Формы")
        m.prop("Итог", "Итог", "Колонки")
        m.assign("Формы", "Итог")
        for form, (fields, total, inputs) in FORMS.items():
            m.register(form, "Формы")
            m.put(form, "Итог", total)
            for n, field in enumerate(fields, 1):
                m.put(field, "Порядок", n, form)
            for field, method in inputs.items():
                m.put(field, "Ввод", method, form)


def prepare(m, form):
    columns, handlers = {}, {}
    for field, in m.rows("SELECT x FROM member WHERE c='Колонки'"):
        n = m.read(field, "Порядок", form)
        method = m.read(field, "Ввод", form)
        if n is not None:
            require(n > 0 and n not in columns, "Неверный порядок колонок")
            columns[n] = field
        if method is not None:
            source, handler = METHODS[method]
            require(n is not None and source == field, "Неверная привязка ввода")
            handlers[field] = handler
    total = m.read(form, "Итог")
    require(total in columns.values() and total in ("Количество", "Сумма"),
            "Нужна видимая колонка для итога")
    require(len(handlers) <= 1, "В этом опыте редактируется одна колонка")
    return tuple(columns[n] for n in sorted(columns)), total, handlers


def documents(d):
    d.add_attribute(PLACE, "Целое число")
    d.fill_example()
    with d.db:
        d.db.execute("INSERT INTO Документы VALUES ('Н0', 'Накладные')")
    d.add_line("Н0", "Стул", 2, 100)


def apply_input(d, layout, key, field, text):
    handler = layout[2].get(field)
    require(handler is not None, "Поле доступно только для чтения")
    row, = d.rows(*key)
    changes = handler(row, text)
    d.edit(key, **changes)


def check(m, d):
    preview = prepare(m, "Просмотр")
    by_qty = prepare(m, "По количеству")
    by_sum = prepare(m, "По сумме")
    packing = prepare(m, "Упаковка")
    assert preview[0] == by_qty[0] == by_sum[0] == BASE
    assert packing[0] == ("НомерСтроки", "Номенклатура", PLACE, "Количество")
    assert packing[1] == "Количество" and by_sum[1] == "Сумма"

    def totals():
        return tuple(sum(r[form[1]] for r in d.rows("Н1")) for form in (by_sum, packing))

    def refused(layout, field, text, error):
        old = [tuple(row) for row in d.rows("Н0")]
        try:
            apply_input(d, layout, ("Н0", 1), field, text)
        except error as exc:
            print("Отказ.", exc)
        else:
            raise AssertionError("Ожидался отказ")
        assert old == [tuple(row) for row in d.rows("Н0")]

    refused(preview, "Количество", "3", ValueError)
    refused(by_qty, "Количество", "0", ValueError)
    refused(by_sum, "Сумма", "250", NoPlan)
    for layout, field, value in ((by_qty, "Количество", "3"), (by_sum, "Сумма", "300")):
        d.edit(("Н0", 1), quantity=2)
        apply_input(d, layout, ("Н0", 1), field, value)
        row, = d.rows("Н0")
        assert (row["Количество"], row["Цена"], row["Сумма"]) == (3, 100, 300)
        print("Н0.", field, value, "→ 3 × 100 = 300")
    assert totals() == (520, 8)
    apply_input(d, by_qty, ("Н1", 2), "Количество", "3")
    assert totals() == (620, 9)
    assert [(r["Количество"], r[PLACE]) for r in d.rows("Н1")] == [(2, 12), (3, 15), (4, None)]
    apply_input(d, packing, ("Н1", 2), PLACE, "16")
    assert [r[PLACE] for r in d.rows("Н1")] == [12, 16, None] and totals() == (620, 9)
    print("Н1. После правки второй строки 620 руб., 9 шт. Места столов 12 и 16.")
    other = edit(Row(10000, 2, 20000), "S", 30000, pinned=("Q",))
    assert (other.P, other.Q) == (15000, 2)
    print("Если закрепить количество, нужна цена 150 руб. Команды записи цены нет.")


def window(m, d, test=False):
    import tkinter as tk
    from tkinter import ttk

    root = tk.Tk()
    if test:
        root.withdraw()
    root.title("Накладная · Настройка формы")
    panel = ttk.Frame(root, padding=18)
    panel.pack(fill="both", expand=True)
    head = ttk.Frame(panel)
    head.pack(fill="x")
    ttk.Label(head, text="Накладная").pack(side="left")
    owner = ttk.Combobox(head, width=6, state="readonly", values=("Н0", "Н1"))
    owner.set("Н0")
    owner.pack(side="left", padx=(8, 22))
    ttk.Label(head, text="Форма").pack(side="left")
    forms = [f for f, in m.rows("SELECT x FROM member WHERE c='Формы' ORDER BY x")]
    form = ttk.Combobox(head, width=21, state="readonly", values=forms)
    form.set("По количеству")
    form.pack(side="left", padx=8)
    tree = ttk.Treeview(panel, show="headings", height=4, selectmode="browse")
    tree.pack(fill="both", expand=True, pady=(14, 8))
    footer = ttk.Label(panel, anchor="e")
    footer.pack(fill="x")
    bar = ttk.Frame(panel)
    bar.pack(fill="x", pady=12)
    label = ttk.Label(bar)
    label.pack(side="left")
    entry = ttk.Entry(bar, width=16)
    entry.pack(side="left", padx=8)
    message = ttk.Label(panel, wraplength=550)
    message.pack(fill="x")
    ttk.Label(panel, text="Изменения хранятся только до закрытия окна.",
              foreground="#566578").pack(anchor="w", pady=(12, 0))

    def select(event=None):
        if not tree.selection():
            return
        handlers = prepare(m, form.get())[2]
        entry.configure(state="normal")
        entry.delete(0, "end")
        if handlers:
            field, = handlers
            label.configure(text=field)
            entry.insert(0, tree.set(tree.selection()[0], field))
            button.configure(state="normal")
        else:
            label.configure(text="Только чтение")
            entry.configure(state="disabled")
            button.configure(state="disabled")

    titles = {"НомерСтроки": "№", "Цена": "Цена, руб.", "Сумма": "Сумма, руб."}

    def draw(event=None, selected="1"):
        fields, total, _ = prepare(m, form.get())
        tree.delete(*tree.get_children())
        tree.configure(columns=fields)
        for field in fields:
            tree.heading(field, text=titles.get(field, field))
            tree.column(field, width=165 if field in ("Номенклатура", PLACE) else 115,
                        anchor="w" if field == "Номенклатура" else "center")
        rows = d.rows(owner.get())
        for row in rows:
            tree.insert("", "end", iid=str(row["НомерСтроки"]),
                        values=tuple("" if row[f] is None else row[f] for f in fields))
        unit = "руб." if total == "Сумма" else "шт."
        footer.configure(text=f"Итого   {sum(r[total] for r in rows)} {unit}")
        tree.selection_set(selected)
        select()
        message.configure(text="", foreground="#234664")

    def submit(event=None):
        if not tree.selection() or button.instate(["disabled"]):
            return
        number = tree.selection()[0]
        layout = prepare(m, form.get())
        field, = layout[2]
        try:
            apply_input(d, layout, (owner.get(), int(number)), field, entry.get())
        except NoPlan:
            message.configure(text="При этой цене не получается целое число штук. "
                                   "Строка не изменена.", foreground="#a42925")
            return
        except ValueError as exc:
            message.configure(text=str(exc), foreground="#a42925")
            return
        draw(selected=number)
        message.configure(text=f"Строка {number} сохранена.")

    button = ttk.Button(bar, text="Применить", command=submit)
    button.pack(side="left")
    entry.bind("<Return>", submit)
    tree.bind("<<TreeviewSelect>>", select)
    for box in (form, owner):
        box.bind("<<ComboboxSelected>>", draw)
    draw()
    if test:
        try:
            entry.delete(0, "end")
            entry.insert(0, "3")
            button.invoke()
            assert tree.set("1", "Сумма") == "300"
            assert footer.cget("text").endswith("300 руб.")
            form.set("По сумме")
            draw()
            entry.delete(0, "end")
            entry.insert(0, "250")
            button.invoke()
            assert tree.set("1", "Сумма") == "300" and "не изменена" in message.cget("text")
            entry.delete(0, "end")
            entry.insert(0, "400")
            button.invoke()
            assert tree.set("1", "Количество") == "4"
            form.set("Просмотр")
            draw()
            assert button.instate(["disabled"])
            owner.set("Н1")
            form.set("Упаковка")
            draw(selected="2")
            assert entry.get() == "15" and "Цена" not in tree["columns"]
            assert footer.cget("text").endswith("8 шт.")
            entry.delete(0, "end")
            entry.insert(0, "16")
            button.invoke()
            assert tree.set("2", PLACE) == "16" and tree.set("1", PLACE) == "12"
            print("Проверены четыре формы в Tkinter.")
        finally:
            root.destroy()
    else:
        root.mainloop()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Одна накладная, четыре формы")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--window", action="store_true", help="открыть учебную форму")
    mode.add_argument("--check-window", action="store_true", help="проверить окно без показа")
    args = parser.parse_args()
    model = Model()
    with closing(model.db), closing(DocumentLines()) as doc:
        describe(model)
        documents(doc)
        if args.window or args.check_window:
            window(model, doc, test=args.check_window)
        else:
            check(model, doc)
