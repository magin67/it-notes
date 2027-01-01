"""Общее оформление учебных окон."""

from tkinter import font, ttk


def configure(root):
    style = ttk.Style()
    style.theme_use("clam")
    ink, accent, page, muted = "#172f49", "#006e67", "#edf2f6", "#445e74"
    family = font.nametofont("TkDefaultFont").actual("family")
    text = (family, 10)
    bold = (family, 10, "bold")
    line = font.Font(font=text).metrics("linespace")
    style.configure(".", font=text, background="white", foreground=ink)
    style.configure("TButton", padding=(9, 6), borderwidth=0, background="#e5edf3")
    style.map("TButton", background=[("active", "#cfdde8")])
    style.configure("Go.TButton", font=bold, background=accent, foreground="white")
    style.map("Go.TButton", background=[("active", "#00564e")])
    style.configure("Title.TLabel", font=(family, 17, "bold"), background=page)
    style.configure("Strong.TLabel", font=bold)
    style.configure("Hint.TLabel", foreground=muted)
    style.configure("Treeview", rowheight=line+15, background="white", fieldbackground="white",
                    borderwidth=0, font=text)
    style.configure("Treeview.Heading", foreground=ink, background="#dce8f0", font=bold,
                    padding=(3, 8), relief="flat")
    style.map("Treeview", background=[("selected", "#c8ebe5")], foreground=[("selected", ink)])
    style.configure("TEntry", padding=5)
    style.configure("TCombobox", padding=4)
    root.option_add("*TCombobox*Listbox.font", text)
    return text, bold, page, muted
