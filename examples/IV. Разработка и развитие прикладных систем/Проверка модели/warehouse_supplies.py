"""Часть X. Сборка двух независимых поставок для опыта из № 18.

python -B warehouse_supplies.py
python -B warehouse_supplies.py --out <новая папка вне хранилища>
"""

import argparse
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from _supply_paths import EXAMPLES, MKS, WAREHOUSE
from check_warehouse_supplies import check
from self_description import require
from warehouse_modules import install
from warehouse_orders import BASE, BEFORE, empty, load, opened, sample
from warehouse_store import create


SOURCE = Path(__file__).resolve().parent / "Поставки склада"
TASK = (EXAMPLES.parent / "research" / "IV. Разработка и развитие прикладных систем" /
        "Проверка модели" / "Часть X. Задание заведующим пунктами выдачи.md")
PROGRAMS = (
    "_warehouse_paths.py", "warehouse_orders.py", "warehouse_modules.py", "warehouse.py", "warehouse.sql",
    "warehouse_report.py", "warehouse_store.py", "self_description.py", "storage.py",
    "projections.py", "stock_report.py", "stock_units.py", "stock_units.sql",
    "property_calls.py", "order_filters.py", "order_filters.sql",
)


def source_file(name):
    """Возвращает единственный исходный файл для автономной поставки."""
    sources = [folder / name for folder in (WAREHOUSE, MKS) if (folder / name).is_file()]
    require(len(sources) == 1, f"Для {name} нужен ровно один исходный файл")
    return sources[0]


def assemble(folder, variant):
    """Сначала установим выпуски в пустой склад. Затем введём местные данные."""
    folder.mkdir()
    modules = folder / "Модули"
    modules.mkdir()
    for name in PROGRAMS:
        copyfile(source_file(name), folder / name)
    copyfile(TASK, folder / "Задание.md")
    copyfile(SOURCE / "README.md", folder / "README.md")
    packets = sorted((SOURCE / variant).glob("*.json"))
    require(packets, f"Нет выпусков для поставки {variant}")
    empty(folder / BASE)
    with opened(folder / BASE) as m:
        for i, path in enumerate(packets):
            if i == 1:
                create(m, folder / BEFORE)
            target = modules / path.name
            copyfile(path, target)
            install(m, load(target))
        sample(m)


def build(destination):
    destination = Path(destination).resolve()
    destination.mkdir(parents=True, exist_ok=False)
    folders = [destination / ("Склад " + v) for v in ("А", "Б")]
    for folder, variant in zip(folders, ("А", "Б")):
        assemble(folder, variant)
    check(*folders)
    for folder in folders:
        archive = folder.with_suffix(".zip")
        with ZipFile(archive, "x", compression=ZIP_DEFLATED) as bundle:
            for path in sorted(folder.rglob("*")):
                if path.is_file():
                    bundle.write(path, path.relative_to(destination))
        with ZipFile(archive) as bundle:
            require(bundle.testzip() is None, f"Ошибка чтения {archive}")
        print("Готова поставка", archive.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Собрать и проверить две поставки склада")
    parser.add_argument("--out", type=Path, help="сохранить комплекты в новой папке")
    args = parser.parse_args()
    if args.out:
        if args.out.exists():
            parser.error("Папка уже существует, выберите новое имя")
        build(args.out)
    else:
        with TemporaryDirectory() as tmp:
            build(Path(tmp) / "Проверка")
        print("Проверки пройдены. Для сохранения комплектов укажите --out.")
