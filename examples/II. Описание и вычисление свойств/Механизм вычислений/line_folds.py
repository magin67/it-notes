"""Сумма и число строк по документу и товару, включая строку с нулевой суммой."""

import _calculation_paths


def main():
    from contextlib import closing
    from operator import itemgetter
    from document_lines import DocumentLines

    def fold(x, source, indicator, operation):
        seen = set()
        values = []
        for key, row in source(x):
            if key in seen:
                raise ValueError(f"Повтор ключа {key} у {x}")
            seen.add(key)
            values.append(indicator(row))
        return operation(values)

    def lines(doc):
        for row in docs.rows(doc):
            yield row["НомерСтроки"], row

    def selected(x):
        doc, product = x
        for n, row in lines(doc):
            if row["Номенклатура"] == product:
                yield n, row

    def one(row):
        return 1

    amount = itemgetter("Сумма")
    with closing(DocumentLines()) as docs:
        for doc in ("Н1", "СФ1"):
            print(doc, fold(doc, lines, amount, sum), fold(doc, lines, one, sum))
        products = ("Стол", "Стул", "Шкаф")
        for change in (False, True):
            if change:
                docs.add_line("Н1", "Шкаф", 1, 0)
            for product in products:
                x = ("Н1", product)
                print(product, fold(x, selected, amount, sum),
                      fold(x, selected, one, sum))


if __name__ == "__main__":
    main()
