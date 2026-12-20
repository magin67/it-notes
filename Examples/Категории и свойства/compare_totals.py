"""Опыт 15. Сравнение на свежих копиях одного журнала, только SQLite в памяти."""

import argparse
from contextlib import closing, ExitStack
from dataclasses import dataclass
from itertools import accumulate
import random
import sqlite3
from statistics import median
import sys
from time import perf_counter_ns

from totals import METHODS, Totals

DAYS, PER_DAY, REQUESTS = 3600, 12, 120
STEP, EDITS, RUNS = 30, 240, len(METHODS)
CASES = {"early": "Дни 1–90", "mixed": "Дни 1–3599", "recent": "Дни 3510–3599"}


@dataclass(frozen=True)
class Result:
    method: str
    updates: int
    writes: tuple
    balances: tuple
    turnovers: tuple


def workload(case, edits):
    # Отдельные генераторы для журнала, сумм исправлений, дат и запросов.
    source, amounts, dates, queries = (random.Random(i) for i in (15, 16, 17, 18))
    journal = [(t, source.randint(-90, 100)) for t in range(1, DAYS + 1) for _ in range(PER_DAY)]
    late = []
    for _ in range(edits):
        day = dates.randint(1, DAYS - 1 if case == "mixed" else 90)
        if case == "recent":
            day = DAYS - day
        late.append((day, amounts.choice((-1, 1)) * amounts.randint(1, 100)))
    points = [queries.randint(1, DAYS) for _ in range(REQUESTS)]
    ranges = [(t - 90, t) for t in (queries.randint(90, DAYS) for _ in range(REQUESTS))]
    by_day = [0] * (DAYS + 1)
    for t, x in journal + late:
        by_day[t] += x
    truth = list(accumulate(by_day))
    expected = ([truth[t] for t in points], [truth[b] - truth[a] for a, b in ranges])
    return journal, late, points, ranges, expected


def measure(template, late, points, ranges, expected):
    with closing(template.clone()) as model:
        # Каждый способ получает одну транзакцию на весь пакет, без свёртки по дню.
        before = model.db.total_changes
        t0 = perf_counter_ns()
        model.post(late)
        t1 = perf_counter_ns()
        updates = model.db.total_changes - before - len(late)
        # Подготовка запросов и прогрев до замера чтения.
        model.balance(1)
        model.turnover(1, DAYS - 1)
        t2 = perf_counter_ns()
        balances = [model.balance(t) for t in points]
        t3 = perf_counter_ns()
        turnovers = [model.turnover(a, b) for a, b in ranges]
        t4 = perf_counter_ns()
        if (balances, turnovers) != expected:
            raise AssertionError(f"Расхождение с прямым расчётом, способ «{model.method}»")
    return updates, (t1 - t0) / len(late) / 1000, (t3 - t2) / len(points) / 1000, (
        t4 - t3) / len(ranges) / 1000


def compare(case="mixed", edits=EDITS, runs=RUNS, step=STEP):
    if case not in CASES or min(edits, runs, step) < 1 or step > DAYS:
        raise ValueError("Проверьте диапазон дат, число записей, повторов и шаг итогов")
    journal, *sample = workload(case, edits)
    edges = (*range(0, DAYS, step), DAYS)
    timings = {name: [] for name in METHODS}
    with ExitStack() as stack:
        templates = {m: stack.enter_context(closing(Totals(m, edges, journal))) for m in METHODS}
        for template in templates.values():
            measure(template, *sample)  # Пробный прогон без учёта в результатах.
        for i in range(runs):
            offset = i % len(METHODS)
            for name in METHODS[offset:] + METHODS[:offset]:
                timings[name].append(measure(templates[name], *sample))
    results = []
    for name, rows in timings.items():
        updates, writes, balances, turnovers = zip(*rows)
        if len(set(updates)) != 1:
            raise AssertionError("В повторах изменилось число записей")
        results.append(Result(name, updates[0], writes, balances, turnovers))
    return results


def display(timings):
    return f"{median(timings):8.2f} [{min(timings):.2f}–{max(timings):.2f}]"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--case", choices=CASES, help="диапазон дат, по умолчанию все три опыта")
    parser.add_argument("--edits", type=int, default=EDITS, help="размер пакета запоздалых движений")
    parser.add_argument("--runs", type=int, default=RUNS, help="число измеряемых повторов")
    parser.add_argument("--step", type=int, default=STEP, help="интервал между итогами, дней")
    args = parser.parse_args()
    if args.edits < 1 or args.runs < 1 or not 1 <= args.step <= DAYS:
        parser.error(f"Нужны положительные параметры, шаг до {DAYS} дней")
    print(f"Python {sys.version.split()[0]}, SQLite {sqlite3.sqlite_version}, база в памяти")
    print(f"Дней {DAYS}, движений {DAYS * PER_DAY}, шаг {args.step}, записей {args.edits}, "
          f"запросов каждого вида {REQUESTS}, повторов {args.runs}")
    print("Мкс на операцию, медиана [минимум–максимум]. Правки итогов за весь пакет.")
    for case in ([args.case] if args.case else CASES):
        results = compare(case, args.edits, args.runs, args.step)
        print(f"\n{CASES[case]} · ответы сверены с суммами движений")
        print(f"{'Способ':22} {'Запись':25} {'На дату':25} {'За 90 дней':25} Правки")
        for r in results:
            print(f"{r.method:22} {display(r.writes):25} {display(r.balances):25} "
                  f"{display(r.turnovers):25} {r.updates:6d}")


if __name__ == "__main__":
    main()
