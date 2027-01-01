"""Пути к общим модулям для серии «Механизм вычислений»."""

from pathlib import Path
import sys

EXAMPLES = Path(__file__).resolve().parents[2]
MKS = EXAMPLES / "Общие" / "МКС"
WAREHOUSE = EXAMPLES / "Общие" / "Складская система"
BASICS = EXAMPLES / "I. Модель данных" / "Категории и свойства"
for folder in (MKS, WAREHOUSE, BASICS):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
