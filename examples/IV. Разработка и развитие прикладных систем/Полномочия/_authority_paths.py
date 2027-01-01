"""Пути к общим модулям для серии «Полномочия»."""

from pathlib import Path
import sys

EXAMPLES = Path(__file__).resolve().parents[2]
MKS = EXAMPLES / "Общие" / "МКС"
MODULES = EXAMPLES / "IV. Разработка и развитие прикладных систем" / "Модульные решения"
for folder in (MKS, MODULES):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))
