"""Дерево, регистр и поиск правил по фактам. Python 3.10+, стандартная библиотека."""

import sys
import unittest
from collections import Counter, defaultdict
from itertools import combinations, product
from math import prod
from typing import NamedTuple


# В каждом измерении перечислены все допустимые значения. Звёздочка означает ANY.
DOMAINS = (
    ("Солнце", "Облачность", "Дождь"),
    ("Жарко", "Норма", "Холодно"),
    ("Высокая", "Норма"),
    ("Нет", "Есть"),
)
SPACE = tuple(product(*DOMAINS))

# «Игра». Порядок соответствует PlayTennis, T. Mitchell, Machine Learning, табл. 3.2.
# https://www.cs.cmu.edu/~tom/files/MachineLearningTomMitchell.pdf#page=71
# Последний столбец — наблюдавшийся результат, а не ответ дерева.
GAME = (
    ("Солнце", "Жарко", "Высокая", "Нет", "Нет"),
    ("Солнце", "Жарко", "Высокая", "Есть", "Нет"),
    ("Облачность", "Жарко", "Высокая", "Нет", "Да"),
    ("Дождь", "Норма", "Высокая", "Нет", "Да"),
    ("Дождь", "Холодно", "Норма", "Нет", "Да"),
    ("Дождь", "Холодно", "Норма", "Есть", "Нет"),
    ("Облачность", "Холодно", "Норма", "Есть", "Да"),
    ("Солнце", "Норма", "Высокая", "Нет", "Нет"),
    ("Солнце", "Холодно", "Норма", "Нет", "Да"),
    ("Дождь", "Норма", "Норма", "Нет", "Да"),
    ("Солнце", "Норма", "Норма", "Есть", "Да"),
    ("Облачность", "Норма", "Высокая", "Есть", "Да"),
    ("Облачность", "Жарко", "Норма", "Нет", "Да"),
    ("Дождь", "Норма", "Высокая", "Есть", "Нет"),
)
LEAVES = (
    (("Облачность", "*", "*", "*"), "Да"),
    (("Солнце", "*", "Высокая", "*"), "Нет"),
    (("Солнце", "*", "Норма", "*"), "Да"),
    (("Дождь", "*", "*", "Есть"), "Нет"),
    (("Дождь", "*", "*", "Нет"), "Да"),
)
REGISTER = ((("*", "*", "*", "*"), "Да"), LEAVES[1], LEAVES[3])
FIVE = {"ACE": False, "ACF": True, "ADE": False, "BCE": False, "BCF": True}


def tree(x):
    sky, _, humidity, wind = x
    if sky == "Облачность":
        return "Да"
    if sky == "Солнце":
        return "Нет" if humidity == "Высокая" else "Да"
    if sky == "Дождь":
        return "Нет" if wind == "Есть" else "Да"
    raise ValueError(sky)


def matches(pattern, point):
    return all(a == "*" or a == b for a, b in zip(pattern, point, strict=True))


def area(pattern, domain):
    return {x for x in domain if matches(pattern, x)}


def lookup(rows, domain, point):
    """Сначала включение областей. Возвращаем все максимальные строки по индексам."""
    areas = [area(p, domain) for p, _ in rows]
    candidates = [i for i, a in enumerate(areas) if point in a]
    return {i: rows[i][1] for i in candidates if not any(areas[j] < areas[i] for j in candidates)}


def two_row_fits():
    """Два постоянных корня. Ровно одна максимальная строка в каждой из восьми точек."""
    domain = ["".join(x) for x in product("AB", "CD", "EF")]
    rules = [("".join(p), y) for p in product("*AB", "*CD", "*EF") for y in (False, True)]
    for rows in combinations(rules, 2):
        predictions = {}
        for x in domain:
            result = lookup(rows, domain, x)
            if len(result) != 1:
                break
            predictions[x] = next(iter(result.values()))
        else:
            if all(predictions[x] == y for x, y in FIVE.items()):
                yield rows, predictions


def unary_rules(facts):
    """Однозначные группы по одному измерению, с числом подтверждений."""
    for i in range(len(next(iter(facts)))):
        groups = defaultdict(Counter)
        for x, y in facts.items():
            groups[x[i]][y] += 1
        for key, counts in groups.items():
            if len(counts) == 1:
                value, count = next(iter(counts.items()))
                yield i, key, value, count


