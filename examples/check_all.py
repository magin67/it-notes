"""Запуск учебных программ в отдельных процессах из любой папки."""

from argparse import ArgumentParser
from pathlib import Path
import os
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parent
FORM = "Накладная из описаний МКС"
# Указываем точки входа явно. В папках также есть окна и команды записи в базу.
SERIES = {
    1: ("I. Модель данных/Категории и свойства", """
        check_properties.py contract_filters.py counterparties.py document_lines.py
        team.py
    """),
    2: ("I. Модель данных/Регистры правил", """
        check_rules.py rules_from_facts.py
    """),
    3: ("I. Модель данных/Замкнутые системы учёта", """
        check_availability.py check_postings.py
    """),
    4: ("I. Модель данных/Значения свойств", """
        analytics.py check_analytics.py check_classification.py check_queries.py
        check_temporal.py check_totals.py check_transfer.py check_universe.py
        classification.py compare_analytics.py empty_values.py positions.py
        property_queries.py temporal.py totals.py transfer.py universe.py
    """),
    5: ("II. Описание и вычисление свойств/Описания данных", """
        cell_keys.py check_order_filters.py check_projections.py check_property_calls.py
        check_self_description.py check_stock_units.py check_storage.py
        check_stratification.py quantity_roles.py
    """),
    6: ("II. Описание и вычисление свойств/Механизм вычислений", """
        component_graph.py component_paths.py component_rules.py line_folds.py
        method_selection.py movement_folds.py period_folds.py posting_cases.py
        report_columns.py verify_stock_report.py
    """),
    7: ("II. Описание и вычисление свойств/Табличное представление данных", """
        check_calculation_plan.py check_fold_response.py check_journal.py check_query.py
        check_retroactive.py check_saved_totals.py check_table_views.py
        check_total_order.py check_turnover.py check_variables.py
    """),
    8: ("III. Изменение данных и исполнение операций/Поддержка инвариантов", """
        action_plans.py edit_history.py
    """),
    9: ("III. Изменение данных и исполнение операций/Интерфейсы", """
        deferred_input.py edit_policy.py invoice_form.py third_table.cjs
    """),
    10: ("III. Изменение данных и исполнение операций/Клиент и серверы", """
        claim_job.py movement_filter.py post_invoice.cjs posting_inputs.py
        price_history.py request_batch.py retry_posting.py transaction_scope.py
    """),
    11: ("III. Изменение данных и исполнение операций/Несколько баз данных", """
        one_warehouse.py sales_warehouse.py stock_rights.py two_warehouses.py
    """),
    12: ("IV. Разработка и развитие прикладных систем/Модульные решения", """
        camp_lunch.py check_camp_lunch.py check_command_plans.py check_kitchen_orders.py
        check_lunch.py check_medicine_history.py check_module_boundary.py
        check_module_delivery.py check_module_update.py check_shared_people.py
        check_split_name.py check_squads.py command_plans.py consumer_dependencies.py
        kitchen_orders.py lunch.py medicine_history.py module_boundary.py
        module_delivery.py module_update.py shared_people.py split_name.py squads.py
        ticket_labels.py ticket_requirements.py Опыты/delivery_cases.py
        Опыты/kitchen_cases.py Опыты/lunch_cases.py Опыты/ticket_cases.py
        Опыты/update_cases.py
    """),
    13: ("IV. Разработка и развитие прикладных систем/Полномочия", """
        case_assignments.py curator_authority.py curator_check.py delivery_acceptance.py
        department_rights.py initial_authority.py property_roles.py subject_links.py
        ticket_authority.py ticket_rule_change.py
    """),
    14: ("IV. Разработка и развитие прикладных систем/Проверка модели", """
        check_warehouse_preflight.py packing_sizes.py point_contacts.py stock_invoice.cjs
    """),
}


# Для демонстраций без тестового класса сверяем характерные строки результата.
SAMPLES = {
    "empty_values.py": ("NOT (Норма > 0) 1", "Норма IS NULL 5", "Состояние Нет правила 4"),
    "cell_keys.py": ('CREATE TABLE "Ячейки"', 'UNIQUE ("Номер", "Пункт")'),
    "line_folds.py": ("Н1 520 3", "СФ1 520 2", "Шкаф 0 1"),
    "component_rules.py": ("1 [4, 2, 1]", "2 [8, 2, 0]"),
    "quantity_roles.py": ("Сумма", "Группа"),
    "lunch_cases.py": ("По заявкам ['Ф2']", "Обед включён ['Ф2']"),
    "kitchen_cases.py": ("По новому плану Б-17 — стол 3", "Осталось приготовить {'Суп': 3}"),
    "delivery_cases.py": ("Стол Бориса 7", "Кто поставляет ФИО Питание Лица"),
    "update_cases.py": ("Пересчёт Обед 1", "Лена · Номер стола 4 · Отряд Маяк"),
    "ticket_cases.py": ("И3 Принять Запретить",),
    "packing_sizes.py": ("Пачка 1 кг При фасовке изменилась масса муки",
                         "Пачка 5 кг При фасовке изменилась масса муки"),
}


