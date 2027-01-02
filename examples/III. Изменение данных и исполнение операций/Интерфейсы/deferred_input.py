"""Отложенный ввод и совместный выбор договора и склада."""


def missing_fields():
    """Кого спросить о недостающем значении."""
    def prepare(sources, values):
        pending = []
        for arg, source in sources.items():
            if arg in values:
                continue
            if source != "Выбор":
                raise ValueError(f"Не передан аргумент «{arg}»")
            pending.append(arg)
        if len(pending) > 1:
            raise ValueError("В опыте предусмотрен один вопрос")
        return pending[0] if pending else None

    sources = {"Договор": "Выбор", "Покупатель": "Ввод"}
    values = {"Покупатель": "Клуб"}
    assert prepare(sources, values) == "Договор"
    values["Договор"] = "Д3"
    assert prepare(sources, values) is None

    reverse = {"Договор": "Ввод", "Покупатель": "Выбор"}
    assert prepare(reverse, {"Договор": "Д3"}) == "Покупатель"

    for order in (sources, dict(reversed(sources.items()))):
        try:
            prepare(order, {})
        except ValueError as error:
            assert "Покупатель" in str(error)
        else:
            raise AssertionError("Пропущено отсутствие покупателя")


def filter_contracts():
    """Два способа отобрать договоры."""
    from itertools import product

    contracts = {
        "Д1": ("Школа", "Мебель", "RUB"),
        "Д2": ("Клуб", "Мебель", "RUB"),
        "Д3": ("Клуб", "Мебель", "RUB"),
        "Д4": ("Клуб", "Мебель", "EUR"),
        "Д5": ("Клуб", "Фабрика", "RUB"),
    }
    stores = {"Основной": "Мебель", "Запасной": "Фабрика"}
    buyers = ("Школа", "Клуб", "Секция")
    firms = ("Мебель", "Фабрика")
    currencies = ("RUB", "EUR")
    count = 0
    for mask in range(1 << len(contracts)):
        pool = {d for i, d in enumerate(contracts) if mask & (1 << i)}
        for buyer, firm, cur, store in product(buyers, firms, currencies, stores):
            direct = {d for d in pool if stores[store] == firm
                      and contracts[d] == (buyer, firm, cur)}
            owned = {d for d in pool if contracts[d][0] == buyer}
            allowed = {d for d in owned if contracts[d][1:] == (firm, cur)}
            if stores[store] != firm:
                allowed.clear()
            assert direct == allowed
            count += 1
    assert count == 768


def find_pair():
    """Поиск пары после смены организации."""
    from itertools import product

    contracts = {
        "Д2": ("Клуб", "Мебель", "RUB"),
        "Д3": ("Клуб", "Мебель", "RUB"),
        "Д4": ("Клуб", "Мебель", "EUR"),
        "Д5": ("Клуб", "Фабрика", "RUB"),
    }
    stores = {
        "Основной": "Мебель",
        "Запасной": "Фабрика",
        "Отгрузочный": "Фабрика",
    }

    def pairs(free):
        ds = contracts if "Договор" in free else ["Д2"]
        ws = stores if "Склад" in free else ["Основной"]
        return {(d, w) for d, w in product(ds, ws)
                if contracts[d] == ("Клуб", "Фабрика", "RUB")
                and stores[w] == "Фабрика"}

    assert not pairs({"Склад"})
    assert not pairs({"Договор"})
    allowed = pairs({"Договор", "Склад"})
    assert allowed == {("Д5", "Запасной"), ("Д5", "Отгрузочный")}
    assert {d for d, w in allowed} == {"Д5"}
    assert {w for d, w in allowed} == {"Запасной", "Отгрузочный"}


def all_pairs():
    """Шестнадцать вариантов разрешённых отгрузок."""
    from itertools import product

    contracts = ("Д5", "Д6")
    stores = ("Запасной", "Отгрузочный")
    universe = list(product(contracts, stores))

    def options(pairs, col, other=None):
        return {p[col] for p in pairs if other is None or p[1 - col] == other}

    initial = {("Д5", "Запасной"), ("Д6", "Отгрузочный")}
    extended = initial | {("Д5", "Отгрузочный")}
    for col in (0, 1):
        assert options(initial, col) == options(extended, col)
    assert options(initial, 1, "Д5") == {"Запасной"}
    assert options(extended, 1, "Д5") == set(stores)
    assert options(extended, 0, "Отгрузочный") == set(contracts)
    assert ("Д6", "Запасной") not in extended

    count = 0
    for mask in range(1 << len(universe)):
        pairs = {pair for i, pair in enumerate(universe) if mask & (1 << i)}
        for s in (None, *stores):
            expected = {d for d in contracts for w in stores
                        if (d, w) in pairs and s in (None, w)}
            assert options(pairs, 0, s) == expected
            count += 1
        for c in (None, *contracts):
            expected = {w for w in stores for d in contracts
                        if (d, w) in pairs and c in (None, d)}
            assert options(pairs, 1, c) == expected
            count += 1
    assert count == 96


if __name__ == "__main__":
    missing_fields()
    filter_contracts()
    find_pair()
    all_pairs()
