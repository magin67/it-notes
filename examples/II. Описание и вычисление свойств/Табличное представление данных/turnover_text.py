"""Две оси одного результата. Итоги всегда считаем по исходным ключам."""

from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction

import _table_paths
from property_calls import OUTPUTS, VIA
from self_description import require
from turnover_model import AXES, FIRST, LAST, SUM, MONTHS

MONTH_NAMES = "Январь Февраль Март Апрель Май Июнь Июль Август Сентябрь Октябрь Ноябрь Декабрь".split()


def aggregate(op, values):
    if op == FIRST:
        return values[0]
    if op == LAST:
        return values[-1]
    if op == "Среднее":
        return sum(values, Fraction()) / len(values)
    return {SUM: sum, "Минимум": min, "Максимум": max}[op](values)


def totals(result, indexes):
    """Сначала объединяем месяцы каждого товара, затем итоги разных товаров."""
    by_item = defaultdict(list)
    for i in indexes:
        row = result.rows[i]
        by_item[row[result.item]].append(row)
    for group in by_item.values():
        group.sort(key=lambda r: r[result.month])
        if len(group) > 1 and any(res.by_month in (FIRST, LAST) for res in result.resources):
            # Например, квартал без года может объединить январь–март двух разных лет.
            def number(row):
                year, month = map(int, row[result.month].split("-"))
                return year * 12 + month
            require(number(group[-1]) - number(group[0]) + 1 == len(group),
                    "Для остатков нужны смежные месяцы. Проверьте разворот по году.")
    return tuple(aggregate(res.by_item, [
        aggregate(res.by_month, [r[res.field] for r in group])
        for group in by_item.values()
    ]) for res in result.resources)


@dataclass
class Band:
    path: tuple
    title: str
    indexes: set


def axis(m, report, axis_name, rows):
    root = m.read(report, "Корень группировок", axis_name)
    levels = []
    parent = root
    while True:
        children = m.rows("SELECT x FROM fact WHERE p='Родитель группировки' AND v=?", parent)
        if not children:
            break
        require(len(children) == 1, "В варианте поддержана одна цепочка уровней на ось")
        parent = children[0][0]
        fields = [a for a, in m.rows(
            "SELECT ctx FROM fact WHERE x=? AND p='Номер разворота' ORDER BY v", parent)]
        levels.append((fields, m.read(parent, "Расположение итога"), m.read(parent, "Свёрнута")))
        if levels[-1][2]:
            break

    def caption(a, value):
        if m.attr(a, "А.Тип") == MONTHS:
            return MONTH_NAMES[int(value[-2:]) - 1]
        if m.fits(a, OUTPUTS) and m.read(a, VIA) == "Квартал месяца":
            return ("I", "II", "III", "IV")[value - 1] + " кв."
        return str(value)

    def walk(depth, indexes, path, indent):
        fields, position, collapsed = levels[depth]
        groups = defaultdict(set)
        for i in indexes:
            groups[tuple(rows[i][a] for a in fields)].add(i)
        for key, subset in sorted(groups.items()):
            name = " · ".join(caption(a, v) for a, v in zip(fields, key))
            current = path + (name,)
            if collapsed or depth + 1 == len(levels):
                yield Band(current, indent + name, subset)
                continue
            if position == "До":
                yield Band(current + ("Итого",), indent + name, subset)
            prefix = indent + ("  " if position == "До" else name + " / ")
            yield from walk(depth + 1, subset, current, prefix)
            if position == "После":
                yield Band(current + ("Итого",), indent + name + " · итого", subset)

    indexes = set(range(len(rows)))
    bands = list(walk(0, indexes, (), "")) if levels else []
    if not levels or m.read(root, "Расположение итога") == "После":
        bands.append(Band(("Итого",), "Итого", indexes))
    return bands, [m.attr(a, "А.Имя") for fields, _, _ in levels for a in fields]


def table(m, report, result):
    vertical, names = axis(m, report, AXES[0], result.rows)
    horizontal, _ = axis(m, report, AXES[1], result.rows)
    labels = [r.label for r in result.resources]
    matrix = []
    for row in vertical:
        line = []
        for col in horizontal:
            common = row.indexes & col.indexes
            line.append([str(v) for v in totals(result, common)] if common else ["—"] * len(labels))
        matrix.append(line)

    title = " / ".join(names) or "Показатели"
    left = max(len(title), *(len(r.title) for r in vertical))
    widths = [max(len(label), *(len(cell[i]) for line in matrix for cell in line))
              for i, label in enumerate(labels)]
    width = max(sum(widths) + len(labels) - 1,
                *(len(s) for col in horizontal for s in col.path))

    def block(values):
        return " ".join(v.rjust(w) for v, w in zip(values, widths)).center(width)

    def line(name, parts):
        return " | ".join([name.ljust(left), *parts]).rstrip()

    # Один заголовок для последовательных колонок с общим путём до данного уровня.
    output = []
    for depth in range(max(len(col.path) for col in horizontal)):
        parts = []
        i = 0
        while i < len(horizontal):
            path = horizontal[i].path
            j = i + 1
            while j < len(horizontal) and horizontal[j].path[:depth+1] == path[:depth+1]:
                j += 1
            text = path[depth] if depth < len(path) else ""
            parts.append(text.center((width + 3) * (j - i) - 3))
            i = j
        output.append(line("", parts))
    output.append(line(title, [block(labels)] * len(horizontal)))
    output.append("-+-".join(["-" * left] + ["-" * width] * len(horizontal)))
    for band, values in zip(vertical, matrix):
        output.append(line(band.title, [block(cell) for cell in values]))
    return "\n".join(output)


def breakdown(db, name, details):
    rows = [("Дата", "Документ.Строка", "Товар", "Вклад", "Операция и основание")]
    docs = {}
    for day, _, ref, number, item, value in details:
        if ref not in docs:
            docs[ref] = db.document(ref).command
        doc = docs[ref]
        correction = f" к {doc.corrects}" if doc.corrects else ""
        rows.append((day, f"{ref}.{number}", item, f"{value:+d}",
                     f"{doc.operation}{correction}, {doc.basis}"))
    widths = [max(map(len, col)) for col in zip(*rows)]
    lines = [f"{name} · движения за выбранный период"]
    for i, row in enumerate(rows):
        lines.append(" | ".join(v.rjust(w) if j == 3 else v.ljust(w)
                                for j, (v, w) in enumerate(zip(row, widths))).rstrip())
        if i == 0:
            lines.append("-+-".join("-" * w for w in widths))
    lines.append(f"Сумма вкладов   {sum(r[-1] for r in details)}")
    return "\n".join(lines)
