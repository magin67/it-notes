"""Пути к общим модулям для серии «Значения свойств»."""

from pathlib import Path
import sys

EXAMPLES = Path(__file__).resolve().parents[2]
BASICS = EXAMPLES / "I. Модель данных" / "Категории и свойства"
if str(BASICS) not in sys.path:
    sys.path.insert(0, str(BASICS))
