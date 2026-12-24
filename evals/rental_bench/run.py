"""Bateria de modelos na leitura locatícia e nos cenários das outras etapas.

Sem `--live` nada é chamado: um leitor simulado exercita a medição, e o
relatório sai marcado como simulado e não pode ser gravado.

    # confere a medição, sem custo
    python -m evals.rental_bench.run --simulate

    # estima o custo antes de gastar
    python -m evals.rental_bench.run --estimate --split test

    # modelo real: exige OPENROUTER_API_KEY e um teto de gasto explícito
    python -m evals.rental_bench.run --live --split test \\
        --models openai/gpt-4.1-mini,google/gemini-2.5-pro --max-usd 3 --save

    # estratégias A, B, C e D
    python -m evals.rental_bench.run --live --strategies --split test --max-usd 5
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from app.agents.rental import PROMPT, extract
from app.core.hashing import sha256_text
from app.llm.errors import LLMTimeout
from app.llm.fake_provider import FakeProvider
from app.llm.registry import set_provider_override
from app.llm.stats import paired_comparison
from evals.rental_bench.cases import DATASET, SPLITS, BenchCase, build_cases, dataset_sha256
from evals.rental_bench.scoring import counts, manifest_for, score_case, stability, summarize

LEDGER = Path(__file__).resolve().parent / "test_split_uses.jsonl"
OUTPUT_TOKENS = 3_000
NO_ESCALATION = {"enabled": False, "max_escalations": 0, "max_seconds": 0, "max_cost_usd": 0}


class BudgetReached(RuntimeError):
    pass


def model_policy(model: str, alternates=(), escalation=None, provider="openrouter") -> Dict[str, Any]:
    return {
        "extractor": {"provider": provider, "model": model, "prices": None,
                      "alternates": [{"provider": provider, "model": m} for m in alternates]},
        "selection": {"escalation": escalation or NO_ESCALATION},
    }


def run_cases(cases: List[BenchCase], policy_for: Callable[[BenchCase], Dict[str, Any]], max_usd: Optional[float],
              prices: Optional[Dict[str, Dict[str, float]]] = None, workers: int = 1,
              spent: float = 0.0) -> List[Dict[str, Any]]:
    """Roda em lotes e para antes do lote que passaria do teto."""
    rows: List[Dict[str, Any]] = []

    def one(case: BenchCase) -> Dict[str, Any]:
        manifest, data = manifest_for(case, policy_for(case))
        return score_case(case, extract(manifest, data))

    for index in range(0, len(cases), workers):
        batch = cases[index:index + workers]
        if max_usd is not None:
            expected = sum(estimate(c, prices[policy_for(c)["extractor"]["model"]]) for c in batch)
            done = spent + sum(_spent(r, prices) for r in rows)
            if done + expected > max_usd:
                raise BudgetReached(f"parou em US$ {done:.4f} de US$ {max_usd:.2f}, com {len(rows)} de {len(cases)} casos")
        with ThreadPoolExecutor(max_workers=workers) as pool:
            rows.extend(pool.map(one, batch))
    return rows


def _spent(row, prices) -> float:
    usage = row["usage"]
    if usage.get("cost_usd") is not None:
        return usage["cost_usd"]
    # Sem custo informado, conta pelo preço mais caro entre os modelos usados.
    top = max(prices.values(), key=lambda p: p["completion"])
    return ((usage.get("input_tokens") or 0) * top["prompt"] + (usage.get("output_tokens") or 0) * top["completion"]) / 1e6


def estimate(case: BenchCase, price: Dict[str, float]) -> float:
    tokens = 2_500 + sum(len(text) for _, text in case.documents) / 3.5
    return (tokens * price["prompt"] + OUTPUT_TOKENS * price["completion"]) / 1e6


def live_prices(models: List[str]) -> Dict[str, Dict[str, float]]:
    from app.llm.catalog import fetch_live_catalog

    catalog = fetch_live_catalog()
    prices = {}
    for name in models:
        model = catalog.by_id(name)
        if not catalog.fetched or model is None or None in (model.prompt_price, model.completion_price):
            raise SystemExit(f"Sem preço ao vivo para {name}; o teto de gasto não poderia ser cumprido.")
        prices[name] = {"prompt": model.prompt_price, "completion": model.completion_price}
    return prices


# --- leitor simulado --------------------------------------------------------

# Perfis inventados para exercitar a medição. Não descrevem modelo algum.
SIMULATED = {
    "simulado/economico": {"wrong": 0.14, "gap": 0.16, "down": 0.03, "prompt": 0.2, "completion": 0.8, "ms": 2_000},
    "simulado/medio": {"wrong": 0.07, "gap": 0.10, "down": 0.02, "prompt": 1.0, "completion": 4.0, "ms": 5_000},
    "simulado/forte": {"wrong": 0.03, "gap": 0.05, "down": 0.02, "prompt": 3.0, "completion": 15.0, "ms": 9_000},
}


class SimulatedReader(FakeProvider):
    name = "simulado"

    def __init__(self, cases: List[BenchCase], repeat: int = 0):
        super().__init__()
        self.by_documents = {sha256_text(json.dumps(sorted(dict(c.documents).values()))): c for c in cases}
        self.repeat = repeat

    def generate_structured(self, task, system_prompt, user_payload, response_model, execution_policy):
        texts = json.dumps(sorted(chunk["text"] for chunk in user_payload["chunks"].values()))
        case = self.by_documents[sha256_text(texts)]
        profile = SIMULATED[execution_policy.model]
        rng = random.Random(f"{case.id}|{execution_policy.model}|{self.repeat}")
        scenario = json.loads(json.dumps(case.golden))
        draw = rng.random()
        if draw < profile["down"]:
            raise LLMTimeout("simulado")
        draw -= profile["down"]
        item = scenario["items"][-1]
        if draw < profile["wrong"]:
            # Metade: valor que não está no trecho (o servidor percebe). Metade:
            # atribuição ou pendência errada (só a referência percebe).
            if rng.random() < 0.5 and item.get("amount"):
                item["amount"] += 10_000
            elif item.get("allocation") == "locatário" and item["kind"] == "reparo":
                item["allocation"] = "desgaste"
            else:
                scenario["pending"] = []
                item["status"] = "comprovado"
        elif draw < profile["wrong"] + profile["gap"]:
            scenario["pending"].append("Lacuna simulada")
        self.responses[task] = {"scenarios": [scenario]}
        result = super().generate_structured(task, system_prompt, user_payload, response_model, execution_policy)
        result.prompt_tokens = round(2_500 + len(texts) / 3.5)
        result.completion_tokens = 1_500
        result.latency_ms = profile["ms"] * (0.7 + 0.6 * rng.random())
        result.cost_usd = (result.prompt_tokens * profile["prompt"]
                           + result.completion_tokens * profile["completion"]) / 1e6
        return result


# --- relatórios -------------------------------------------------------------


def benchmark(cases, models, *, simulated, prices, max_usd, repeats=1, workers=1) -> Dict[str, Any]:
    results, by_model, spent = [], {}, 0.0
    for model in models:
        runs = []
        for repeat in range(repeats):
            if simulated:
                set_provider_override(SimulatedReader(cases, repeat))
            try:
                provider = "fake" if simulated else "openrouter"
                rows = run_cases(cases, lambda _c, m=model: model_policy(m, provider=provider), max_usd, prices,
                                 1 if simulated else workers, spent)
            finally:
                if simulated:
                    set_provider_override(None)
            spent += sum(_spent(row, prices) for row in rows)
            runs.append(rows)
        first = runs[0]
        by_model[model] = {row["id"]: float(row["outcome"] == "correct") for row in first}
        results.append({
            "stage": "extractor", "model": model, "prompt_sha256": sha256_text(PROMPT),
            # Só a primeira rodada conta: repetir os casos não aumenta a amostra.
            "counts": counts(first),
            "metrics": {**summarize(first, prices.get(model)), "stability": stability(runs), "repeats": repeats},
            "cases": [{"id": r["id"], "outcome": r["outcome"], "error": r["error"]} for r in first]})
    names = list(by_model)
    pairs = [{"first": a, "second": b, **paired_comparison(by_model[a], by_model[b])}
             for i, a in enumerate(names) for b in names[i + 1:]]
    return {"results": results, "comparisons": pairs, "spent_usd": spent}


def strategies(cases, catalog, policy, *, simulated, prices, max_usd, evidence, repeats=1, workers=1) -> Dict[str, Any]:
    """A: um modelo só. B: fixo por tarefa. C: otimizador. D: agente seletor,
    otimizador e escalonamento. Só a etapa de leitura é medida."""
    from app.llm.complexity import assess
    from app.llm.models import DEFAULT_OPENROUTER_MODELS
    from app.llm.selection import apply_recommendation, pick_from_rank

    provider = "fake" if simulated else "openrouter"
    single = "simulado/medio" if simulated else DEFAULT_OPENROUTER_MODELS["default"]
    fixed = "simulado/economico" if simulated else DEFAULT_OPENROUTER_MODELS["extractor"]
    limits = policy.payload["escalation"]
    agent_failures = 0

    def select(case, with_agent):
        nonlocal agent_failures
        manifest, data = manifest_for(case, {})
        chosen = pick_from_rank(catalog, {}, policy=policy, evidence=evidence, complexity=assess(data))
        if with_agent and simulated:
            # Agente simulado: propõe sempre o primeiro da lista curta.
            chosen = apply_recommendation(chosen, {"extractor": chosen.shortlists["extractor"][0].model.id})
        elif with_agent:
            from app.agents.selector import select_models

            chosen = select_models(chosen)
            agent_failures += chosen.method != "selector_agent"
        item = chosen.assignments["extractor"]
        return model_policy(item.model, [a["model"] for a in item.alternates] if with_agent else (),
                            limits if with_agent else None, provider)

    plans = {
        "A": lambda c: model_policy(single, provider=provider),
        "B": lambda c: model_policy(fixed, provider=provider),
        "C": lambda c: select(c, False),
        "D": lambda c: select(c, True),
    }
    report, scores, spent = {}, {}, 0.0
    for name, plan in plans.items():
        policies = {case.id: plan(case) for case in cases}
        runs = []
        for repeat in range(repeats):
            if simulated:
                set_provider_override(SimulatedReader(cases, repeat))
            try:
                rows = run_cases(cases, lambda c, p=policies: p[c.id], max_usd, prices, 1 if simulated else workers, spent)
            finally:
                if simulated:
                    set_provider_override(None)
            spent += sum(_spent(row, prices) for row in rows)
            runs.append(rows)
        rows = runs[0]
        summary = summarize(rows)
        scores[name] = {row["id"]: float(row["outcome"] == "correct") for row in rows}
        report[name] = {
            "models": sorted({p["extractor"]["model"] for p in policies.values()}),
            "counts": counts(rows), "stability": stability(runs), "metrics": summary}
    return {
        "strategies": report,
        "comparisons": [{"first": "D", "second": other, **paired_comparison(scores["D"], scores[other])}
                        for other in ("A", "B", "C")],
        "selector_agent_failures": agent_failures,
        "spent_usd": spent,
        "note": "O custo do próprio agente seletor não entra na soma de D." if not simulated else
        "Leitor e agente simulados: os números medem a bateria, não modelos reais."}


def scenario_results(models: List[str]) -> List[Dict[str, Any]]:
    """Cenários das demais etapas. São poucos: servem de triagem, e a amostra
    não alcança o mínimo exigido para homologação."""
    from app.core.prompt_registry import get_prompt
    from evals import runner

    results = []
    scenarios = [s for s in runner.load_scenarios() if not s.get("offline_only")]
    for model in models:
        for stage in sorted({s["agent"] for s in scenarios}):
            rows = []
            for scenario in (s for s in scenarios if s["agent"] == stage):
                live = json.loads(json.dumps(scenario))
                live["input"].setdefault("manifest", {})["model_policy"] = {
                    stage: {"provider": "openrouter", "model": model, "alternates": []}}
                result = runner.run_scenario(live, live=True)
                failed = {c.name for c in result.checks if not c.passed}
                rows.append("critical" if failed & {"citations_grounded", "figures_supported", "outcome", "approved"}
                            else "minor" if failed else "correct")
            results.append({
                "stage": stage, "model": model, "prompt_sha256": get_prompt(stage).sha256,
                "counts": {"n": len(rows), **{k: rows.count(k) for k in ("correct", "minor", "critical")}},
                "metrics": {}})
    return results


def _simulated_catalog():
    from app.llm.catalog import CatalogModel, ModelCatalog, snapshot_catalog
    from app.llm.policy import default_policy

    policy = default_policy()
    policy.payload["models"].update({
        name: {"state": "homologado", "stages": ["extractor"], "basis": "simulado", "note": ""} for name in SIMULATED})
    # Mínimos frouxos: aqui interessa ver a escolha funcionar, não reprovar perfis inventados.
    policy.payload["min_quality"]["extractor"] = 0.5
    policy.payload["max_critical_rate"] = 0.2
    for entry in policy.payload["models"].values():
        if entry["basis"] != "simulado":
            entry["stages"] = [s for s in entry["stages"] if s != "extractor"] or ["conciliator"]
    models = snapshot_catalog().models + [
        CatalogModel(id=name, vendor=f"fornecedor-{name}", prompt_price=p["prompt"], completion_price=p["completion"],
                     context_length=200_000) for name, p in SIMULATED.items()]
    return ModelCatalog(models=models), policy


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--simulate", action="store_true")
    mode.add_argument("--estimate", action="store_true")
    mode.add_argument("--live", action="store_true")
    parser.add_argument("--split", choices=SPLITS, default="dev")
    parser.add_argument("--models", default="")
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--max-usd", type=float)
    parser.add_argument("--strategies", action="store_true")
    parser.add_argument("--with-scenarios", action="store_true", help="inclui os cenários das outras etapas")
    parser.add_argument("--save", action="store_true", help="grava no banco do servidor, como evidência")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args(argv)
    if args.repeats < 1 or args.workers < 1:
        parser.error("--repeats e --workers precisam ser ao menos 1")

    from app.core.config import get_settings
    from app.llm.store import current_policy

    cases = build_cases(args.split)
    simulated = args.simulate
    if simulated:
        models = list(SIMULATED)
        prices = {k: {"prompt": v["prompt"], "completion": v["completion"]} for k, v in SIMULATED.items()}
        catalog, policy = _simulated_catalog()
    else:
        if not get_settings().openrouter_enabled:
            parser.error("defina OPENROUTER_API_KEY")
        policy = current_policy()
        models = [m.strip() for m in args.models.split(",") if m.strip()] or sorted(
            m for m, e in policy.payload["models"].items() if "extractor" in e["stages"])
        prices = live_prices(models)
    if args.estimate:
        for model in models:
            print(f"{model}: ~US$ {args.repeats * sum(estimate(c, prices[model]) for c in cases):.4f} "
                  f"({len(cases)} casos × {args.repeats})")
        return 0
    if args.live and not args.max_usd:
        parser.error("--live exige --max-usd: o gasto precisa de um teto escolhido por você")
    if args.live and args.with_scenarios:
        print("Atenção: os cenários das outras etapas ficam fora do teto --max-usd.", file=sys.stderr)
    if args.save and (simulated or args.strategies):
        parser.error("--save só vale para a bateria com modelos reais")

    report: Dict[str, Any] = {
        "origin": "simulado" if simulated else "live", "dataset": DATASET, "dataset_sha256": dataset_sha256(args.split),
        "split": args.split, "started_at": datetime.now(timezone.utc).isoformat()}
    options = dict(simulated=simulated, prices=prices, max_usd=args.max_usd, repeats=args.repeats, workers=args.workers)
    try:
        if args.strategies:
            evidence: Dict[str, Any] = {}
            if simulated:
                # A escolha usa a validação; o teste fica para a medição.
                measured = benchmark(build_cases("validation"), models, **{**options, "max_usd": None})["results"]
                evidence = {"extractor": {r["model"]: r["counts"] for r in measured}}
            else:
                from app.db.session import SessionLocal
                from app.llm.store import current_catalog, evidence_from

                # Escolher com os mesmos casos que medem o resultado inflaria C e D.
                source = "validation" if args.split != "validation" else "dev"
                catalog, db = current_catalog(), SessionLocal()
                try:
                    evidence = evidence_from(db, policy.payload["evidence_max_age_days"], source)
                finally:
                    db.close()
                if not evidence:
                    print(f"Sem benchmark gravado na partição {source}: C e D escolhem sem evidência própria.",
                          file=sys.stderr)
            report.update(strategies(cases, catalog, policy, evidence=evidence, **options))
        else:
            report.update(benchmark(cases, models, **options))
            if args.live and args.with_scenarios:
                report["results"] += scenario_results(models)
    except BudgetReached as exc:
        print(f"Teto de gasto: {exc}. Nada foi gravado.", file=sys.stderr)
        return 2
    if args.live and args.split == "test":
        # Cada olhada no teste fica registrada: usá-lo para ajustar o prompt o invalida.
        with LEDGER.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"at": report["started_at"], "dataset": report["dataset_sha256"], "models": models,
                                     "prompt": sha256_text(PROMPT)}) + "\n")
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        args.output.write_text(text, encoding="utf-8")
    if args.save:
        from app.db.session import SessionLocal
        from app.llm.store import save_benchmark

        db = SessionLocal()
        try:
            print(f"{len(save_benchmark(db, report))} resultado(s) gravado(s).", file=sys.stderr)
        finally:
            db.close()
    _print(report)
    return 0


def _print(report: Dict[str, Any]) -> None:
    label = "SIMULADO, não descreve modelos reais" if report["origin"] == "simulado" else "modelos reais"
    print(f"{report['dataset']} · {report['split']} · {label} · US$ {report['spent_usd']:.4f}")
    rows = [(r["stage"] + " " + r["model"], r["counts"], r["metrics"]) for r in report.get("results", [])]
    rows += [(f"{k} ({', '.join(v['models'])})", v["counts"], {**v["metrics"], "stability": v["stability"]})
             for k, v in report.get("strategies", {}).items()]
    for name, n, metrics in rows:
        operation = metrics.get("operation") or {}
        cost, right = operation.get("cost_usd_mean"), operation.get("cost_usd_per_correct")
        print(f"  {name}: {n['correct']}/{n['n']} certos, {n['critical']} críticos"
              + (f", US$ {cost:.5f}/caso, US$ {right:.5f}/certo (custo conhecido em {operation['cost_known_cases']})" if cost is not None and right else "")
              + (f", p50 {operation['latency_ms']['p50'] / 1000:.1f}s" if operation and operation["latency_ms"]["n"] else ""))
    for pair in report.get("comparisons", []):
        if pair["n"]:
            print(f"  {pair['first']} × {pair['second']}: {pair['difference']:+.3f} "
                  f"[{pair['interval'][0]:+.3f}; {pair['interval'][1]:+.3f}] → {pair['verdict']}")


if __name__ == "__main__":
    sys.exit(main())
