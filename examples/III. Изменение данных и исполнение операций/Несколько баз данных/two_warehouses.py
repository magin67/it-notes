"""Проверка выдачи и возобновление исполнения после обрыва."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "Общие" / "МКС"))


def main():
    from collections import Counter
    from self_description import Model

    executor = {"Н2.1": "А", "Н2.2": "Б", "Н2.3": "А"}
    parts = set(executor.values())
    needs = {
        "Исполнить": {f"Готов {w}" for w in parts},
        "Проведена": {"Исполнить"} | {f"Исполнил {w}" for w in parts},
        "Выдать": {"Проведена"} | {f"Принято от {w}" for w in parts},
    }

    m = Model()
    with m.change():
        m.category("Факты исполнения")
        for name in sorted(set(needs).union(*needs.values()) | {"Выдано"}):
            m.register(name, "Факты исполнения")
        m.prop("Нужно", "Нужно", "Целые")
        m.assign("Факты исполнения", "Нужно", "Факты исполнения")
        for event, required in needs.items():
            for fact in required:
                m.put(event, "Нужно", 1, fact)

    def missing(event, known):
        rows = m.rows("SELECT ctx FROM fact WHERE x=? AND p='Нужно' AND v=1", event)
        return {name for name, in rows} - set(known)

    order = Counter({("Н2.1", 12): 2, ("Н2.2", 15): 2, ("Н2.3", 0): 4})
    def can_issue(known, cargo):
        return "Выдано" not in known and not missing("Выдать", known) and cargo == order

    assert missing("Исполнить", ["Готов А"] * 2) == {"Готов Б"}
    assert missing("Проведена", ["Исполнить", "Исполнил А"]) == {"Исполнил Б"}
    facts = ["Проведена", "Принято от А"]
    assert not can_issue(facts, order)
    facts.append("Принято от Б")
    wrong = Counter({("Н2.1", 12): 4, ("Н2.3", 0): 4})
    assert not can_issue(facts, wrong)
    assert can_issue(facts, order)
    assert not can_issue(facts + ["Выдано"], order)
    m.db.close()
    print("Проверки пройдены")

    # Проверка повтора

    def apply(w, log):
        rows = [r for r in executor if executor[r] == w]
        if "ПН2" in log:
            if Counter(log["ПН2"]) != Counter(rows):
                raise ValueError(f"Склад {w}. Журнал расходится с ПН2")
            print(w, "повторён ответ")
        else:
            log["ПН2"] = rows
            print(w, "записаны движения")
        return "Исполнил " + w

    def recover(known, journals):
        if "Исполнить" not in known or "Проведена" in known:
            return
        required = needs["Проведена"]
        for w in sorted(parts):
            if "Исполнил " + w in required - known:
                known.add(apply(w, journals[w]))
        if required <= known:
            known.add("Проведена")

    sales = {"Исполнить", "Готов А", "Готов Б"}
    logs = {"А": {"ПН2": ["Н2.1", "Н2.3"]}, "Б": {}}
    recover(sales, logs)
    recover(sales, logs)
    assert "Проведена" in sales
    rows = [r for log in logs.values() for r in log["ПН2"]]
    assert sorted(rows) == sorted(executor)

    for wrong_rows in (["Н2.1"], ["Н2.1", "Н2.1", "Н2.3"]):
        known = {"Исполнить", "Готов А", "Готов Б"}
        try:
            recover(known, {"А": {"ПН2": wrong_rows}, "Б": {}})
        except ValueError as error:
            assert "Журнал расходится" in str(error)
        else:
            raise AssertionError("Приняли неверный состав части А")
        assert "Исполнил А" not in known and "Проведена" not in known


if __name__ == "__main__":
    main()
