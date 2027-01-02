"""Как проверить совместимость описаний при обновлении поставки."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def ticket_type():
    import ticket_requirements as t

    with t.example() as m:
        print(m.read(t.U3, t.RULE, t.KIND))
        t.set_rule(m, t.U3, t.KIND, t.ACCEPT)
        for row in t.preview(m, t.PT):
            print(row.use, row.mode, row.action, row.reason)


if __name__ == "__main__":
    ticket_type()
