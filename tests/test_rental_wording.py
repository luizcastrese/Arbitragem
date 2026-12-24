"""A conta fecha com a redação comum dos contratos e com a autorização das duas
partes quando falta cláusula. Dados fictícios."""
import re
from datetime import date
from types import SimpleNamespace

import pytest

from app.agents import rental
from app.core.hashing import sha256_text
from app.domain.frameworks import RENTAL_EXIT
from app.domain.rental_dispute import OFFSET_STATEMENT
from app.domain.rental_ledger import allows_offset, money, written
from app.rental_replay import replay
from test_api import (CASE_CREDENTIALS, accept_procedure, actor_headers, client,  # noqa: F401
                      complete_contradictory, declare_submissions_ready, steward_headers)

TEXT = ("Caução de R$ 6.000 paga em 10 de janeiro de 2023. Aluguel de R$ 2.000. "
        "Rendimentos da poupança: R$ 382,40. Reparo da porta: R$ 420,00.")
SHA = sha256_text(OFFSET_STATEMENT)


@pytest.mark.parametrize("quote", [
    "Admitida a compensação dos créditos vencidos.",
    "Poderá o LOCADOR descontar da caução os débitos do LOCATÁRIO.",
    "Os danos serão abatidos da caução.",
    "O LOCADOR poderá abater da garantia os valores devidos.",
    "A caução será restituída, deduzidos os débitos existentes.",
    "A caução poderá ser utilizada para quitar débitos do LOCATÁRIO.",
    "Caso o LOCATÁRIO não pague os encargos, o valor será descontado da caução.",
    "A caução não será devolvida integralmente, descontando-se os débitos.",
])
def test_common_offset_clauses(quote):
    assert allows_offset(quote)


@pytest.mark.parametrize("quote", [
    "Desconto de pontualidade de 10% no aluguel.",
    "Haverá desconto de 10% para quem pagar em dia, além da caução.",
    "A caução será devolvida em 30 dias.",
    "É vedada a compensação entre aluguéis e caução.",
    "A caução não poderá ser utilizada para pagamento de aluguéis.",
    "O LOCADOR não poderá descontar da caução os débitos.",
    "Não será permitida a compensação da caução com aluguéis.",
])
def test_other_clauses_do_not_authorize(quote):
    assert not allows_offset(quote)


@pytest.mark.parametrize("text", [
    "10/01/2023", "10/1/2023", "10.01.2023", "10-01-2023", "10/01/23", "2023-01-10",
    "10 de janeiro de 2023", "10 (dez) de Janeiro de 2.023", "em 10/01/2023."])
def test_dates_as_written(text):
    assert written(date(2023, 1, 10), text)


def test_dates_do_not_match_neighbours():
    assert written(date(2023, 1, 1), "1º de janeiro de 2023")
    assert written(date(2023, 3, 1), "1 de marco de 2023")
    for text in ("01/10/2023", "110/01/2023", "10/01/2024", "10/01", "10 de janeiro", "10/01/230", "10 de junho de 2023"):
        assert not written(date(2023, 1, 10), text), text


@pytest.mark.parametrize("value,text,ok", [
    (600000, "R$ 6.000", True), (600000, "R$6000.", True), (600000, "R$ 6.000,00", True),
    (600000, "6.000 (seis mil) reais", True), (600000, "R$ 6.000 (seis mil reais)", True),
    (600000, "6.000,00", True),
    (600000, "6.000", False), (600000, "R$ 6.000,50", False), (600000, "R$ 6.000.000", False),
    (600000, "R$ 16.000", False), (600, "R$ 6 mil", False), (600, "R$ 6 (seis) mil", False),
    (600, "R$ 6.000", False), (600050, "R$ 6.000", False), (600050, "R$ 6.000,50", True),
    (1000, "10 %", False), (1000, "R$ 10%", False),
])
def test_amounts_as_written(value, text, ok):
    assert bool(re.search(money(value), text, re.I)) is ok


def _case(client):
    response = client.post("/cases", json=dict(title="Acerto", claimant="Ana", respondent="Luís",
                                               matter_framework_id=RENTAL_EXIT, tenant_party="claimant"))
    CASE_CREDENTIALS[response.json()["id"]] = response.json()["access_credentials"]
    return response.json()["id"]


def _authorize(client, key, party, authorized=True, sha=SHA):
    return client.post(f"/cases/{key}/rental/offset", headers=actor_headers(key, party),
                       json=dict(party=party, authorized=authorized, statement_sha256=sha))


def _lock(client, monkeypatch, key, clause=""):
    text = f"{TEXT} {clause}".strip()

    def extract(user_payload, **kwargs):
        chunk = next(iter(user_payload["chunks"]))
        source = [dict(chunk=chunk, quote=text)]
        output = rental.Reading.model_validate({"scenarios": [dict(
            premise="Contrato", tenant="claimant", pending=[],
            offset_agreement=dict(chunk=chunk, quote=clause) if clause else None,
            items=[dict(id="caucao", kind="caução", description="c", basis="Contrato", status="comprovado",
                        amount=600000, start="2023-01-10", rent=200000, income=38240, sources=source),
                   dict(id="porta", kind="reparo", description="r", basis="Vistorias", status="comprovado",
                        amount=42000, allocation="locatário", sources=source)])]})
        return SimpleNamespace(parsed_output=output, effective_provider="test",
                               effective_model="fixture", provider_response_id=None)

    monkeypatch.setattr(rental, "generate_structured", extract)
    doc = client.post(f"/cases/{key}/documents/text", headers=actor_headers(key, "claimant"),
                      json=dict(name="contrato.txt", content=text, submitted_by="claimant",
                                material_type="evidence", purpose="Caução"))
    complete_contradictory(client, key, doc.json()["document"]["id"])
    declare_submissions_ready(client, key)
    saved = client.get(f"/cases/{key}").json()
    [scenario] = saved["locked_manifest"]["rental_memory"]["scenarios"]
    return saved, scenario


