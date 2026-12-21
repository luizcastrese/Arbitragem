"""Proposta revisada depois das contestações e termo final em PDF.

Dados fictícios: nenhum nome, documento ou valor de pessoa real.
"""
from types import SimpleNamespace

import pymupdf

from app.agents import rental
from app.domain.frameworks import RENTAL_EXIT
from test_api import (CASE_CREDENTIALS, accept_procedure, actor_headers, client,  # noqa: F401
                      complete_contradictory, declare_submissions_ready)
from test_rental_dispute import TEXT, _find, _line, _open, _say


def _single(chunk):
    source = [dict(chunk=chunk, quote=TEXT)]
    deposit = dict(id="caucao", kind="caução", description="Caução em dinheiro", basis="Contrato",
                   status="comprovado", amount=600000, start="2024-01-01", income=38240,
                   rent=200000, sources=source)
    door = dict(id="porta", kind="reparo", description="Reparo da porta", basis="Vistorias",
                status="comprovado", amount=42000, allocation="locatário", sources=source)
    return rental.Reading.model_validate({"scenarios": [
        dict(premise="Dano imputável ao locatário", tenant="claimant", pending=[],
             offset_agreement=dict(chunk=chunk, quote="acordam a compensação"), items=[deposit, door]),
    ]})


def _open_single(client, monkeypatch):
    def extract(user_payload, **kwargs):
        chunk = next(iter(user_payload["chunks"]))
        return SimpleNamespace(parsed_output=_single(chunk), effective_provider="test",
                               effective_model="fixture", provider_response_id=None)

    monkeypatch.setattr(rental, "generate_structured", extract)
    response = client.post("/cases", json=dict(title="Acerto de saída", claimant="Locatária Fictícia",
                                               respondent="Locador Fictício", matter_framework_id=RENTAL_EXIT))
    assert response.status_code == 201, response.text
    key = response.json()["id"]
    CASE_CREDENTIALS[key] = response.json()["access_credentials"]
    accept_procedure(client, key)
    doc = client.post(f"/cases/{key}/documents/text", headers=actor_headers(key, "claimant"),
                      json=dict(name="contrato-ficticio.txt", content=TEXT, submitted_by="claimant",
                                material_type="evidence", purpose="Caução, aluguel e reparo"))
    assert doc.status_code == 201, doc.text
    complete_contradictory(client, key, doc.json()["document"]["id"])
    declare_submissions_ready(client, key)
    return key


def _revise(client, key, party="claimant"):
    return client.post(f"/cases/{key}/rental/revised-proposal", headers=actor_headers(key, party), json={})


def _pdf_text(content):
    document = pymupdf.open("pdf", content)
    return document, "\n".join(page.get_text() for page in document)


def test_contest_does_not_recalculate_and_revised_proposal_drops_contested_lines(client, monkeypatch):
    key = _open_single(client, monkeypatch)
    before = client.get(f"/cases/{key}").json()["locked_manifest"]
    view = client.get(f"/cases/{key}/rental/dispute").json()
    assert view["scenarios"][0]["net"] == 638240 - 42000

    # Sem contestação, não há o que revisar.
    nothing = _revise(client, key)
    assert nothing.status_code == 422
    assert "Nenhum lançamento" in nothing.json()["detail"]

    contested = _say(client, key, "claimant", stance="contesta", scope="lancamento",
                     text="A porta já estava assim na vistoria de entrada.", **_line(view, 0, "porta"))
    assert contested.status_code == 201, contested.text
    # Contestar não mexe na memória: o saldo continua o mesmo.
    assert contested.json()["scenarios"][0]["net"] == 638240 - 42000
    assert _find(contested.json(), 0, "porta")["position"] == "contestado"

    response = _revise(client, key, "respondent")
    assert response.status_code == 201, response.text
    revised = response.json()
    assert revised["kind"] == "rental_revision"
    revision = revised["rental_revision"]
    assert revision["base_net"] == 596240 and revision["revised_net"] == 638240
    assert [item["id"] for item in revision["excluded_lines"]] == ["porta"]
    assert revision["requested_by"] == "respondent"
    term = revised["possible_terms"][0]
    assert "Proposta revisada" in term and "R$ 6.382,40" in term and "porta" in term
    assert "fora deste acordo" in term

    case = client.get(f"/cases/{key}").json()
    assert case["locked_manifest"] == before  # a memória travada não muda
    assert case["conciliation_rounds"][-1]["round_number"] == revised["round_number"]
    assert any(item.endswith(":composicao") for item in case["steward"]["waiting_on"])

    # Pedir de novo com as mesmas contestações não cria outra rodada igual.
    again = _revise(client, key)
    assert again.status_code == 409


