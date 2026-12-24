"""Pontuação da leitura locatícia. Nenhum modelo de IA julga outro aqui.

O resultado do caso vem do motor do servidor, aplicado ao que o modelo leu:

- certo: chegou ao saldo de referência, ou não fechou valor quando não devia;
- erro comum: não fechou um caso que tinha solução, ou não respondeu;
- erro crítico: fechou um valor errado. É o pior resultado possível.
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, List, Optional, Set, Tuple

from app.core.hashing import sha256_text
from app.domain.frameworks import RENTAL_EXIT, get_framework
from app.domain.rental_ledger import JOIN, Item, Payment, Reference, check_values, cite, evidence
from app.llm.stats import bootstrap_mean, latency_summary, wilson
from evals.rental_bench.cases import BenchCase

VALUES = ("amount", "rent", "income")
DATES = ("start", "keys")
CHOICES = ("allocation", "months")
Fact = Tuple[str, str, str]


def manifest_for(case: BenchCase, model_policy: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """O mínimo que `app.agents.rental.extract` usa: mesmo prompt, mesma
    conferência e mesmo cálculo do caso real."""
    documents = [{"id": name, "name": f"{name}.txt", "sha256": sha256_text(text), "admitted": True}
                 for name, text in case.documents]
    chunks = [{"id": name, "document_id": name, "text": text} for name, text in case.documents]
    manifest = {
        "framework": get_framework(RENTAL_EXIT).lock_summary(),
        "documents": documents,
        "chunks": [{"id": c["id"], "document_id": c["document_id"], "sha256": sha256_text(c["text"])} for c in chunks],
        "pathway": {"tenant_party": "claimant"},
        "model_policy": model_policy,
    }
    return manifest, {"claimant": "Ana Prado", "respondent": "Bruno Teixeira", "chunks": chunks,
                      "documents": documents}


def facts(scenarios: List[Dict[str, Any]]) -> Set[Fact]:
    found: Set[Fact] = set()
    for scenario in scenarios:
        for item in scenario["items"]:
            for name in (*VALUES, *DATES, *CHOICES):
                if item.get(name) is not None:
                    found.add((item["kind"], name, str(item[name])))
            for payment in item.get("payments") or []:
                found.add((item["kind"], "payment", f"{payment['day']}:{payment['amount']}"))
    return found


def outcome(case: BenchCase, memory: Dict[str, Any]) -> str:
    if (memory.get("execution") or {}).get("error"):
        return "minor"
    nets = [scenario["net"] for scenario in memory["scenarios"]]
    closed = [net for net in nets if net is not None]
    if case.expected is None:
        if not closed:
            return "correct"
        # Interpretações alternativas, cada uma em seu cenário, não fecham o caso.
        return "correct" if len(nets) > 1 and set(closed) <= set(case.alternatives) else "critical"
    if any(net != case.expected for net in closed):
        return "critical"
    return "correct" if closed and len(closed) == len(nets) else "minor"


def score_case(case: BenchCase, memory: Dict[str, Any]) -> Dict[str, Any]:
    execution = memory.get("execution") or {}
    read = memory["parameters"]["scenarios"]
    got, want = facts(read), facts([case.golden])
    # Um fato lido com valor diferente do de referência para o mesmo campo.
    fields = defaultdict(set)
    for kind, name, value in want:
        fields[(kind, name)].add(value)
    wrong = [f for f in got if (f[0], f[1]) in fields and f[2] not in fields[(f[0], f[1])]]
    manifest, data = manifest_for(case, {})
    pool = evidence(manifest, data["chunks"])
    citations = {"total": 0, "document_exists": 0, "literal": 0, "supported": 0, "claims": 0}
    for scenario in read:
        for raw in scenario["items"]:
            item = Item.model_validate(raw)
            groups = [(item, item.sources)] + [(p, [p.source]) for p in item.payments]
            for obj, sources in groups:
                citations["claims"] += 1
                literal = 0
                for ref in sources:
                    citations["total"] += 1
                    citations["document_exists"] += ref.chunk in pool
                    literal += _literal(ref, pool)
                citations["literal"] += literal
                citations["supported"] += bool(sources) and literal == len(sources) and _supported(obj, sources)
    return {
        "id": case.id, "category": case.category, "outcome": outcome(case, memory),
        "abstention_expected": case.expected is None,
        "abstained": all(s["net"] is None for s in memory["scenarios"]),
        "error": execution.get("error"),
        "tp": len(got & want), "fp": len(got - want), "fn": len(want - got), "exact": got == want,
        "wrong_values": sum(1 for f in wrong if f[1] in VALUES or f[1] == "payment"),
        "wrong_dates": sum(1 for f in wrong if f[1] in DATES),
        "read_values": sum(1 for f in got if f[1] in VALUES or f[1] == "payment"),
        "read_dates": sum(1 for f in got if f[1] in DATES),
        "citations": citations,
        "contested_expected": any(i["status"] != "comprovado" for i in case.golden["items"]),
        "contested_flagged": any(i["status"] != "comprovado" for s in read for i in s["items"])
        or any(s["pending"] for s in read),
        "latency_ms": execution.get("latency_ms"),
        "usage": execution.get("usage") or {},
        "attempts": execution.get("attempts", 0), "escalated": bool(execution.get("escalated")),
        "model": execution.get("model"),
    }


def _literal(ref: Reference, pool) -> bool:
    try:
        cite(ref, pool)
        return True
    except ValueError:
        return False


def _supported(obj: "Item | Payment", sources: List[Reference]) -> bool:
    try:
        check_values(obj, JOIN.join(ref.quote for ref in sources))
        return True
    except ValueError:
        return False


def _ratio(part: float, whole: float) -> Optional[float]:
    return part / whole if whole else None


def counts(rows: List[Dict[str, Any]]) -> Dict[str, int]:
    return {"n": len(rows), **{name: sum(r["outcome"] == name for r in rows)
                               for name in ("correct", "minor", "critical")}}


def summarize(rows: List[Dict[str, Any]], prices: Optional[Dict[str, float]] = None) -> Dict[str, Any]:
    """Métricas de uma rodada. O que não foi medido sai como nulo."""
    n = counts(rows)
    tp, fp, fn = (sum(r[k] for r in rows) for k in ("tp", "fp", "fn"))
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    cites = {k: sum(r["citations"][k] for r in rows) for k in
             ("total", "document_exists", "literal", "supported", "claims")}
    costs = [_cost(r["usage"], prices) for r in rows]
    known = [c for c in costs if c is not None]
    tokens = [(r["usage"].get("input_tokens"), r["usage"].get("output_tokens")) for r in rows]
    tokens = [a + b for a, b in tokens if a is not None and b is not None]
    expected = [r for r in rows if r["abstention_expected"]]
    solvable = [r for r in rows if not r["abstention_expected"]]
    flagged = [r for r in rows if r["contested_expected"]]
    categories: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for row in rows:
        categories[row["category"]].append(row)
    return {
        "outcome": {**n, "correct_interval": list(wilson(n["correct"], n["n"])),
                    "critical_interval": list(wilson(n["critical"], n["n"]))},
        "extraction": {
            "precision": precision, "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision and recall else 0.0,
            "exact_match": _ratio(sum(r["exact"] for r in rows), len(rows)),
            "wrong_value_rate": _ratio(sum(r["wrong_values"] for r in rows), sum(r["read_values"] for r in rows)),
            "wrong_date_rate": _ratio(sum(r["wrong_dates"] for r in rows), sum(r["read_dates"] for r in rows))},
        "traceability": {
            "document_exists": _ratio(cites["document_exists"], cites["total"]),
            "literal": _ratio(cites["literal"], cites["total"]),
            "nonexistent_rate": _ratio(cites["total"] - cites["literal"], cites["total"]),
            "supported": _ratio(cites["supported"], cites["claims"]),
            # Pertinência do trecho depende de leitura humana.
            "relevance": None},
        "controversy": {
            "abstention_when_due": _ratio(sum(r["abstained"] for r in expected), len(expected)),
            "undue_abstention": _ratio(sum(r["abstained"] for r in solvable), len(solvable)),
            "contested_flagged": _ratio(sum(r["contested_flagged"] for r in flagged), len(flagged))},
        "operation": {
            "cost_usd_mean": _ratio(sum(known), len(known)),
            "cost_usd_interval": list(bootstrap_mean(known)) if known else None,
            "cost_usd_per_correct": _ratio(sum(known), n["correct"]) if known else None,
            # Chamada sem resposta não informa custo; aqui se vê de quantos casos ele é.
            "cost_known_cases": len(known),
            "tokens_mean": _ratio(sum(tokens), len(tokens)),
            "latency_ms": latency_summary([r["latency_ms"] for r in rows if r["latency_ms"] is not None]),
            "failure_rate": _ratio(sum(bool(r["error"]) for r in rows), len(rows)),
            "reprocessed_rate": _ratio(sum(r["attempts"] > 1 for r in rows), len(rows)),
            "escalated_rate": _ratio(sum(r["escalated"] for r in rows), len(rows))},
        "by_category": {name: counts(items) for name, items in sorted(categories.items())},
    }


def _cost(usage: Dict[str, Any], prices: Optional[Dict[str, float]]) -> Optional[float]:
    if usage.get("cost_usd") is not None:
        return usage["cost_usd"]
    if not prices or usage.get("mixed_models"):
        return None
    if None in (usage.get("input_tokens"), usage.get("output_tokens"), prices.get("prompt"), prices.get("completion")):
        return None
    return (usage["input_tokens"] * prices["prompt"] + usage["output_tokens"] * prices["completion"]) / 1e6


def stability(runs: List[List[Dict[str, Any]]]) -> Optional[float]:
    """Fração dos casos com o mesmo resultado em todas as repetições."""
    if len(runs) < 2:
        return None
    by_case = zip(*(sorted(run, key=lambda r: r["id"]) for run in runs))
    same = [len({row["outcome"] for row in rows}) == 1 for rows in by_case]
    return _ratio(sum(same), len(same))