class ExceptionRule(NamedTuple):
    pattern: tuple
    factor: int  # 1/q при равномерной мере на полном произведении
    covered: frozenset  # номера подходящих наблюдений, без их ответов


def exceptions():
    for pattern in product(*(("*", *d) for d in DOMAINS)):
        factor = prod(len(d) for d, v in zip(DOMAINS, pattern) if v != "*")
        if factor > 1:
            covered = frozenset(i for i, row in enumerate(GAME) if matches(pattern, row[:4]))
            yield ExceptionRule(pattern, factor, covered)


CANDIDATES = tuple(exceptions())
INDICES = frozenset(range(len(GAME)))


def fit(train, limit, support=1, prefer_general=True):
    """Фон «Да», до двух исключений «Нет». Сохраняем все равные минимумы."""
    negative = {i for i in train if GAME[i][-1] == "Нет"}
    eligible = [r for r in CANDIDATES
                if r.factor <= limit and len(r.covered & negative) >= support]
    best, models = None, []
    for count in range(3):
        for rules in combinations(eligible, count):
            predicted = set().union(*(r.covered for r in rules)) & train
            errors = len(predicted ^ negative)
            # Произведение сравнивает суммы логарифмов без округления.
            cost = prod(r.factor for r in rules) if prefer_general else 1
            score = errors, count, cost
            if best is None or score < best:
                best, models = score, []
            if score == best:
                models.append(rules)
    return best, models


def leave_one_out(limit, support=1, prefer_general=True):
    """Угаданные, ошибочные и спорные прогнозы. Нумерация фактов с единицы."""
    correct, wrong, disputed = [], [], []
    for i in sorted(INDICES):
        _, models = fit(INDICES - {i}, limit, support, prefer_general)
        predictions = {any(i in r.covered for r in rules) for rules in models}
        if len(predictions) > 1:
            disputed.append(i + 1)
        elif predictions == {GAME[i][-1] == "Нет"}:
            correct.append(i + 1)
        else:
            wrong.append(i + 1)
    return correct, wrong, disputed


