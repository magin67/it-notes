"""Две роли количества в описаниях отчётов."""

import _description_paths


def main():
    from contextlib import closing
    from self_description import Model, add_orders, add_reports

    m = Model()
    with closing(m.db):
        add_orders(m, 8)
        add_reports(m)
        print(m.read("Количество", "Роль", "Доставка"))
        print(m.read("Количество", "Роль", "Комплектация"))


if __name__ == "__main__":
    main()
