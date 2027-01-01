"""Модули МКС для склада. В автономной поставке все программы лежат рядом."""

from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if not (HERE / "self_description.py").is_file():
    mks = str(HERE.parent / "МКС")
    if mks not in sys.path:
        sys.path.insert(0, mks)
