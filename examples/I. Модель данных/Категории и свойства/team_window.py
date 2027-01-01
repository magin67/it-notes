"""Интерактивный опыт «Состав команды». Все изменения остаются в памяти окна."""

from datetime import date, datetime, timedelta
import tkinter as tk
from tkinter import ttk
from tkinter import font

import sys
from pathlib import Path

examples = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(path) for path in (
    examples / "I. Модель данных" / "Значения свойств",
)]

from demo_ui import configure
from team import FILTERS, SEXES, START, Team, yes_no


def display(iso):
    if not iso:
        return ""
    return date.fromisoformat(iso).strftime("%d.%m.%Y")


def parse(value):
    try:
        return datetime.strptime(value.strip(), "%d.%m.%Y").date().isoformat()
    except ValueError:
        raise ValueError("Введите существующую дату в формате ДД.ММ.ГГГГ") from None


def age_text(years, birth):
    if years is not None:
        return str(years)
    return "до рождения" if birth else "?"


class Window:
    def __init__(self, root):
        self.root = root
        root.title("Категории и свойства   ·   Состав команды")
        root.configure(background="#edf2f6")
        self.team = Team()
        self.id = "Ф1"
        self.day = START
        self.date_input = tk.StringVar(value=display(START))
        self.limit_input = tk.StringVar(value=str(self.team.limit))
        self.birth = tk.StringVar()
        self.sex = tk.StringVar()
        self.city = tk.StringVar()
        self.listed = tk.BooleanVar()
        self.design()
        self.refresh()
        root.protocol("WM_DELETE_WINDOW", self.close)

    def design(self):
        text, bold, page, muted = configure(self.root)
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(2, weight=1)

        def strip(row):
            frame = ttk.Frame(self.root, padding=(14, 10))
            frame.grid(row=row, column=0, sticky="nsew", padx=16, pady=(0, 9))
            return frame

        top = tk.Frame(self.root, bg=page)
        top.grid(row=0, column=0, sticky="ew", padx=17, pady=12)
        ttk.Label(top, text="Состав команды", style="Title.TLabel").pack(side="left")
        ttk.Button(top, text="Аналитика и счета", command=self.open_analytics).pack(side="right", padx=(9, 0))
        ttk.Button(top, text="Табличные части", command=self.open_lines).pack(side="right")
        ttk.Button(top, text="Контрагенты", command=self.open_parties).pack(side="right", padx=(12, 0))
        tk.Label(top, text=f"Начало турнира   {display(START)}",
                 bg=page, fg=muted, font=text).pack(side="right")

        controls = strip(1)
        ttk.Label(controls, text="На дату", style="Strong.TLabel").pack(side="left")
        entry = ttk.Entry(controls, textvariable=self.date_input, width=12, font=text)
        entry.pack(side="left", padx=8)
        entry.bind("<Return>", lambda e: self.calculate())
        for title, offset in [("− день", -1), ("+ день", 1)]:
            ttk.Button(controls, text=title, command=lambda n=offset: self.calculate(n)).pack(side="left", padx=2)
        ttk.Label(controls, text="Младшая группа до").pack(side="left", padx=(18, 5))
        limit = ttk.Entry(controls, textvariable=self.limit_input, width=4, font=text)
        limit.pack(side="left")
        limit.bind("<Return>", lambda e: self.calculate())
        ttk.Label(controls, text="лет").pack(side="left", padx=6)
        ttk.Button(controls, text="Рассчитать", style="Go.TButton", command=self.calculate).pack(side="left", padx=6)
        ttk.Button(controls, text="Сбросить опыт", command=self.reset).pack(side="right")

        panel = strip(2)
        panel.columnconfigure(0, weight=1)
        panel.rowconfigure(1, weight=1)
        self.heading = ttk.Label(panel, style="Strong.TLabel")
        self.heading.grid(row=0, column=0, sticky="w", pady=(0, 9))
        columns = ["Кто", "Лет", "Группа", "Город", "В заявке", "Срок до", "На день", "По сроку", "На старте"]
        self.table = ttk.Treeview(panel, columns=columns, show="headings", selectmode="browse", height=4)
        for col, sample in zip(columns, ["Ф99", "99", "Младшая", "Сарапул", "", "00.00.0000", "", "", ""]):
            width = max(font.Font(font=bold).measure(s) for s in (col, sample)) + 23
            self.table.heading(col, text=col)
            self.table.column(col, width=width, minwidth=width, anchor="center")
        self.table.tag_configure("odd", background="#f3f7fa")
        self.table.tag_configure("warning", foreground="#a33318")
        self.table.grid(row=1, column=0, sticky="nsew")
        self.table.bind("<<TreeviewSelect>>", self.select)
        self.explanation = ttk.Label(panel, style="Hint.TLabel")
        self.explanation.grid(row=2, column=0, sticky="w", pady=(8, 0))

        query = strip(3)
        ttk.Label(query, text="Подкатегория", style="Strong.TLabel").pack(side="left")
        self.filters = ttk.Combobox(query, values=list(FILTERS.values()), width=34,
                                    state="readonly", font=text)
        self.filters.current(list(FILTERS).index("junior"))
        self.filters.pack(side="left", padx=12)
        self.filters.bind("<<ComboboxSelected>>", self.subset)
        self.result = ttk.Label(query)
        self.result.pack(side="left")

        edit = strip(4)
        self.who = ttk.Label(edit, style="Strong.TLabel")
        self.who.grid(row=0, column=0, columnspan=6, sticky="w", pady=(0, 8))
        for i, caption in enumerate(["Дата рождения", "Пол по анкете", "Город проживания"]):
            ttk.Label(edit, text=caption, style="Hint.TLabel").grid(row=1, column=i, sticky="w")
        ttk.Entry(edit, textvariable=self.birth, width=15, font=text).grid(row=2, column=0, padx=(0, 12))
        ttk.Combobox(edit, values=("", *SEXES), textvariable=self.sex, state="readonly", width=13,
                     font=text).grid(row=2, column=1, padx=(0, 12))
        ttk.Entry(edit, textvariable=self.city, width=19, font=text).grid(row=2, column=2, padx=(0, 12))
        ttk.Checkbutton(edit, text="В заявке", variable=self.listed).grid(row=2, column=3, padx=(0, 12))
        ttk.Button(edit, text="Применить", style="Go.TButton", command=self.save).grid(row=2, column=4)
        edit.columnconfigure(5, weight=1)
        ttk.Button(edit, text="Переоформить сроки", command=self.issue).grid(row=2, column=5, sticky="e", padx=(10, 0))
        ttk.Label(edit, style="Hint.TLabel", text="Дата рождения и заявка меняются для всего опыта. "
                  "Город меняется с выбранной даты. Сроки для всех оформляются отдельно.").grid(
            row=3, column=0, columnspan=6, sticky="w", pady=(8, 0))
        self.notice = tk.Label(self.root, bg=page, fg=muted, anchor="w", font=text)
        self.notice.grid(row=5, column=0, sticky="ew", padx=19, pady=(0, 12))

    def message(self, text, error=False):
        self.notice.configure(text=text, fg="#a33318" if error else "#006e67")

    def refresh(self):
        self.rows = {r["id"]: r for r in self.team.report(self.day)}
        self.heading.configure(text=f"На {display(self.day)}    ·    Младшая группа до {self.team.limit} лет"
                               "    ·    Срок до указанной даты, исключая её    ·    ?  нет данных")
        for i, (key, r) in enumerate(self.rows.items()):
            age = r["years"] if r["years"] is not None else ("—" if r["birth"] else "?")
            fields = (key, age, r["band"] or "—", r["city"] or "—",
                      yes_no(r["listed"]), display(r["until_day"]) or "—",
                      yes_no(r["daily"]), yes_no(r["recorded"]), yes_no(r["fixed"]))
            tags = ("warning",) if r["violation"] else (("odd",) if i % 2 else ())
            if self.table.exists(key):
                self.table.item(key, values=fields, tags=tags)
            else:
                self.table.insert("", "end", iid=key, values=fields, tags=tags)
        self.table.selection_set(self.id)
        self.select()
        self.subset()
        bad, uncertain = self.team.members("violation", self.day)
        if bad or uncertain:
            self.message("Проверить срок. Вне младшей группы — " + (", ".join(bad) or "никого")
                         + ". Возраст неизвестен — " + (", ".join(uncertain) or "никого"), True)
        else:
            self.message("Оформленные сроки на выбранный день не нарушают условия возраста.")

    def select(self, event=None):
        if not self.table.selection():
            return
        self.id = self.table.selection()[0]
        r = self.rows[self.id]
        self.birth.set(display(r["birth"]))
        self.sex.set(r["sex"] or "")
        self.city.set(r["city"] or "")
        self.listed.set(bool(r["listed"]))
        self.who.configure(text=f"Карточка {self.id}    ·    Выберите строку, измените данные и нажмите «Применить»")
        self.explanation.configure(text=f"{self.id}     Возраст на старте — {age_text(r['start_years'], r['birth'])}"
                                   f"     /     на выбранную дату — {age_text(r['years'], r['birth'])}"
                                   f"     /     пол по анкете — {r['sex'] or '?'}")

    def subset(self, event=None):
        field = list(FILTERS)[self.filters.current()]
        members, unknown = self.team.members(field, self.day)
        self.result.configure(text=f"Входят — {', '.join(members) or 'никого'}      Неизвестно — {', '.join(unknown) or 'нет'}")

    def calculate(self, offset=0):
        try:
            d = date.fromisoformat(parse(self.date_input.get())) + timedelta(days=offset)
            if not self.limit_input.get().isdigit():
                raise ValueError("Введите целую границу от 1 до 99")
            limit = int(self.limit_input.get())
            if limit != self.team.limit:
                self.team.set_limit(limit)
        except (ValueError, OverflowError) as exc:
            self.message(str(exc), True)
            return
        self.day = d.isoformat()
        self.date_input.set(display(self.day))
        self.limit_input.set(str(limit))
        self.refresh()

    def ready(self):
        if self.date_input.get() != display(self.day) or self.limit_input.get() != str(self.team.limit):
            self.message("Сначала примените выбранную дату и границу кнопкой «Рассчитать».", True)
            return False
        return True

    def save(self):
        if not self.ready():
            return
        try:
            birth = parse(self.birth.get()) if self.birth.get().strip() else None
            self.team.edit(self.id, birth=birth, sex=self.sex.get() or None, listed=self.listed.get())
            city = self.city.get().strip() or None
            if city != self.rows[self.id]["city"]:
                self.team.move(self.id, self.day, city)
        except ValueError as exc:
            self.message(str(exc), True)
            return
        self.refresh()

    def issue(self):
        if self.ready():
            self.team.issue_terms()
            self.refresh()
            self.message("Сроки заново рассчитаны по всем заявкам на начало турнира.")

    def reset(self):
        self.team.close()
        self.team = Team()
        self.id = "Ф1"
        self.day = START
        self.date_input.set(display(START))
        self.limit_input.set(str(self.team.limit))
        self.filters.current(list(FILTERS).index("junior"))
        self.refresh()

    def open_analytics(self):
        from analytics_window import AnalyticsWindow
        if not hasattr(self, "analytics") or not self.analytics.root.winfo_exists():
            self.analytics = AnalyticsWindow(tk.Toplevel(self.root))
        self.analytics.root.deiconify()
        self.analytics.root.lift()

    def open_lines(self):
        from document_lines_window import LinesWindow
        if not hasattr(self, "lines") or not self.lines.root.winfo_exists():
            self.lines = LinesWindow(tk.Toplevel(self.root))
        self.lines.root.deiconify()
        self.lines.root.lift()

    def open_parties(self):
        from counterparties_window import PartyWindow
        if not hasattr(self, "parties") or not self.parties.root.winfo_exists():
            self.parties = PartyWindow(tk.Toplevel(self.root))
        self.parties.root.deiconify()
        self.parties.root.lift()

    def close(self):
        for window in (getattr(self, "lines", None), getattr(self, "parties", None),
                       getattr(self, "analytics", None)):
            if window and window.root.winfo_exists():
                window.close()
        self.team.close()
        self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = Window(root)
    root.update_idletasks()
    root.minsize(root.winfo_reqwidth(), root.winfo_reqheight())
    root.mainloop()