class Examples(unittest.TestCase):
    def test_tree_and_register(self):
        self.assertEqual(len(SPACE), 36)
        self.assertEqual(len({r[:4] for r in GAME}), 14)
        for row in GAME:
            self.assertIn(row[:4], SPACE)
            self.assertEqual(tree(row[:4]), row[-1])
        self.assertNotIn(("Солнце", "Холодно", "Высокая", "Есть"), {r[:4] for r in GAME})
        for x in SPACE:
            self.assertEqual(sum(matches(p, x) for p, _ in LEAVES), 1)
            for rows in (LEAVES, REGISTER):
                self.assertEqual(list(lookup(rows, SPACE, x).values()), [tree(x)])
        self.assertEqual(Counter(map(tree, SPACE)), {"Да": 24, "Нет": 12})

    def test_removing_rain_exception(self):
        changed = area(("Дождь", "*", "*", "Есть"), SPACE)
        self.assertEqual(len(changed), 6)
        for x in SPACE:
            fallback = lookup(REGISTER[:2], SPACE, x)
            gap = lookup(LEAVES[:3] + LEAVES[4:], SPACE, x)
            if x in changed:
                self.assertEqual(tree(x), "Нет")
                self.assertEqual(fallback, {0: "Да"})
                self.assertEqual(gap, {})
            else:
                self.assertEqual(list(fallback.values()), [tree(x)])
                self.assertEqual(list(gap.values()), [tree(x)])

    def test_two_row_fits(self):
        fits = dict(two_row_fits())
        self.assertEqual(len(fits), 4)
        self.assertEqual(len({tuple(p.values()) for p in fits.values()}), 2)
        wide = fits[(("***", False), ("**F", True))]
        narrow = fits[(("***", False), ("*CF", True))]
        self.assertEqual({x for x in wide if wide[x] != narrow[x]}, {"ADF", "BDF"})
        self.assertTrue(wide["ADF"])
        self.assertFalse(narrow["ADF"])
        self.assertEqual(area("**F", FIVE), area("*CF", FIVE))
        self.assertEqual((len(area("**F", wide)), len(area("*CF", wide))), (4, 2))

    def test_conflict_after_generalization(self):
        domain = ["".join(x) for x in product("AB", "CD", "EF")]
        for condition, conflicts in [("*CF", set()), ("**F", {"ADF", "BDF"})]:
            rows = (("***", False), (condition, True), ("*D*", False))
            for x, y in FIVE.items():
                self.assertEqual(list(lookup(rows, domain, x).values()), [y])
            self.assertEqual({x for x in domain if len(lookup(rows, domain, x)) != 1}, conflicts)

    def test_old_example(self):
        rules = list(unary_rules(FIVE))
        self.assertCountEqual(rules, [(1, "D", False, 1), (2, "E", False, 3), (2, "F", True, 2)])
        for point, expected in {**FIVE, "ADF": True}.items():
            candidates = [(n, y) for i, key, y, n in rules if point[i] == key]
            self.assertEqual(max(candidates)[1], expected)
        weights = Counter()
        for x, y in FIVE.items():
            weights[y] += 2 ** sum(a == b for a, b in zip(x, "ADF"))
        self.assertEqual(weights, {False: 7, True: 6})

    def test_single_corrupted_fact(self):
        domain = ["".join(x) for x in product("AB", "CD", "EF")]
        original = (("***", False), ("**F", True))
        specific = original + (("ADF", False),)
        alternative = (("***", False), ("B*F", True), ("*CF", True))
        for x in domain:
            expected = x[2] == "F"
            noisy = expected and x != "ADF"
            self.assertEqual(list(lookup(original, domain, x).values()), [expected])
            self.assertEqual(list(lookup(specific, domain, x).values()), [noisy])
            self.assertEqual(set(lookup(alternative, domain, x).values()), {noisy})
        self.assertEqual(len(lookup(alternative, domain, "BCF")), 2)

    def test_learning(self):
        self.assertEqual(len(CANDIDATES), 143)
        for r in CANDIDATES:
            self.assertEqual(len(area(r.pattern, SPACE)) * r.factor, len(SPACE))
        for limit, support, errors, cv in (
            (1, 1, 5, (9, 5, 0)),
            (4, 1, 4, (3, 11, 0)),
            (6, 1, 0, (14, 0, 0)),
            (36, 1, 0, (14, 0, 0)),
            (36, 2, 0, (12, 2, 0)),
        ):
            with self.subTest(limit=limit, support=support):
                score, models = fit(INDICES, limit, support)
                self.assertEqual(score[0], errors)
                if errors == 0:
                    expected = {p for p, y in REGISTER if y == "Нет"}
                    self.assertEqual([{r.pattern for r in pair} for pair in models], [expected])
                self.assertEqual(tuple(map(len, leave_one_out(limit, support))), cv)
        self.assertEqual(leave_one_out(36, 2)[1], [6, 14])
        control = leave_one_out(36, prefer_general=False)
        self.assertEqual(tuple(map(len, control)), (10, 0, 4))
        self.assertEqual(control[2], [2, 6, 8, 14])
        _, with_ties = fit(INDICES - {5}, 36, prefer_general=False)
        self.assertEqual(len(with_ties), 4)
        self.assertEqual({r.factor for pair in with_ties for r in pair if r.pattern[0] == "Дождь"},
                         {6, 12, 18, 36})


def report():
    print("Двухстрочные регистры и прогноз для ADF")
    for rows, predicted in two_row_fits():
        print(rows, "->", predicted["ADF"])
    print("\nИгра. Последние три столбца получены с исключением по одному наблюдению.")
    print("b   s    Ошибок на 14    Верно    Ошибка    Спорно")
    for limit, support in ((1, 1), (4, 1), (6, 1), (36, 1), (36, 2)):
        score, _ = fit(INDICES, limit, support)
        hit, miss, tie = map(len, leave_one_out(limit, support))
        print(f"{limit:2}  {support}    {score[0]:12}    {hit:5}    {miss:6}    {tie:6}")
    print("Без предпочтения общих правил при b = 36 и s = 1 спорны наблюдения",
          leave_one_out(36, prefer_general=False)[2])


if __name__ == "__main__":
    if sys.argv[1:] == ["--report"]:
        report()
    else:
        unittest.main()
