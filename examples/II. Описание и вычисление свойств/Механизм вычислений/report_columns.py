"""Как вывести в готовой ведомости число движений."""

import _calculation_paths


def main():
    from contextlib import closing
    from stock_report import example, repack, sell, report, MOVES, DISPLAY, REPORT

    model, _ = example()
    with closing(model.db):
        repack(model)
        sell(model)
        columns, before = report(model)
        with model.change():
            model.put(MOVES, DISPLAY, "Колонка", REPORT)
        new_columns, after = report(model)
        assert new_columns[:-1] == columns
        assert [row[:-1] for row in after] == before
        print(new_columns, after)


if __name__ == "__main__":
    main()
