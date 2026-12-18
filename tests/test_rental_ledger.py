from itertools import permutations
import pytest
from app.core.hashing import sha256_text
from app.domain.rental_ledger import Scenario, calculate, evidence

TEXT = ("01/01/2024 01/02/2024 01/03/2024 01/01/2025 31/12/2024 15/02/2024 16/02/2024 "
        "01/02/2023 02/02/2023 02/02/2024 02/01/2024 01/04/2024 02/04/2024 "
        "3.000,00 1.000,00 50,00 100,00 10,00 0,00 0,01 0,02 2% 1% 10% 1% ao dia 10% ao dia "
        "Rendimentos de poupança. Depreciação contratual de 10%. As partes acordam a compensação dos créditos vencidos.")
REF = dict(chunk="c", quote=TEXT)
CHUNKS = [dict(id="c", document_id="d", text=TEXT, sha256=sha256_text(TEXT))]
MANIFEST = dict(documents=[dict(id="d", admitted=True, sha256=sha256_text(TEXT))], chunks=CHUNKS)
POOL = evidence(MANIFEST, CHUNKS)


def item(kind, amount=10000, **kwargs):
    return dict(id=kind, kind=kind, description=kind, basis="contrato", status="comprovado",
                amount=amount, sources=[REF]) | kwargs


def scenario(*items):
    return Scenario(premise="Contrato vigente", tenant="claimant", items=items,
                    pending=[], offset_agreement=REF)


def run(*items):
    return calculate(scenario(*items), POOL)


deposit = item("caução", 300000, start="2024-01-01", rent=100000, income=5000)
payment = dict(id="p", amount=1000, day="2024-02-15", source=REF)
rent = item("aluguel", 100000, start="2024-02-01", end="2024-02-15", keys="2024-02-16",
            convention="calendário", allocation="locatário", payments=[payment])
repair = item("reparo", allocation="locatário", depreciation_bps=1000)


def test_example():
    results = [run(*p) for p in permutations([deposit, rent, repair])]
    assert all(r == results[0] for r in results)
    r = results[0]
    assert r["net"] == 245276 == r["credits"]-r["debits"]
    assert r["offset"] == 59724
    assert run(deposit | dict(income=0, payments=[payment | dict(amount=300000)]))["net"] == 0
    assert run(deposit | dict(amount=1000), repair)["net"] == -3000
    assert run(deposit | dict(income=None))["net"] is None
    assert run(deposit | dict(rent=1000))["net"] is None


@pytest.mark.parametrize("month,expected", [("2023-02",3571), ("2024-02",3448),
                                            ("2024-01",3226), ("2024-04",3333)])
def test_calendar(month, expected):
    assert run(rent | dict(start=month+"-01", end=month+"-01", keys=month+"-02",
                           payments=[]))["net"] == -expected


def test_penalty():
    fine = item("multa", 100000, start="2024-01-01", end="2024-12-31",
                keys="2024-03-01", allocation="locatário")
    assert run(fine)["net"] == -83607
    assert run(fine | dict(allocation="dispensa"))["net"] == 0
    assert run(fine | dict(keys="2023-02-01"))["net"] is None


def test_partial():
    for bad in [rent, rent | dict(id="b", amount=10000), repair | dict(sources=[]),
                repair | dict(amount=12345), repair | dict(status="contestado"),
                repair | dict(payments=[payment]), item("extraordinário", start="2024-02-01",
                end="2024-02-29", allocation="locatário")]:
        assert run(rent, bad)["net"] is None
    assert run(repair | dict(allocation="desgaste"))["net"] == 0
    assert run(repair | dict(amount=1, depreciation_bps=5000, sources=[]))["pending"]
    s = scenario(deposit, repair)
    s.offset_agreement = None
    assert calculate(s, POOL)["net"] is None
    assert calculate(s, {})["pending"]
    with pytest.raises(ValueError):
        run(item("crédito", 1.0))


def test_interest():
    credit = item("crédito", due="2024-02-01", through="2024-02-16",
                  interest_bps=100, interest_period="dia", fine_bps=200, payments=[payment])
    assert run(credit)["net"] == 9000 + 1400 + 90 + 200
    assert run(item("crédito", 1, due="2024-01-01", through="2024-02-01",
                    interest_bps=100, interest_period="dia", fine_bps=200, adjustment_bps=1000,
                    index="contratual"))["net"] == 1


