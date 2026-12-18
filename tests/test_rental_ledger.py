from itertools import permutations
import pytest
from app.core.hashing import sha256_text
from app.domain.rental_ledger import Scenario, calculate, evidence

TEXT = ("01/01/2024 01/02/2024 01/03/2024 01/01/2025 15/02/2024 16/02/2024 "
        "01/02/2023 02/02/2023 02/02/2024 02/01/2024 01/04/2024 02/04/2024 "
        "3.000,00 1.000,00 50,00 100,00 10,00 0,00 0,01 0,02 2% 1% 10% "
        "As partes acordam a compensação dos créditos vencidos.")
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
rent = item("aluguel", 100000, start="2024-02-01", end="2024-02-16", keys="2024-02-16",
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
    assert run(rent | dict(start=month+"-01", end=month+"-02", keys=month+"-02",
                           payments=[]))["net"] == -expected


def test_penalty():
    fine = item("multa", 100000, start="2024-01-01", end="2025-01-01",
                keys="2024-03-01", allocation="locatário")
    assert run(fine)["net"] == -83607
    assert run(fine | dict(allocation="dispensa"))["net"] == 0
    assert run(fine | dict(keys="2023-02-01"))["net"] is None


def test_partial():
    for bad in [rent, rent | dict(id="b", amount=10000), repair | dict(sources=[]),
                repair | dict(amount=12345), repair | dict(status="contestado"),
                repair | dict(payments=[payment]), item("extraordinário", start="2024-02-01",
                end="2024-03-01", allocation="locatário")]:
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
                  daily_bps=100, fine_bps=200, payments=[payment])
    assert run(credit)["net"] == 9000 + 1400 + 90 + 200
    assert run(item("crédito", 1, due="2024-01-01", through="2024-02-01",
                    daily_bps=100, fine_bps=200, adjustment_bps=1000, index="contratual"))["net"] == 1
