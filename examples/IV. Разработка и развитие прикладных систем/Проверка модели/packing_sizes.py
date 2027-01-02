"""Фасовка одного мешка и контроль массы для пачек двух размеров."""

import _supply_paths


def main():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from warehouse import ARRIVE, SPLIT, connect, prepare, refused
    from warehouse_store import add_pack, template

    with TemporaryDirectory() as folder, template() as model:
        add_pack(model, "Пачка 5 кг", 5000)
        path = prepare(model, Path(folder) / "Мука.sqlite", ARRIVE)
        with connect(path) as m:
            small = SPLIT._replace(quantity=20)
            large = SPLIT._replace(pack="Пачка 5 кг", quantity=1)
            for part in (small, large):
                print(part.pack, refused(m, part, "изменилась масса"))
            print(m.post(large._replace(quantity=5)))


if __name__ == "__main__":
    main()
