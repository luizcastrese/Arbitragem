"""Manifestações por lançamento, checklist documental e visão consolidada.

Dados fictícios: nenhum nome, documento ou valor de pessoa real.
"""
from dataclasses import replace
from types import SimpleNamespace

import pytest

from app.agents import rental
from app.api import context
from app.domain.frameworks import RENTAL_EXIT
from test_api import (CASE_CREDENTIALS, accept_procedure, actor_headers, client,  # noqa: F401
                      complete_contradictory, create_case, declare_submissions_ready,
                      register_user, steward_headers)

TEXT = ("Em 01/01/2024 o locatário pagou caução de 6.000,00. Aluguel de 2.000,00. "
        "Rendimentos de 382,40. Reparo da porta orçado em 420,00. "
        "As partes acordam a compensação dos valores devidos.")


def _reading(chunk):
    source = [dict(chunk=chunk, quote=TEXT)]
    deposit = dict(id="caucao", kind="caução", description="Caução em dinheiro", basis="Contrato",
                   status="comprovado", amount=600000, start="2024-01-01", income=38240,
                   rent=200000, sources=source)
    door = dict(id="porta", kind="reparo", description="Reparo da porta", basis="Vistorias",
                status="comprovado", amount=42000, sources=source)
    offset = dict(chunk=chunk, quote="acordam a compensação")
    return rental.Reading.model_validate({"scenarios": [
        dict(premise="Dano imputável ao locatário", tenant="claimant", pending=[],
             offset_agreement=offset, items=[deposit, dict(door, allocation="locatário")]),
        dict(premise="Desgaste natural", tenant="claimant", pending=[],
             items=[deposit, dict(door, allocation="desgaste")]),
    ]})


def _open(client, monkeypatch, lock=True):
    def extract(user_payload, **kwargs):
        chunk = next(iter(user_payload["chunks"]))
        return SimpleNamespace(parsed_output=_reading(chunk), effective_provider="test",
                               effective_model="fixture", provider_response_id=None)

    monkeypatch.setattr(rental, "generate_structured", extract)
    response = client.post("/cases", json=dict(title="Acerto de saída", claimant="Locatária Fictícia",
                                               respondent="Locador Fictício",
                                               matter_framework_id=RENTAL_EXIT))
    assert response.status_code == 201, response.text
    key = response.json()["id"]
    CASE_CREDENTIALS[key] = response.json()["access_credentials"]
    accept_procedure(client, key)
    doc = client.post(f"/cases/{key}/documents/text", headers=actor_headers(key, "claimant"),
                      json=dict(name="contrato-ficticio.txt", content=TEXT, submitted_by="claimant",
                                material_type="evidence", purpose="Caução, aluguel e reparo"))
    assert doc.status_code == 201, doc.text
    document_id = doc.json()["document"]["id"]
    if lock:
        complete_contradictory(client, key, document_id)
        declare_submissions_ready(client, key)
    return key, document_id


def _say(client, key, party, **body):
    return client.post(f"/cases/{key}/rental/statements", headers=actor_headers(key, party), json=body)


def _line(view, index, line_id):
    scenario = view["scenarios"][index]
    return dict(target="line", item=line_id, scenario_index=index,
                scenario_sha256=scenario["sha256"], memory_sha256=view["memory_sha256"])


def _find(view, index, line_id):
    return next(l for l in view["scenarios"][index]["lines"] if l["id"] == line_id)


def test_consolidated_view_separates_scenarios_and_keeps_conditional_balance(client, monkeypatch):
    key, _ = _open(client, monkeypatch)
    view = client.get(f"/cases/{key}/rental/dispute").json()
    assert view["scenarios_are_alternatives"] and view["line_agreement_is_not_acceptance"]
    a, b = view["scenarios"]
    assert a["roles"] == {"claimant": "locatário", "respondent": "locador"}
    assert a["net"] == 638240 - 42000 and b["net"] == 638240
    assert _find(view, 0, "porta")["impact_if_removed"] == 42000
    assert _find(view, 1, "porta")["result"] == 0
    assert {l["position"] for l in a["lines"]} == {"aguardando_manifestacao"}
    # Nada incontroverso ainda: o saldo parcial não finge ser o saldo final.
    assert a["uncontested_balance"] == 0 and a["net_is_final"]
    memory = client.get(f"/cases/{key}").json()["locked_manifest"]["rental_memory"]
    assert [s["sha256"] for s in memory["scenarios"]] == [a["sha256"], b["sha256"]]