def test_signed_flow(monkeypatch):
    from types import SimpleNamespace
    from app.agents import rental
    from app.core.manifest import build_process_manifest
    from app.core.signing import verify_signature
    from app.domain.decision_verifier import verify_decision
    from app.domain.frameworks import get_framework, RENTAL_EXIT
    from app.domain.rental_ledger import operative
    from app.reports.decision_record import _decision_section

    f = get_framework(RENTAL_EXIT)
    reading = rental.Reading(scenarios=[scenario(deposit)])
    monkeypatch.setattr(rental, "generate_structured", lambda **k: SimpleNamespace(
        effective_provider="test", effective_model="test", provider_response_id=None, parsed_output=reading))
    m = build_process_manifest(MANIFEST, f.lock_summary(), {}, [])
    assert verify_signature(m)
    memory = m["rental_memory"]
    ref = dict(document_id="d", document_sha256=sha256_text(TEXT), chunk_id="c",
               chunk_sha256=sha256_text(TEXT), quoted_text=TEXT, support_type="direct")
    rule = next(r for r in f.rules if r.id.endswith(":deposit"))
    raw = dict(rental_memory=memory, decision=operative(memory), outcome="claimant",
               framework_id=f.id, framework_version=f.version, confidence=1,
               material_findings=[dict(finding_id="dep", proposition="Caução paga",
                    status="established", evidence=[ref], confidence=1)],
               rule_applications=[dict(rule_id=rule.id, rule_version=rule.version,
                    findings_used=["dep"], application_reasoning="Há extrato", conclusion="Devolver")])

    def check(chunks=CHUNKS, **changes):
        return verify_decision(raw | changes, m, m["documents"], chunks, f)

    assert check().valid, check().errors
    assert _decision_section(dict(decision=raw), "decision")["rental_memory"] == memory
    assert not check(decision="Pagar R$ 999,00").valid
    assert not check(outcome="respondent").valid
    assert not check([CHUNKS[0] | dict(text="alterado")]).valid
    memory["scenarios"][0]["net"] = 42
    assert not check().valid
    assert not verify_signature(m)


def test_rounding_and_proof_guards():
    assert run(item("crédito", 1, due="2024-01-01", through="2024-01-02",
                    interest_bps=1000, interest_period="dia"))["net"] == 1
    pool = {"c": POOL["c"] | {"text": TEXT + " depreciação 50%"}}
    half = repair | dict(amount=1, depreciation_bps=5000,
                         sources=[REF | dict(quote=pool["c"]["text"])])
    assert calculate(scenario(half), pool)["net"] == -1
    assert run(repair | dict(status="estimado"))["net"] is None
    assert run(deposit | dict(keys="2023-02-01"))["net"] is None
    assert run(rent | dict(convention="30"))["net"] is None
    assert run(rent | dict(convention="integral"))["net"] is None
    assert run(repair | dict(sources=[REF, dict(chunk="missing", quote="10")]))["pending"]
    with pytest.raises(ValueError):
        run(rent | dict(start=0))
    for day in range(1, 29):
        quote = TEXT
        span = rent | dict(end=f"2024-02-{day:02}", keys="2024-03-01",
                           sources=[REF | dict(quote=quote)])
        r = calculate(scenario(span), {"c": POOL["c"] | {"text": quote}})
        assert r["net"] == r["payments"] - r["gross_debits"]
        assert abs(29*r["gross_debits"]-day*100000) <= 14


def test_document_duplicate_and_alternatives():
    from app.domain.rental_ledger import operative
    pool = POOL | {"copy": POOL["c"] | dict(id="copy", document_id="dup")}
    dup = repair | dict(id="copy", sources=[REF | dict(chunk="copy")])
    assert calculate(scenario(repair, dup), pool)["net"] is None
    assert operative({"scenarios": [run(deposit), run(repair)]}) is None
    assert run(deposit)["sha256"] != run(deposit | dict(income=0))["sha256"]


# Textos como aparecem em contratos: só o que está escrito precisa constar do trecho.
def real(text, **fields):
    chunks = [dict(id="r", document_id="dr", text=text, sha256=sha256_text(text))]
    pool = evidence(dict(documents=[dict(id="dr", admitted=True, sha256=sha256_text(text))],
                         chunks=chunks), chunks)
    entry = dict(id="x", description="x", basis="contrato", status="comprovado",
                 sources=[dict(chunk="r", quote=text)]) | fields
    return calculate(Scenario(premise="p", tenant="claimant", items=[entry], pending=[]), pool)


