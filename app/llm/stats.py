"""Estatística dos benchmarks, sem dependências. Tudo aqui é determinístico.

Cada tentativa de benchmark cai em uma só categoria: certa, erro comum ou erro
crítico. A qualidade mede o acerto entre as respostas sem erro crítico e o
risco mede os erros críticos. Assim o mesmo erro nunca pesa duas vezes.
"""

from __future__ import annotations

import math
import random
from typing import Dict, List, Optional, Sequence, Tuple

Z95 = 1.959963984540054


def wilson(successes: int, total: int, z: float = Z95) -> Tuple[float, float]:
    """Intervalo de Wilson para uma proporção. Sem amostra, nada se sabe: (0, 1)."""
    if total <= 0:
        return 0.0, 1.0
    p = successes / total
    denominator = 1 + z * z / total
    centre = (p + z * z / (2 * total)) / denominator
    margin = z * math.sqrt(p * (1 - p) / total + z * z / (4 * total * total)) / denominator
    return max(0.0, centre - margin), min(1.0, centre + margin)


def beta_posterior(prior_mean: float, prior_strength: float, successes: int, failures: int) -> Tuple[float, float]:
    """Média e desvio-padrão de uma Beta. O peso do benchmark próprio cresce
    com a amostra: n observações contra `prior_strength` pseudo-observações."""
    a = prior_mean * prior_strength + successes
    b = (1 - prior_mean) * prior_strength + failures
    total = a + b
    return a / total, math.sqrt(a * b / (total * total * (total + 1)))


def percentile(values: Sequence[float], q: float) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(values)
    position = (len(ordered) - 1) * q
    low = math.floor(position)
    high = math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def latency_summary(values: Sequence[float]) -> Dict[str, Optional[float]]:
    return {
        "n": len(values),
        "mean": sum(values) / len(values) if values else None,
        "p50": percentile(values, 0.50),
        "p95": percentile(values, 0.95),
        "p99": percentile(values, 0.99),
    }


def bootstrap_mean(values: Sequence[float], rounds: int = 2000, seed: int = 20261224) -> Tuple[float, float]:
    """Intervalo de 95% da média por reamostragem, com semente fixa."""
    if not values:
        return float("nan"), float("nan")
    rng = random.Random(seed)
    size = len(values)
    means: List[float] = []
    for _ in range(rounds):
        means.append(sum(values[rng.randrange(size)] for _ in range(size)) / size)
    return percentile(means, 0.025), percentile(means, 0.975)  # type: ignore[return-value]


def paired_comparison(left: Dict[str, float], right: Dict[str, float], min_sample: int = 20) -> Dict[str, object]:
    """Compara dois modelos nos mesmos casos. Só declara vencedor quando o
    intervalo da diferença exclui zero e há casos bastantes."""
    shared = sorted(set(left) & set(right))
    differences = [left[key] - right[key] for key in shared]
    if not differences:
        return {"n": 0, "difference": None, "interval": None, "verdict": "sem_casos_comuns"}
    low, high = bootstrap_mean(differences)
    if len(shared) < min_sample:
        verdict = "amostra_insuficiente"
    elif low > 0:
        verdict = "primeiro_superior"
    elif high < 0:
        verdict = "segundo_superior"
    else:
        verdict = "sem_diferenca_demonstrada"
    return {
        "n": len(shared),
        "difference": sum(differences) / len(differences),
        "interval": [low, high],
        "verdict": verdict,
    }
