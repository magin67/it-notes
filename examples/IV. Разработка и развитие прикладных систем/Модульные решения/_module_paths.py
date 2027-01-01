"""Пути к общим модулям для серии «Модульные решения»."""

from pathlib import Path
import sys

EXAMPLES = Path(__file__).resolve().parents[2]
MKS = EXAMPLES / "Общие" / "МКС"
if str(MKS) not in sys.path:
    sys.path.insert(0, str(MKS))