def test_revised_proposal_needs_a_single_scenario_and_a_party(client, monkeypatch):
    key, _ = _open(client, monkeypatch)  # dois cenários alternativos
    view = client.get(f"/cases/{key}/rental/dispute").json()
    _say(client, key, "claimant", stance="contesta", scope="lancamento",
         text="Não reconheço este valor de reparo.", **_line(view, 0, "porta"))
    response = _revise(client, key)
    assert response.status_code == 422
    assert "cenários alternativos" in response.json()["detail"]
    outsider = client.post(f"/cases/{key}/rental/revised-proposal", json={})
    assert outsider.status_code in (401, 403)


def test_agreement_on_revised_proposal_produces_the_final_pdf(client, monkeypatch):
    key = _open_single(client, monkeypatch)
    view = client.get(f"/cases/{key}/rental/dispute").json()
    for party in ("claimant", "respondent"):
        _say(client, key, party, stance="concorda", scope="lancamento", **_line(view, 0, "caucao"))
    _say(client, key, "claimant", stance="contesta", scope="lancamento",
         text="A porta já estava assim na vistoria de entrada.", **_line(view, 0, "porta"))
    revised = _revise(client, key).json()
    number = revised["round_number"]

    assert client.get(f"/cases/{key}/decision-record.pdf",
                      headers=actor_headers(key, "claimant")).status_code == 404
    for party in ("claimant", "respondent"):
        accepted = client.post(f"/cases/{key}/conciliation/{number}/agreement",
                               headers=actor_headers(key, party), json={"party": party, "accepted": True})
        assert accepted.status_code == 200, accepted.text
    assert accepted.json()["complete"] is True

    case = client.get(f"/cases/{key}").json()
    record = case["decision_record"]
    assert record["outcome"]["kind"] == "agreement"
    assert record["agreement"]["revision"]["revised_net"] == 638240
    assert client.post("/decision-records/verify", json={"record": record}).json()["valid"] is True

    response = client.get(f"/cases/{key}/decision-record.pdf", headers=actor_headers(key, "claimant"))
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert "termo-de-acordo" in response.headers["content-disposition"]
    document, text = _pdf_text(response.content)
    assert abs(document[0].rect.width - pymupdf.paper_rect("a5").width) < 1  # formato de celular
    flat = " ".join(text.split())
    assert "Termo de acordo" in flat
    assert "Resumo do saldo" in flat
    assert "Locador Fictício (locador) paga R$ 6.382,40 a Locatária Fictícia (locatário)" in flat
    assert "Acordado pelas duas partes" in flat and "Contestado" in flat
    assert "fora deste acordo" in flat
    assert flat.count("Aceitou a proposta em") == 2
    assert "horário de Brasília" in flat
    assert "Assinatura de Locatária Fictícia" in flat and "Assinatura de Locador Fictício" in flat
    assert record["record_hash"] in flat.replace(" ", "") or record["record_hash"][:16] in flat
    assert "{'" not in flat
    # As outras saídas continuam disponíveis.
    assert client.get(f"/cases/{key}/decision-record.docx", headers=actor_headers(key, "claimant")).status_code == 200
    assert client.get(f"/cases/{key}/decision-record", headers=actor_headers(key, "claimant")).status_code == 200
    # Depois do acordo, nem manifestação nem nova revisão.
    assert _revise(client, key).status_code == 409


def test_closure_without_agreement_produces_the_closing_pdf(client, monkeypatch):
    key = _open_single(client, monkeypatch)
    view = client.get(f"/cases/{key}/rental/dispute").json()
    _say(client, key, "claimant", stance="contesta", scope="interpretacao",
         text="A porta tem desgaste natural do uso.", **_line(view, 0, "porta"))
    response = client.post(f"/cases/{key}/withdraw-to-court",
                           json={"party": "respondent", "reason": "Prefiro levar ao juizado."},
                           headers=actor_headers(key, "respondent"))
    assert response.status_code == 200, response.text
    pdf = client.get(f"/cases/{key}/decision-record.pdf", headers=actor_headers(key, "respondent"))
    assert pdf.status_code == 200
    assert "termo-de-encerramento" in pdf.headers["content-disposition"]
    _, text = _pdf_text(pdf.content)
    flat = " ".join(text.split())
    assert "Termo de encerramento sem acordo" in flat
    assert "Optou pela via judicial em" in flat
    assert "Contestado" in flat and "Sem manifestação das duas partes" in flat
    assert "Assinatura de Locador Fictício" in flat