def test_interest_requires_written_period():
    text = ("Aluguel mensal de R$ 1.000,00, vencimento todo dia 05. Juros de mora de 1% ao mês "
            "e multa de 10%. Chaves entregues em 01/04/2024. Débito apurado até 05/04/2024.")
    march = dict(kind="aluguel", amount=100000, start="2024-03-01", end="2024-03-31",
                 keys="2024-04-01", convention="integral", allocation="locatário",
                 due="2024-03-05", through="2024-04-05", fine_bps=1000)
    # 31 dias × 1% / 30 sobre R$ 1.000,00 = R$ 10,33; multa R$ 100,00
    assert real(text, interest_bps=100, interest_period="mês", **march)["net"] == -111033
    # "1%" escrito ao mês não serve como 1% ao dia
    assert real(text, interest_bps=100, interest_period="dia", **march)["net"] is None
    assert real(text, interest_bps=100, **march)["net"] is None
    assert real(text.replace("1% ao mês", "1% (um por cento) a.m."), interest_bps=100,
                interest_period="mês", **march)["net"] == -111033
    assert real(text.replace("dia 05", "dia 10"), interest_bps=100,
                interest_period="mês", **march)["net"] is None


def test_penalty_uses_written_term():
    text = ("Prazo de 12 (doze) meses, de 01/01/2024 a 31/12/2024. Multa de R$ 3.000,00 "
            "proporcional. Chaves entregues em 01/07/2024.")
    fine = dict(kind="multa", amount=300000, start="2024-01-01", keys="2024-07-01",
                allocation="locatário")
    # 184 dias restantes de 366
    assert real(text, end="2024-12-31", **fine)["net"] == -150820
    assert real(text, months=12, **fine)["net"] == -150820
    assert real(text, end="2025-01-01", **fine)["net"] is None
    assert real(text, end="2024-12-31", months=12, **fine)["net"] is None
    assert real(text, months=24, **fine)["net"] is None


def test_prorated_rent_without_written_period():
    text = "Aluguel mensal de R$ 1.000,00, vencimento dia 05. Chaves entregues em 16/03/2024."
    rent = dict(kind="aluguel", amount=100000, start="2024-03-01", keys="2024-03-16",
                convention="calendário", allocation="locatário")
    assert real(text, end="2024-03-15", **rent)["net"] == -48387
    assert real(text, end="2024-03-16", **rent)["net"] is None
    assert real(text, **(rent | dict(start="2024-03-10", end="2024-04-05")))["net"] is None


def test_previous_version_is_refused():
    from app.domain.rental_ledger import same_version
    same_version({"scenarios": [run(deposit)]})
    with pytest.raises(ValueError, match="locacao-1"):
        same_version({"scenarios": [run(deposit) | {"version": "locacao-1"}]})


def test_derived_charge_periods_stop_at_keys():
    text = "Conta de água de R$ 80,00. Chaves entregues em 16/03/2024."
    water = dict(kind="água", amount=8000, convention="integral", allocation="locatário")
    assert real(text, start="2024-02-10", end="2024-03-11", keys="2024-03-16", **water)["net"] == -8000
    assert real(text, start="2024-04-01", end="2024-04-30", keys="2024-03-16", **water)["net"] is None
    assert real(text, start="2024-03-01", end="2024-03-16", keys="2024-03-16", **water)["net"] is None
    assert real(text, start="2024-02-10", end="2024-03-11", **water)["net"] is None


def test_due_day_only_for_monthly_competence():
    text = ("Aluguel de R$ 1.000,00 com vencimento no dia 05/03/2024. Juros de 1% ao mês. "
            "Chaves entregues em 01/04/2024. Débito apurado até 05/04/2024.")
    march = dict(kind="aluguel", amount=100000, start="2024-03-01", end="2024-03-31",
                 keys="2024-04-01", convention="integral", allocation="locatário",
                 through="2024-04-05", interest_bps=100, interest_period="mês")
    assert real(text, due="2024-03-05", **march)["net"] == -101033
    assert real(text, due="2024-04-05", **march)["net"] is None
    monthly = text.replace("no dia 05/03/2024", "todo dia 05")
    assert real(monthly, due="2024-03-05", **march)["net"] == -101033
    assert real(monthly, due="2024-05-05", **march)["net"] is None
    assert real(text.replace("no dia 05/03/2024", "no dia 05 de março"),
                due="2024-03-05", **march)["net"] is None


def test_split_quotes_do_not_form_a_rate():
    first, second = "Juros de mora de 1%", "ao mês sobre R$ 100,00 vencido em 01/02/2024 até 01/03/2024."
    text = first + " (ver cláusula) " + second
    chunks = [dict(id="r", document_id="dr", text=text, sha256=sha256_text(text))]
    pool = evidence(dict(documents=[dict(id="dr", admitted=True, sha256=sha256_text(text))],
                         chunks=chunks), chunks)
    entry = dict(id="x", kind="crédito", description="x", basis="contrato", status="comprovado",
                 amount=10000, due="2024-02-01", through="2024-03-01", interest_bps=100,
                 interest_period="mês", sources=[dict(chunk="r", quote=first), dict(chunk="r", quote=second)])
    result = calculate(Scenario(premise="p", tenant="claimant", items=[entry], pending=[]), pool)
    assert result["net"] is None
