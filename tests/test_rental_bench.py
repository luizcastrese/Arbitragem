"""A base sintética confere com o motor, e a pontuação pega cada tipo de erro."""
import copy
import re

import pytest

from app.agents.rental import extract
from app.llm.fake_provider import FakeProvider
from app.llm.registry import set_provider_override
from evals.rental_bench.cases import CATEGORIES, build_cases, dataset_sha256
from evals.rental_bench.scoring import manifest_for, score_case, stability, summarize

CASES = build_cases()
POLICY = {"extractor": {"provider": "fake", "model": "teste/leitor", "alternates": []}}


def answer(case, scenarios=None):
    manifest, data = manifest_for(case, POLICY)
    set_provider_override(FakeProvider({"extractor": {"scenarios": scenarios or [case.golden]}}))
    try:
        return extract(manifest, data)
    finally:
        set_provider_override(None)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_reference_reading_reaches_the_expected_balance(case):
    row = score_case(case, memory := answer(case))
    assert row["outcome"] == "correct", (case.expected, [(s["net"], s["pending"]) for s in memory["scenarios"]])
    assert row["exact"]
    assert row["citations"]["literal"] == row["citations"]["total"]


def pick(category, split="dev"):
    return next(c for c in CASES if c.category == category and c.split == split)


def test_dataset_covers_the_specified_situations_without_leaking_between_splits():
    assert len(CATEGORIES) == 22 and len(CASES) == 88
    # Toda linha com valor ou data, e todo contrato, é exclusivo da sua partição.
    lines = {s: {line for c in CASES if c.split == s for name, t in c.documents for line in t.split("\n")
                 if name != "contrato" and re.search(r"\d,\d\d|20\d\d", line)} for s in ("dev", "validation", "test")}
    contracts = {s: {t for c in CASES if c.split == s for name, t in c.documents if name == "contrato"} for s in lines}
    for a, b in (("dev", "validation"), ("dev", "test"), ("validation", "test")):
        assert not lines[a] & lines[b] and not contracts[a] & contracts[b]
    assert dataset_sha256() == dataset_sha256()


def test_wrong_allocation_is_critical_and_unneeded_doubt_is_minor():
    case = pick("retencao_parcial")
    wrong = copy.deepcopy(case.golden)
    wrong["items"][-1]["allocation"] = "desgaste"
    assert score_case(case, answer(case, [wrong]))["outcome"] == "critical"
    timid = copy.deepcopy(case.golden)
    timid["pending"] = ["Tenho dúvida"]
    assert score_case(case, answer(case, [timid]))["outcome"] == "minor"


def test_closing_a_contested_case_is_critical():
    case = pick("vistorias_contraditorias")
    sure = copy.deepcopy(case.golden)
    sure["pending"] = []
    for item in sure["items"]:
        item["status"] = "comprovado"
    row = score_case(case, answer(case, [sure]))
    assert row["outcome"] == "critical" and not row["contested_flagged"]


def test_invented_citation_and_value_are_measured():
    case = pick("retencao_parcial")
    bad = copy.deepcopy(case.golden)
    bad["items"][-1]["sources"][0]["quote"] = "frase que não existe no documento"
    bad["items"][0]["amount"] += 100
    row = score_case(case, answer(case, [bad]))
    assert row["citations"]["literal"] < row["citations"]["total"]
    assert row["wrong_values"] == 1 and row["outcome"] == "minor"


def test_summary_leaves_unmeasured_values_empty():
    case = pick("iptu")
    rows = [score_case(case, answer(case))]
    summary = summarize(rows)
    assert summary["extraction"]["f1"] == 1.0
    assert summary["operation"]["cost_usd_mean"] is None and summary["traceability"]["relevance"] is None
    assert stability([rows]) is None and stability([rows, rows]) == 1.0


@pytest.mark.parametrize("arguments", [["--live", "--split", "dev"], ["--simulate", "--save"]])
def test_runner_refuses_spending_without_a_ceiling_and_saving_simulations(arguments, monkeypatch):
    from app.core.config import get_settings
    from evals.rental_bench import run

    monkeypatch.setenv("OPENROUTER_API_KEY", "teste")
    get_settings.cache_clear()
    monkeypatch.setattr(run, "live_prices", lambda models: {m: {"prompt": 1.0, "completion": 1.0} for m in models})
    try:
        with pytest.raises(SystemExit):
            run.main(arguments)
    finally:
        get_settings.cache_clear()


def test_simulated_strategies_run_end_to_end(tmp_path):
    from evals.rental_bench import run

    output = tmp_path / "r.json"
    assert run.main(["--simulate", "--strategies", "--split", "dev", "--output", str(output)]) == 0
    report = __import__("json").loads(output.read_text())
    assert report["origin"] == "simulado" and set(report["strategies"]) == set("ABCD")
