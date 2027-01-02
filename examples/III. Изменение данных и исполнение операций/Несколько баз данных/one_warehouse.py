"""Выбор одного склада и проверка согласованности журналов двух складов."""


def choose_warehouse():
    """Проверка выбора."""
    from collections import Counter
    from itertools import product

    lines = [("Стол", 2), ("Стол", 2), ("Стул", 4)]
    need = Counter()
    for item, qty in lines:
        need[item] += qty

    def candidates(stock):
        return [w for w, balance in stock.items()
                if all(balance[t] >= q for t, q in need.items())]

    cases = Counter()
    for tables, chairs in product(range(5), repeat=2):
        stock = {"А": {"Стол": tables, "Стул": chairs},
                 "Б": {"Стол": 4 - tables, "Стул": 4 - chairs}}
        cases[tuple(candidates(stock))] += 1

    assert cases == {("А",): 1, ("Б",): 1, (): 23}
    print(cases)


def reconcile():
    """Проверка выгрузки."""
    # В каждом перемещении по одной строке. Указываем товар и количество.
    a = {1: ("М1", "Стол", 2), 2: ("М2", "Стул", 4),
         3: ("М3", "Стол", 2), 4: ("И2", "Успех", 0)}
    b = {1: ("М1", "Стол", 2), 2: ("М2", "Стул", 4),
         3: ("И1", "Отказ", 0), 4: ("М3", "Стол", 2)}

    def transfers(log, end):
        result = {}
        for i in range(1, end + 1):
            if i not in log:
                raise ValueError(f"Пропущена запись {i}")
            key, item, qty = log[i]
            if key.startswith("М"):
                if key in result:
                    raise ValueError(f"Повтор {key}")
                result[key] = (item, qty)
        return result

    def in_transit(end_a, end_b):
        sent = transfers(b, end_b)
        for key, row in transfers(a, end_a).items():
            if sent.pop(key, None) != row:
                raise ValueError(f"Нет соответствующей отправки {key}")
        return sent

    assert in_transit(2, 4) == {"М3": ("Стол", 2)}
    assert in_transit(3, 4) == {}
    try:
        in_transit(3, 3)
    except ValueError as error:
        print(error)
    else:
        raise AssertionError("Приняли несогласованные данные")


if __name__ == "__main__":
    choose_warehouse()
    reconcile()
