"""Как разделить между продажами и складом право на четыре стола."""


def main():
    from collections import Counter
    from itertools import product

    initial_quantity = 4
    sizes = range(initial_quantity + 1)
    counts = Counter()
    for sales, warehouse_limit in product(sizes, repeat=2):
        limits = set(range(sales, initial_quantity - warehouse_limit + 1))
        pairs = list(product(range(sales + 1), range(warehouse_limit + 1)))
        checked = {x for x in sizes
                   if all(p <= x and x <= initial_quantity - s for p, s in pairs)}
        assert limits == checked
        assert bool(limits) == all(p + s <= initial_quantity for p, s in pairs)
        counts[min(len(limits), 2)] += 1

    print(counts[0], counts[1], counts[2])


if __name__ == "__main__":
    main()
