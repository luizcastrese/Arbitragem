"""Alocação de modelos: máximo exato da função objetivo sob restrições.

    max Σi Σj xij · (αj·Qij − βj·Cij − γj·Lij − δj·Rij − λj·Uij)

com um modelo por etapa, famílias distintas entre as etapas críticas e custo
total dentro do orçamento. As incompatibilidades de cada par modelo-etapa saem
antes, em `selection.py`.

As etapas ligadas pela independência são enumeradas em conjunto; as demais
entram por programação dinâmica sobre a fronteira de Pareto custo × pontuação.
O resultado é ótimo, sem solver externo. Custos em micro-dólares inteiros.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import product
from typing import Dict, List, Optional, Sequence, Tuple

Pick = Tuple[str, str]


@dataclass(frozen=True)
class Option:
    model: str
    vendor: str
    score: float
    cost: int  # micro-dólares esperados


@dataclass(frozen=True)
class Solution:
    picks: Dict[str, str]
    score: float
    cost: int


Partial = Tuple[int, float, Tuple[Pick, ...]]


def _order(item: Partial):
    # Empate de custo: maior pontuação e, por fim, ordem alfabética.
    return item[0], -item[1], item[2]


def _frontier(items: List[Partial]) -> List[Partial]:
    kept: List[Partial] = []
    for item in sorted(items, key=_order):
        if not kept or item[1] > kept[-1][1] + 1e-12:
            kept.append(item)
    return kept


def solve(
    options: Dict[str, Sequence[Option]],
    independent: Sequence[Tuple[str, str]] = (),
    budget: Optional[int] = None,
) -> Optional[Solution]:
    """Melhor alocação, ou None quando nenhuma respeita as restrições."""
    if any(not options[stage] for stage in options):
        return None
    pairs = [(a, b) for a, b in independent if a in options and b in options]
    coupled = sorted({stage for pair in pairs for stage in pair})
    blocks: List[List[Partial]] = []
    if coupled:
        joint: List[Partial] = []
        for combination in product(*(options[stage] for stage in coupled)):
            chosen = dict(zip(coupled, combination))
            if any(chosen[a].vendor == chosen[b].vendor for a, b in pairs):
                continue
            joint.append((
                sum(o.cost for o in combination),
                sum(o.score for o in combination),
                tuple((stage, chosen[stage].model) for stage in coupled),
            ))
        blocks.append(_frontier(joint))
    for stage in sorted(set(options) - set(coupled)):
        blocks.append(_frontier([(o.cost, o.score, ((stage, o.model),)) for o in options[stage]]))

    total: List[Partial] = [(0, 0.0, ())]
    for block in blocks:
        total = _frontier([
            (a[0] + b[0], a[1] + b[1], a[2] + b[2])
            for a in total for b in block
            if budget is None or a[0] + b[0] <= budget
        ])
        if not total:
            return None
    best = max(total, key=lambda item: (item[1], -item[0]))
    return Solution(dict(best[2]), best[1], best[0])
