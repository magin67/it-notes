"""Установка дополнения «Контакты» на двух учебных складах."""

import _supply_paths


def main():
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from storage import members
    from warehouse_modules import COMMANDS, ORIGIN, SUPPLIER, TARGET, TEST, install, write
    from warehouse_orders import BASE, POINT, POINTS, opened, point
    from warehouse_store import create
    from warehouse_supplies import assemble

    phone = {"модуль": "Контакты", "выпуск": "Т1", "поставщик": "Разработчик",
             "требует": ["СП1"], "категории": [],
             "свойства": {"Телефон пункта": [POINTS, "Строки"]}}

    with TemporaryDirectory() as tmp:
        for name in ("А", "Б"):
            folder = Path(tmp) / name
            assemble(folder, name)
            path = folder / "Проба.sqlite"
            with opened(folder / BASE, readonly=True) as original:
                create(original, path)
            with opened(path) as m:
                commands = [c for c in members(m, COMMANDS) if m.read(c, TARGET) == POINT]
                command, = commands
                for item in (POINTS, command, m.read(command, TARGET), m.read(command, TEST)):
                    version = m.read(item, ORIGIN)
                    print(name, item, version, m.read(version, SUPPLIER))

                packet = phone
                if name == "Б":
                    draft = dict(phone, выпуск="Т2", требует=["С1"])
                    for attempt in (phone, draft):
                        before = tuple(m.db.iterdump())
                        try:
                            install(m, attempt)
                        except ValueError as error:
                            print(error)
                            assert tuple(m.db.iterdump()) == before
                        else:
                            raise AssertionError("Ожидался отказ")
                    packet = dict(draft, требует=[m.read(POINTS, ORIGIN)])

                install(m, packet)
                with m.change():
                    write(m, point("П1"), "Телефон пункта", "101")
                install(m, packet)
                print(name, packet["выпуск"], packet["требует"], m.read(point("П1"), "Телефон пункта"))


if __name__ == "__main__":
    main()