def test_line_agreement_is_not_acceptance_and_memory_is_never_mutated(client, monkeypatch):
    key, _ = _open(client, monkeypatch)
    before = client.get(f"/cases/{key}").json()["locked_manifest"]
    view = client.get(f"/cases/{key}/rental/dispute").json()
    for party in ("claimant", "respondent"):
        response = _say(client, key, party, stance="concorda", scope="lancamento", **_line(view, 0, "caucao"))
        assert response.status_code == 201, response.text
    view = response.json()
    line = _find(view, 0, "caucao")
    assert line["position"] == "incontroverso"
    assert view["scenarios"][0]["uncontested_balance"] == 638240
    assert not view["scenarios"][0]["all_lines_uncontested"]
    # Concordar com o fato não basta para o lançamento ficar incontroverso.
    response = _say(client, key, "claimant", stance="concorda", scope="fato", **_line(view, 0, "porta"))
    assert _find(response.json(), 0, "porta")["position"] == "aguardando_manifestacao"
    case = client.get(f"/cases/{key}").json()
    assert case["locked_manifest"] == before
    assert case["decision_acceptances"] in ([], None, {}) or not any(case["decision_acceptances"])
    assert client.get(f"/cases/{key}/audit").json()["valid"]
    events = [e["event_type"] for e in client.get(f"/cases/{key}/audit").json()["events"]]
    assert events.count("rental_statement_recorded") == 3


def test_contest_requires_reason_scope_and_reports_marginal_impact(client, monkeypatch):
    key, _ = _open(client, monkeypatch)
    view = client.get(f"/cases/{key}/rental/dispute").json()
    target = _line(view, 0, "porta")
    assert _say(client, key, "claimant", stance="contesta", scope="interpretacao", text="", **target).status_code == 422
    assert _say(client, key, "claimant", stance="contesta", text="É desgaste natural do uso.", **target).status_code == 422
    assert _say(client, key, "claimant", stance="talvez", scope="fato", text="Sem opinião formada.", **target).status_code == 422
    response = _say(client, key, "claimant", stance="contesta", scope="interpretacao",
                    text="A porta tem desgaste natural de dez anos de uso.", **target)
    assert response.status_code == 201
    line = _find(response.json(), 0, "porta")
    assert line["position"] == "contestado" and line["contested_scopes"] == ["interpretacao"]
    assert line["impact_if_removed"] == 42000
    totals = response.json()["scenarios"][0]["totals"]
    assert totals["contestado"]["débito"] == 42000
    # A outra parte vê a manifestação e o histórico com autor e momento.
    history = response.json()["statements"]
    assert history[-1]["party"] == "claimant" and history[-1]["created_at"]
    # Retirar a contestação é uma nova manifestação; a anterior fica no histórico.
    later = _say(client, key, "claimant", stance="concorda", scope="interpretacao", **target).json()
    assert _find(later, 0, "porta")["position"] == "aguardando_manifestacao"
    assert [s["stance"] for s in later["statements"]] == ["contesta", "concorda"]


def test_clarification_is_answered_only_by_the_other_party(client, monkeypatch):
    key, _ = _open(client, monkeypatch)
    view = client.get(f"/cases/{key}/rental/dispute").json()
    target = _line(view, 0, "porta")
    asked = _say(client, key, "respondent", stance="esclarecer", text="Qual foi a data do orçamento?", **target)
    assert asked.status_code == 201
    question = asked.json()["statements"][-1]["id"]
    assert _find(asked.json(), 0, "porta")["position"] == "esclarecimento_pendente"
    own = _say(client, key, "respondent", stance="responde", reply_to=question, text="Respondo eu mesmo aqui.", **target)
    assert own.status_code == 422
    other_line = _say(client, key, "claimant", stance="responde", reply_to=question,
                      text="Resposta no lugar errado.", **_line(view, 0, "caucao"))
    assert other_line.status_code == 422
    answered = _say(client, key, "claimant", stance="responde", reply_to=question,
                    text="O orçamento foi feito na semana da saída.", **target)
    assert answered.status_code == 201
    assert _find(answered.json(), 0, "porta")["open_questions"] == []


def test_outdated_version_and_unknown_line_are_refused(client, monkeypatch):
    key, _ = _open(client, monkeypatch)
    view = client.get(f"/cases/{key}/rental/dispute").json()
    stale = dict(_line(view, 0, "porta"), memory_sha256="0" * 64)
    assert _say(client, key, "claimant", stance="concorda", scope="fato", **stale).status_code == 409
    wrong = dict(_line(view, 0, "porta"), scenario_sha256=view["scenarios"][1]["sha256"])
    assert _say(client, key, "claimant", stance="concorda", scope="fato", **wrong).status_code == 409
    missing = dict(_line(view, 0, "porta"), item="inexistente")
    assert _say(client, key, "claimant", stance="concorda", scope="fato", **missing).status_code == 422
    out = dict(_line(view, 0, "porta"), scenario_index=7)
    assert _say(client, key, "claimant", stance="concorda", scope="fato", **out).status_code == 422


