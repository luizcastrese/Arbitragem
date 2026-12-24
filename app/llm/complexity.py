"""Complexidade do caso, medida no próprio servidor antes da escolha dos modelos.

Só saem daqui contagens e níveis. O texto dos documentos não vai ao agente
seletor. O valor da disputa não entra na conta: um conflito pequeno pode ser
difícil de provar.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List

VERSION = "complexidade-1"
LEVELS = ("muito_baixa", "baixa", "media", "alta", "muito_alta")
LABELS = {
    "muito_baixa": "Muito baixa",
    "baixa": "Baixa",
    "media": "Média",
    "alta": "Alta",
    "muito_alta": "Muito alta",
}
CHARS_PER_TOKEN = 3.5

_PAGE = re.compile(r"^--- Page \d+ ---", re.M)
_AMOUNT = re.compile(r"R\$\s*\d")
_ADDENDUM = re.compile(r"\b(?:termo\s+aditivo|aditivo\s+contratual|\d+º\s+aditivo|aditamento)", re.I)
_CLAUSE = re.compile(r"\bcl[áa]usula\s+(?:\d|[a-zçãéêíóú]+(?:eira|unda|arta|inta|exta|tima|tava|ona|cima))", re.I)
_CONDITION = re.compile(r"\b(?:salvo|exceto|desde\s+que|ressalvad[oa]s?|a\s+menos\s+que)\b", re.I)

# Limiares: a partir de cada valor soma-se um ponto.
_THRESHOLDS = {
    "documents": (4, 8, 15),
    "characters": (15_000, 45_000, 80_000),
    "images": (3, 10),
    "ocr_documents": (1, 4),
    "unreadable_documents": (1, 3),
    "amounts": (15, 40),
    "clauses": (15, 40),
    "conditions": (6, 20),
    "contested_documents": (1, 3),
    "addenda": (1, 3),
    "missing_items": (1, 3),
}
# Não medidos: dependem de interpretação, que só acontece depois da escolha.
NOT_MEASURED = ("contradições de conteúdo", "ambiguidade contratual", "complexidade normativa")


def assess(case: Dict[str, Any]) -> Dict[str, Any]:
    documents = [d for d in case.get("documents") or [] if isinstance(d, dict)]
    texts: Dict[str, List[str]] = {}
    for chunk in case.get("chunks") or []:
        texts.setdefault(str(chunk.get("document_id")), []).append(str(chunk.get("text") or ""))
    bodies = [
        str(d.get("content") or "") or "\n".join(texts.get(str(d.get("id")), []))
        for d in documents
    ]
    answers = "\n".join(str(d.get("response_text") or "") for d in documents)
    everything = "\n".join([*bodies, answers])
    media = [str(d.get("original_media_type") or "") for d in documents]
    sources = [d.get("text_source") for d in documents]
    indicators = {
        "documents": len(documents),
        "characters": len(everything),
        "pages": sum(len(_PAGE.findall(body)) for body in bodies),
        "images": sum(1 for item in media if item.startswith("image/")),
        "ocr_documents": sources.count("ocr"),
        "unreadable_documents": sources.count("sem_texto") + sources.count("legenda"),
        "parties": len([p for p in ("claimant", "respondent") if case.get(p)]),
        "amounts": len(_AMOUNT.findall(everything)),
        "clauses": len(_CLAUSE.findall(everything)),
        "conditions": len(_CONDITION.findall(everything)),
        "addenda": len(_ADDENDUM.findall(everything)),
        "contested_documents": sum(
            1 for d in documents if d.get("response_status") == "challenged"
        ),
        "missing_items": len(case.get("missing_items") or []),
    }
    points = {
        name: sum(1 for limit in limits if indicators[name] >= limit)
        for name, limits in _THRESHOLDS.items()
    }
    total = sum(points.values())
    level = 0 if total == 0 else 1 if total <= 3 else 2 if total <= 7 else 3 if total <= 12 else 4
    return {
        "version": VERSION,
        "level": LEVELS[level],
        "label": LABELS[LEVELS[level]],
        "rank": level,
        "points": total,
        "indicators": indicators,
        "contributions": {name: value for name, value in points.items() if value},
        "document_tokens": round(len(everything) / CHARS_PER_TOKEN),
        "not_measured": list(NOT_MEASURED),
    }


def neutral() -> Dict[str, Any]:
    """Sem caso (painel, testes, bateria): perfil médio declarado como suposição."""
    return {
        "version": VERSION,
        "level": "media",
        "label": LABELS["media"],
        "rank": 2,
        "points": None,
        "indicators": {},
        "contributions": {},
        "document_tokens": 8_000,
        "not_measured": ["caso não informado"],
    }
