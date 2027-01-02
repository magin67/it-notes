"""Создать учебные окна Tkinter без показа и проверить состав вкладок."""

from argparse import ArgumentParser
from pathlib import Path
import sys
import tkinter as tk


DATA = Path(__file__).resolve().parent / "I. Модель данных"
sys.path[:0] = [str(DATA / name) for name in ("Категории и свойства", "Значения свойств")]


def window(create, tabs=None):
    root = tk.Tk()
    root.withdraw()
    app = create(root)
    try:
        root.update_idletasks()
        if tabs:
            actual = [app.book.tab(tab, "text").strip() for tab in app.book.tabs()]
            assert actual == tabs, actual
            for tab in app.book.tabs():
                app.book.select(tab)
                root.update_idletasks()
    finally:
        app.close()


if __name__ == "__main__":
    parser = ArgumentParser()
    parser.add_argument("series", choices=("1", "4"))
    if parser.parse_args().series == "1":
        from team_window import Window
        from counterparties_window import PartyWindow
        from document_lines_window import LinesWindow
        for create in (Window, PartyWindow, LinesWindow):
            window(create)
    else:
        from analytics_window import AnalyticsWindow
        window(AnalyticsWindow, ["Состав аналитики", "Счета и позиции", "Универсум",
                                 "Классификация", "Время", "Перенос", "Итоги", "Запросы"])