def test_everyday_wording_reaches_a_proposal(client, monkeypatch):
    key = _case(client)
    accept_procedure(client, key)
    saved, scenario = _lock(client, monkeypatch, key, "Poderá o LOCADOR descontar da caução os débitos.")
    assert scenario["pending"] == [] and scenario["net"] == 596240
    assert replay(saved)[0]["net"] == 596240


@pytest.mark.parametrize("parties,net", [((), None), (("claimant",), None), (("claimant", "respondent"), 596240)])
def test_without_clause_only_both_authorizations_close_the_account(client, monkeypatch, parties, net):
    key = _case(client)
    accept_procedure(client, key)
    for party in parties:
        response = _authorize(client, key, party)
        assert response.status_code == 200, response.text
        assert response.json()["offset"]["authorized"][party]
    saved, scenario = _lock(client, monkeypatch, key)
    assert scenario["net"] == net and bool(scenario["pending"]) is (net is None)
    if net is not None:
        assert scenario["agreement"]["parties"]["respondent"]["statement"] == OFFSET_STATEMENT
        assert replay(saved)[0]["net"] == net
        assert client.get(f"/cases/{key}/manifest/verify").json()["valid"]
        assert client.get(f"/cases/{key}/audit").json()["valid"]
        # A autorização faz parte do que foi travado.
        saved["locked_manifest"]["pathway"]["offset_authorization"].pop("claimant")
        with pytest.raises(ValueError):
            replay(saved)
    assert _authorize(client, key, "claimant", False).status_code == 409


def test_authorization_rules(client):
    key = _case(client)
    assert _authorize(client, key, "claimant").status_code == 409  # ainda não aderiu
    accept_procedure(client, key)
    assert _authorize(client, key, "claimant", sha="0" * 64).status_code == 409
    wrong = client.post(f"/cases/{key}/rental/offset", headers=actor_headers(key, "respondent"),
                        json=dict(party="claimant", authorized=True, statement_sha256=SHA))
    assert wrong.status_code == 403
    authorized = lambda: client.get(f"/cases/{key}/rental/dispute").json()["offset"]["authorized"]  # noqa: E731
    for party in ("claimant", "respondent"):
        assert _authorize(client, key, party).status_code == 200
    assert authorized() == {"claimant": True, "respondent": True}
    assert _authorize(client, key, "respondent", False).status_code == 200
    assert authorized() == {"claimant": True, "respondent": False}
    # Retirar a participação, ou perdê-la na troca de papéis, leva a autorização junto.
    _authorize(client, key, "respondent")
    client.post(f"/cases/{key}/rental/roles", headers=actor_headers(key, "claimant"),
                json=dict(party="claimant", tenant_party="respondent"))
    assert authorized() == {"claimant": True, "respondent": False}
    client.post(f"/cases/{key}/consent", headers=actor_headers(key, "claimant"),
                json=dict(party="claimant", accepted=False))
    assert authorized() == {"claimant": False, "respondent": False}


def test_authorization_only_in_rental_cases(client):
    other = client.post("/cases", json=dict(title="Serviço", claimant="Ana", respondent="Luís")).json()
    CASE_CREDENTIALS[other["id"]] = other["access_credentials"]
    assert _authorize(client, other["id"], "claimant").status_code == 409


def test_final_documents_record_the_authorization(client, monkeypatch):
    from io import BytesIO

    import pymupdf
    from docx import Document

    key = _case(client)
    accept_procedure(client, key)
    for party in ("claimant", "respondent"):
        _authorize(client, key, party)
    _lock(client, monkeypatch, key)
    round_ = client.post(f"/cases/{key}/conciliation?wait=120", headers=steward_headers()).json()
    assert "5.962,40" in round_["possible_terms"][0]
    for party in ("claimant", "respondent"):
        response = client.post(f"/cases/{key}/conciliation/1/agreement", headers=actor_headers(key, party),
                               json=dict(party=party, accepted=True))
        assert response.status_code == 200, response.text
    pdf = client.get(f"/cases/{key}/decision-record.pdf", headers=actor_headers(key, "claimant"))
    text = " ".join(" ".join(page.get_text() for page in pymupdf.open("pdf", pdf.content)).split())
    assert "autorizado pelas duas partes" in text
    docx = client.get(f"/cases/{key}/decision-record.docx", headers=actor_headers(key, "claimant"))
    assert docx.status_code == 200
    body = "\n".join(p.text for p in Document(BytesIO(docx.content)).paragraphs)
    assert "Desconto na caução autorizado por Ana" in body and OFFSET_STATEMENT in body