def test_statement_from_previous_memory_stays_in_history_but_out_of_consolidation(client, monkeypatch):
    from app.domain.rental_dispute import dispute_view

    key, _ = _open(client, monkeypatch)
    view = client.get(f"/cases/{key}/rental/dispute").json()
    result = _say(client, key, "claimant", stance="contesta", scope="lancamento",
                  text="Não reconheço este valor de reparo.", **_line(view, 0, "porta")).json()
    case = client.get(f"/cases/{key}").json()
    statements = result["statements"]
    altered = dict(case, locked_manifest=dict(case["locked_manifest"]))
    memory = dict(altered["locked_manifest"]["rental_memory"], execution={"nova": "versão"})
    altered["locked_manifest"]["rental_memory"] = memory
    later = dispute_view(altered, [{k: v for k, v in s.items() if k != "current"} for s in statements])
    assert later["statements"][0]["current"] is False
    assert _find(later, 0, "porta")["position"] == "aguardando_manifestacao"


def test_line_statements_need_the_locked_memory(client, monkeypatch):
    key, _ = _open(client, monkeypatch, lock=False)
    response = _say(client, key, "claimant", target="line", item="porta", scenario_index=0,
                    scenario_sha256="x", memory_sha256="y", stance="concorda", scope="fato")
    assert response.status_code == 422
    assert "travado" in response.json()["detail"]


def test_checklist_status_never_comes_from_the_file_name(client, monkeypatch):
    key, document_id = _open(client, monkeypatch, lock=False)
    view = client.get(f"/cases/{key}/rental/dispute").json()
    items = {item["key"]: item for item in view["checklist"]}
    # O arquivo se chama "contrato-ficticio.txt", mas nada foi vinculado.
    assert items["contrato"]["status"] == "faltante"
    assert all(item["purpose"] for item in view["checklist"])
    linked = _say(client, key, "claimant", target="checklist", item="contrato", stance="vincula",
                  document_id=document_id).json()
    contract = next(i for i in linked["checklist"] if i["key"] == "contrato")
    assert contract["status"] == "aguardando_resposta"
    challenge = client.post(f"/cases/{key}/documents/{document_id}/acknowledge", json={"party": "respondent"},
                            headers=actor_headers(key, "respondent"))
    assert challenge.status_code == 200
    challenge = client.post(f"/cases/{key}/documents/{document_id}/respond",
                            json={"party": "respondent", "response_status": "challenged",
                                  "response_text": "A cláusula de multa não é esta."},
                            headers=actor_headers(key, "respondent"))
    assert challenge.status_code == 200, challenge.text
    view = client.get(f"/cases/{key}/rental/dispute").json()
    assert next(i for i in view["checklist"] if i["key"] == "contrato")["status"] == "contestado"
    insufficient = _say(client, key, "respondent", target="checklist", item="extrato_caucao",
                        stance="insuficiente", text="Falta o extrato com os rendimentos.").json()
    assert next(i for i in insufficient["checklist"] if i["key"] == "extrato_caucao")["status"] == "faltante"
    _say(client, key, "claimant", target="checklist", item="extrato_caucao", stance="vincula", document_id=document_id)
    after = _say(client, key, "respondent", target="checklist", item="extrato_caucao",
                 stance="insuficiente", text="O documento não mostra os rendimentos.").json()
    assert next(i for i in after["checklist"] if i["key"] == "extrato_caucao")["status"] == "contestado"
    na = _say(client, key, "claimant", target="checklist", item="aditivos", stance="nao_se_aplica",
              text="O contrato nunca foi aditado.").json()
    assert next(i for i in na["checklist"] if i["key"] == "aditivos")["status"] == "nao_se_aplica"
    assert _say(client, key, "claimant", target="checklist", item="aditivos", stance="nao_se_aplica",
                text="").status_code == 422
    assert _say(client, key, "claimant", target="checklist", item="inventado", stance="vincula",
                document_id=document_id).status_code == 422