def test_final_pdf_is_restricted_to_case_members(client, monkeypatch):
    from dataclasses import replace

    from app.api import context
    from test_api import register_user

    key = _open_single(client, monkeypatch)
    client.post(f"/cases/{key}/withdraw-to-court", json={"party": "claimant", "reason": "Vou ao juizado."},
                headers=actor_headers(key, "claimant"))
    monkeypatch.setattr(context, "settings", replace(context.settings, app_env="production", auth_required=True))
    assert client.get(f"/cases/{key}/decision-record.pdf").status_code == 401
    outsider = register_user(client, "Pessoa Fictícia", "ficticia@example.com")
    denied = client.get(f"/cases/{key}/decision-record.pdf", headers={"X-Session-Token": outsider["session_token"]})
    assert denied.status_code == 403


def test_final_pdf_never_drops_content_at_page_breaks():
    """Quebras de página em qualquer ponto não podem engolir texto.

    O motor de layout já perdeu blocos inteiros (a assinatura de uma parte, a
    natureza do documento) quando um bloco se partia entre páginas. Varia o
    tamanho do conteúdo para a quebra cair em cada seção.
    """
    from app.reports.decision_record_pdf import build_decision_record_pdf

    for count in range(0, 40, 3):
        lines = [dict(id=f"item{i}", label="reparo", side="débito", status="comprovado", result=1000 + i,
                      display=f"R$ {10 + i},00", position="contestado" if i % 2 else "incontroverso",
                      position_label="", contested_scopes=["fato"] if i % 2 else [], issue=None)
                 for i in range(count)]
        record = {
            "case_id": "caso", "case_title": "Acerto de saída", "record_number": 1, "record_hash": "ab" * 32,
            "issued_at_utc": "2026-12-21T12:00:00+00:00", "signature_algorithm": "HMAC-SHA256",
            "parties": {party: {"name": name, "consent": {"accepted_at": "2026-12-20T12:00:00+00:00"}}
                        for party, name in (("claimant", "Locatária Fictícia"), ("respondent", "Locador Fictício"))},
            "outcome": {"kind": "agreement", "conclusion_label": "Acordo", "summary": "Acordo entre as partes."},
            "agreement": {"round_number": 2, "terms": ["Termo único."],
                          "accepted_at": {"claimant": "2026-12-21T11:00:00+00:00",
                                          "respondent": "2026-12-21T11:30:00+00:00"},
                          "rental_memory": {"scenarios": [{"tenant": "claimant", "net": 1000, "credits": 2000,
                                                          "debits": 1000, "premise": "Única", "lines": lines,
                                                          "pending": []}]}},
            "rental_dispute": {"scenarios": [{"index": 0, "premise": "Única", "lines": lines,
                                              "roles": {"claimant": "locatário", "respondent": "locador"},
                                              "uncontested_balance": 0}]},
            "legal_effect": {"instrument_label": "Termo de acordo", "next_steps": ["Pagar em 10 dias."]},
            "legal_notice": "Natureza do documento.",
        }
        content = build_decision_record_pdf(record).getvalue()
        text = " ".join(" ".join(page.get_text() for page in pymupdf.open("pdf", content)).split())
        text = text.replace("\ufb01", "fi")
        for expected in ("Resumo do saldo", "Termos aceitos", "Assinatura de Locatária Fictícia",
                         "Assinatura de Locador Fictício", "Próximos passos", "Natureza deste documento",
                         "Autenticidade", "ab" * 32, *(f"item{i} " for i in range(count))):
            assert expected in text + " ", (count, expected)
        assert text.count("Aceitou a proposta em") == 2, count


def test_ai_round_never_overwrites_a_round_added_while_it_was_generated(client, monkeypatch):
    """A rodada da IA é gerada com uma foto das rodadas anteriores. Se outra
    rodada entrar nesse meio tempo, a da IA é descartada, não sobrescreve."""
    import json

    from app.api.routes import stages
    from app.db.repository import get_case
    from app.db.session import get_db
    from app.main import app
    from test_api import steward_headers

    key = _open_single(client, monkeypatch)
    view = client.get(f"/cases/{key}/rental/dispute").json()
    _say(client, key, "claimant", stance="contesta", scope="lancamento",
         text="A porta já estava assim na vistoria de entrada.", **_line(view, 0, "porta"))
    original = stages.assess_conciliation

    def slow_round(context, round_number):
        db = next(app.dependency_overrides[get_db]())
        case = get_case(db, key)
        rounds = json.loads(case.conciliation_json or "[]")
        case.conciliation_json = json.dumps([*rounds, {"round_number": len(rounds) + 1, "kind": "rental_revision",
                                                       "possible_terms": ["Proposta revisada."]}])
        db.commit()
        return original(context, round_number)

    monkeypatch.setattr(stages, "assess_conciliation", slow_round)
    result = client.post(f"/cases/{key}/conciliation?wait=120", headers=steward_headers())
    assert result.status_code == 200, result.text
    rounds = client.get(f"/cases/{key}").json()["conciliation_rounds"]
    assert [r["round_number"] for r in rounds] == [1]
    assert rounds[0]["kind"] == "rental_revision"