def commands(number, temp, gui):
    """Путь к программе и её аргументы. Рабочая папка процесса всегда временная."""
    folder, scripts = SERIES[number]
    directory = ROOT / folder
    for name in scripts.split():
        yield directory / name, ()
    if number == 4:
        yield directory / "compare_totals.py", ("--edits", "10", "--runs", "1")
    if number in (5, 6, 14):
        shared = ROOT / "Общие"
        if number == 5:
            for name in ("order_filters", "projections", "self_description", "stock_units", "storage"):
                yield shared / "МКС" / (name + ".py"), ()
        elif number == 6:
            yield shared / "Складская система/stock_report.py", ("--plan",)
        else:
            yield shared / "Складская система/warehouse.py", ("--compare",)
    if number == 7:
        for index in ("3", "4"):
            yield directory / "turnover.py", ("--flour", "--details", "Расход", "--as-of", index)
    if number == 9:
        yield directory / FORM / "build.py", ("--check",)
        yield directory / FORM / "verify.cjs", ()
        if gui:
            yield directory / "invoice_form.py", ("--check-window",)
            yield directory / FORM / "browser_check.py", ()
    if number == 14:
        # Воспроизводим обе поставки. Рабочие базы и пользовательские каталоги не нужны.
        supplies = temp / "Поставки"
        cells = temp / "Ячейки"
        yield directory / "warehouse_supplies.py", ("--out", supplies)
        yield directory / "check_warehouse_supplies.py", (supplies,)
        yield directory / "check_warehouse_cells.py", ("--out", cells)
        yield directory / "check_warehouse_update.py", ("--source", cells)
        yield directory / "warehouse_preflight.py", ("--demo",)
    if gui and number in (1, 4):
        yield ROOT / "check_windows.py", (str(number),)


def check(script, args, work, node):
    if not script.is_file():
        raise ValueError(f"Нет файла {script}")
    if script.suffix == ".cjs":
        if not node:
            raise ValueError("Нужен Node.js. Для частичной проверки укажите --python-only.")
        command = [node, script, *args]
    else:
        command = [sys.executable, "-B", "-X", "utf8", script, *args]
    env = dict(os.environ, PYTHONOPTIMIZE="", PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    result = subprocess.run(command, cwd=work, env=env, capture_output=True,
                            encoding="utf-8", errors="replace", timeout=300)
    if result.returncode:
        raise ValueError(f"Код завершения {result.returncode}\n{result.stdout}\n{result.stderr}")
    for expected in SAMPLES.get(script.name, ()):
        if expected not in result.stdout:
            raise ValueError(f"В выводе нет «{expected}»\n{result.stdout}")
    if script.name == "turnover.py":
        expected = {"3": "0 25 25 0", "4": "0 25 24 1"}[args[-1]]
        rows = [" ".join(line.split()) for line in result.stdout.splitlines()]
        if not any(row.startswith("Пачка 1 кг | " + expected + " |") for row in rows):
            raise ValueError(f"Не найдена строка пачек с итогами {expected}\n{result.stdout}")
    return sum(map(int, re.findall(r"^Ran (\d+) tests? in ", result.stderr, re.M)))


def main():
    parser = ArgumentParser(description="Проверить программы библиотеки «ИТ-заметки»")
    parser.add_argument("--series", type=int, nargs="+", choices=SERIES, help="номера серий")
    parser.add_argument("--list", action="store_true", help="показать план без запуска программ")
    parser.add_argument("--python-only", action="store_true", help="пропустить сценарии Node.js")
    parser.add_argument("--gui", action="store_true", help="также проверить Tkinter и форму в браузере")
    options = parser.parse_args()
    if not __debug__:
        parser.error("Нужны проверки assert. Запустите Python без -O и PYTHONOPTIMIZE.")
    node = shutil.which("node")
    passed = tests = skipped = failed = 0
    with TemporaryDirectory(prefix="it-notes-") as folder:
        work = Path(folder)
        for number in dict.fromkeys(options.series or SERIES):
            print(f"\n{number}. {Path(SERIES[number][0]).name}", flush=True)
            for script, args in commands(number, work, options.gui):
                label = " ".join([script.name, *map(str, args)]).replace(str(work), "<временная папка>")
                if options.python_only and script.suffix == ".cjs":
                    skipped += 1
                    print("  Пропуск Node.js  ", label)
                    continue
                if options.list:
                    print(" ", script.parent.relative_to(ROOT).as_posix() + "/" + label)
                    continue
                print(" ", label, end="  ", flush=True)
                try:
                    count = check(script, args, work, node)
                except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
                    failed += 1
                    print("ОШИБКА", exc, flush=True)
                else:
                    passed += 1
                    tests += count
                    print(f"OK ({count} unittest)" if count else "OK", flush=True)
    if not options.list:
        print(f"\nУспешных запусков {passed}, ошибок {failed}, пропущено {skipped}. "
              f"Выполнено тестов unittest в успешных запусках {tests}.")
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