def test_checklist_insufficient_when_document_was_answered(client, monkeypatch):
    key, document_id = _open(client, monkeypatch)
    _say(client, key, "claimant", target="checklist", item="vistoria_saida", stance="vincula", document_id=document_id)
    view = client.get(f"/cases/{key}/rental/dispute").json()
    assert next(i for i in view["checklist"] if i["key"] == "vistoria_saida")["status"] == "apresentado"
    flagged = _say(client, key, "respondent", target="checklist", item="vistoria_saida", stance="insuficiente",
                   text="Não descreve a porta da cozinha.").json()
    item = next(i for i in flagged["checklist"] if i["key"] == "vistoria_saida")
    assert item["status"] == "insuficiente" and item["note"] == "Não descreve a porta da cozinha."


def test_access_control_between_cases_and_roles(client, monkeypatch):
    key, document_id = _open(client, monkeypatch)
    other = create_case(client)["id"]
    accept_procedure(client, other)
    foreign = client.post(f"/cases/{other}/documents/text", headers=actor_headers(other, "claimant"),
                          json=dict(name="outro.txt", content="Documento de outro caso fictício.",
                                    submitted_by="claimant", material_type="evidence", purpose="Teste"))
    foreign_id = foreign.json()["document"]["id"]
    # Documento de outro caso não pode ser vinculado.
    assert _say(client, key, "claimant", target="checklist", item="contrato", stance="vincula",
                document_id=foreign_id).status_code == 422
    # Credencial de outro caso não fala por este.
    response = client.post(f"/cases/{key}/rental/statements", headers=actor_headers(other, "claimant"),
                           json=dict(target="checklist", item="contrato", stance="vincula", document_id=document_id))
    assert response.status_code == 403
    # O gestor legado não se manifesta pelas partes.
    response = client.post(f"/cases/{key}/rental/statements", headers=actor_headers(key, "manager"),
                           json=dict(target="checklist", item="contrato", stance="vincula", document_id=document_id))
    assert response.status_code == 403
    # Caso de outra matéria não tem manifestações locatícias.
    assert client.get(f"/cases/{other}/rental/dispute").status_code == 409


def test_dispute_view_is_restricted_to_case_members(client, monkeypatch):
    key, _ = _open(client, monkeypatch)
    monkeypatch.setattr(context, "settings", replace(context.settings, app_env="production", auth_required=True))
    assert client.get(f"/cases/{key}/rental/dispute").status_code == 401
    outsider = register_user(client, "Pessoa Fictícia", "ficticia@example.com")
    denied = client.get(f"/cases/{key}/rental/dispute", headers={"X-Session-Token": outsider["session_token"]})
    assert denied.status_code == 403


@pytest.mark.parametrize("stance", ["concorda", "contesta", "esclarecer"])
def test_no_statement_after_agreement_is_closed(client, monkeypatch, stance):
    from app.domain import acceptance

    key, _ = _open(client, monkeypatch)
    view = client.get(f"/cases/{key}/rental/dispute").json()
    assert view["statements_open"] is True and view["closed_reason"] is None
    monkeypatch.setattr(acceptance, "acceptance_status", lambda data: {"complete": True})
    response = _say(client, key, "claimant", stance=stance, scope="fato" if stance != "esclarecer" else None,
                    text="Texto suficiente para a manifestação.", **_line(view, 0, "porta"))
    assert response.status_code == 409
    closed = client.get(f"/cases/{key}/rental/dispute").json()
    assert closed["statements_open"] is False and closed["proposal_accepted_by_both"] is True


def test_explicit_party_must_match_the_credential(client, monkeypatch):
    key, document_id = _open(client, monkeypatch)
    body = dict(target="checklist", item="contrato", stance="vincula", document_id=document_id)
    # A credencial do locatário não fala em nome do locador, mesmo pedindo.
    denied = client.post(f"/cases/{key}/rental/statements", headers=actor_headers(key, "claimant"),
                         json=dict(body, party="respondent"))
    assert denied.status_code == 403
    allowed = client.post(f"/cases/{key}/rental/statements", headers=actor_headers(key, "claimant"),
                          json=dict(body, party="claimant"))
    assert allowed.status_code == 201
    assert allowed.json()["statements"][-1]["party"] == "claimant"
    # Identificador inclui o caso inteiro: prefixos iguais não colidem.
    assert allowed.json()["statements"][-1]["id"] == f"{key}-M1"


def test_linking_another_document_does_not_erase_insufficiency():
    from app.domain.rental_dispute import checklist_view

    documents = [dict(id=f"D{i}", name=f"vistoria-{i}.pdf", submitted_by="respondent", response_status="answered")
                 for i in (1, 2)]
    flow = [
        dict(id="M1", target="checklist", item="vistoria_saida", stance="vincula", document_id="D1", text=""),
        dict(id="M2", target="checklist", item="vistoria_saida", stance="insuficiente", document_id=None,
             text="Não descreve a porta da cozinha."),
        dict(id="M3", target="checklist", item="vistoria_saida", stance="vincula", document_id="D2", text=""),
    ]
    item = next(i for i in checklist_view(flow, documents) if i["key"] == "vistoria_saida")
    assert item["status"] == "insuficiente" and item["note"] == "Não descreve a porta da cozinha."
    assert [d["id"] for d in item["documents"]] == ["D1", "D2"]
    flow.append(dict(id="M4", target="checklist", item="vistoria_saida", stance="suficiente", document_id=None,
                     text="Com a segunda vistoria a porta está descrita."))
    item = next(i for i in checklist_view(flow, documents) if i["key"] == "vistoria_saida")
    assert item["status"] == "apresentado" and item["note"] is None
    # "Não se aplica" cai quando alguém vincula um documento depois.
    flow = [dict(id="M1", target="checklist", item="aditivos", stance="nao_se_aplica", document_id=None,
                 text="O contrato nunca foi aditado."),
            dict(id="M2", target="checklist", item="aditivos", stance="vincula", document_id="D1", text="")]
    item = next(i for i in checklist_view(flow, documents) if i["key"] == "aditivos")
    assert item["status"] == "apresentado"


def test_statements_change_the_record_basis_only_when_present():
    from app.core.canonical import canonical_hash
    from app.reports.decision_record import record_basis

    base = dict(status="decided", pathway={"matter_framework_id": RENTAL_EXIT})
    without = record_basis(base)
    assert "rental_statements" not in without
    one = dict(base, rental_statements=[dict(id="c-M1", party="claimant", target="line", item="porta",
                                             stance="contesta", scope="fato", text="Desgaste natural do uso.")])
    two = dict(base, rental_statements=one["rental_statements"] + [
        dict(id="c-M2", party="respondent", target="line", item="porta", stance="esclarecer",
             text="Há foto da porta na entrada?")])
    assert canonical_hash(record_basis(one)) != canonical_hash(without)
    assert canonical_hash(record_basis(two)) != canonical_hash(record_basis(one))


def test_closure_without_agreement_carries_points_and_statement_history(client, monkeypatch):
    import io

    from docx import Document

    key, document_id = _open(client, monkeypatch)
    view = client.get(f"/cases/{key}/rental/dispute").json()
    for party in ("claimant", "respondent"):
        _say(client, key, party, stance="concorda", scope="lancamento", **_line(view, 0, "caucao"))
    _say(client, key, "claimant", stance="contesta", scope="interpretacao",
         text="A porta tem desgaste natural do uso.", **_line(view, 0, "porta"))
    _say(client, key, "claimant", target="checklist", item="contrato", stance="vincula", document_id=document_id)
    _say(client, key, "respondent", target="checklist", item="contrato", stance="insuficiente",
         text="Falta a página das assinaturas.")
    _say(client, key, "respondent", target="checklist", item="contrato", stance="suficiente",
         text="A página das assinaturas está no anexo.")
    response = client.post(f"/cases/{key}/withdraw-to-court",
                           json={"party": "respondent", "reason": "Prefiro levar ao juizado."},
                           headers=actor_headers(key, "respondent"))
    assert response.status_code == 200, response.text
    record = response.json()["decision_record"]
    assert record["outcome"]["kind"] == "withdrawn" and record["outcome"]["binding"] is False
    dispute = record["rental_dispute"]
    positions = {line["id"]: line["position"] for line in dispute["scenarios"][0]["lines"]}
    assert positions == {"caucao": "incontroverso", "porta": "contestado"}
    assert len(dispute["statements"]) == 6
    assert client.post("/decision-records/verify", json={"record": record}).json()["valid"] is True
    # Depois do encerramento, ninguém se manifesta mais; o histórico fica.
    assert _say(client, key, "claimant", stance="concorda", scope="fato",
                **_line(view, 0, "porta")).status_code == 409
    docx = client.get(f"/cases/{key}/decision-record.docx", headers=actor_headers(key, "claimant"))
    assert docx.status_code == 200
    text = "\n".join(p.text for p in Document(io.BytesIO(docx.content)).paragraphs)
    assert "Histórico de manifestações" in text and "Controvertido" in text
    assert "{'" not in text  # nada de dicionário cru no documento
    assert "considerou suficiente ·" in text
    assert text.count("suficiente ·") == text.count("considerou suficiente ·")  # nunca a chave crua
    assert "Locatária Fictícia (Locatário) contesta quanto à interpretação · porta" in text
