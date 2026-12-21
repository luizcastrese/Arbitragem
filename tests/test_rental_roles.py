"""Quem é o inquilino: declarado por quem abre, confirmado pela outra parte e
confrontado com os documentos. Dados fictícios."""
from types import SimpleNamespace

import pytest

from app.agents import rental
from app.domain.frameworks import RENTAL_EXIT
from test_api import (CASE_CREDENTIALS, accept_procedure, actor_headers, client,  # noqa: F401
                      complete_contradictory, declare_submissions_ready)

TEXT = "Em 01/01/2024 o locatário pagou caução de 100,00. Aluguel de 100,00. Rendimentos de 10,00."


def _create(client, **extra):
    response = client.post("/cases", json=dict(title="Acerto", claimant="Ana", respondent="Luís",
                                               matter_framework_id=RENTAL_EXIT, **extra))
    assert response.status_code == 201, response.text
    case = response.json()
    CASE_CREDENTIALS[case["id"]] = case["access_credentials"]
    return case


def _roles(client, key, party, tenant):
    return client.post(f"/cases/{key}/rental/roles", headers=actor_headers(key, party),
                       json=dict(party=party, tenant_party=tenant))


def _lock(client, monkeypatch, key, read_tenant):
    def extract(user_payload, **kwargs):
        chunk = next(iter(user_payload["chunks"]))
        output = rental.Reading.model_validate({"scenarios": [dict(
            premise="Extrato", tenant=read_tenant, pending=[], items=[dict(
                id="d", kind="caução", description="Garantia", basis="Extrato", status="comprovado",
                amount=10000, start="2024-01-01", income=1000, rent=10000,
                sources=[dict(chunk=chunk, quote=TEXT)])])]})
        return SimpleNamespace(parsed_output=output, effective_provider="test",
                               effective_model="fixture", provider_response_id=None)

    monkeypatch.setattr(rental, "generate_structured", extract)
    accept_procedure(client, key)
    doc = client.post(f"/cases/{key}/documents/text", headers=actor_headers(key, "claimant"),
                      json=dict(name="extrato.txt", content=TEXT, submitted_by="claimant",
                                material_type="evidence", purpose="Caução"))
    complete_contradictory(client, key, doc.json()["document"]["id"])
    declare_submissions_ready(client, key)
    return client.get(f"/cases/{key}").json()["locked_manifest"]["rental_memory"]


@pytest.mark.parametrize("read_tenant", ["claimant", None])
def test_declared_tenant_closes_the_account_when_documents_agree_or_are_silent(client, monkeypatch, read_tenant):
    key = _create(client, tenant_party="claimant")["id"]
    memory = _lock(client, monkeypatch, key, read_tenant)
    [scenario] = memory["scenarios"]
    assert (scenario["tenant"], scenario["net"], scenario["pending"]) == ("claimant", 11000, [])
    assert memory["declared_tenant"] == "claimant" and memory["read_tenants"] == [read_tenant]


def test_documents_that_contradict_the_declaration_stop_the_account(client, monkeypatch):
    key = _create(client, tenant_party="respondent")["id"]
    memory = _lock(client, monkeypatch, key, "claimant")
    [scenario] = memory["scenarios"]
    assert scenario["net"] is None and rental.CONFLICT in scenario["pending"]
    assert scenario["tenant"] == "respondent" and memory["read_tenants"] == ["claimant"]
    # A memória continua reproduzível e os papéis travam junto com o manifesto.
    assert client.get(f"/cases/{key}/manifest/verify").json()["valid"]
    assert _roles(client, key, "claimant", "claimant").status_code == 409


def test_correcting_the_roles_asks_the_other_party_to_confirm_again(client):
    key = _create(client, tenant_party="claimant")["id"]
    accept_procedure(client, key)
    assert _roles(client, key, "respondent", "claimant").status_code == 200  # nada muda
    assert client.get(f"/cases/{key}").json()["consent"]["complete"]

    changed = _roles(client, key, "respondent", "respondent")
    assert changed.status_code == 200, changed.text
    assert changed.json()["tenant_party"] == "respondent"
    consent = client.get(f"/cases/{key}").json()["consent"]
    assert not consent["claimant"]["accepted"] and consent["respondent"]["accepted"]

    stale = client.post(f"/cases/{key}/consent", headers=actor_headers(key, "claimant"),
                        json=dict(party="claimant", accepted=True, tenant_party="claimant"))
    assert stale.status_code == 409
    fresh = client.post(f"/cases/{key}/consent", headers=actor_headers(key, "claimant"),
                        json=dict(party="claimant", accepted=True, tenant_party="respondent"))
    assert fresh.status_code == 200, fresh.text


def test_roles_only_exist_in_rental_cases(client):
    refused = client.post("/cases", json=dict(title="Serviço", claimant="Ana", respondent="Luís",
                                              tenant_party="claimant"))
    assert refused.status_code == 422
    other = client.post("/cases", json=dict(title="Serviço", claimant="Ana", respondent="Luís")).json()
    CASE_CREDENTIALS[other["id"]] = other["access_credentials"]
    assert _roles(client, other["id"], "claimant", "claimant").status_code == 422


def test_nothing_changes_while_the_documents_are_being_read(client, monkeypatch):
    """A leitura demora; papéis e aceite não podem mudar no meio dela."""
    key = _create(client, tenant_party="claimant")["id"]
    seen = {}
    real = rental.reconcile

    def during_reading(scenario, declared):
        seen["status"] = client.get(f"/cases/{key}").json()["status"]
        seen["roles"] = _roles(client, key, "respondent", "respondent").status_code
        seen["consent"] = client.post(f"/cases/{key}/consent", headers=actor_headers(key, "claimant"),
                                      json=dict(party="claimant", accepted=False)).status_code
        return real(scenario, declared)

    monkeypatch.setattr(rental, "reconcile", during_reading)
    memory = _lock(client, monkeypatch, key, "claimant")
    assert seen == {"status": "locking", "roles": 409, "consent": 409}
    assert memory["declared_tenant"] == "claimant"


def test_lock_stops_if_consent_drops_just_before_it_starts(client, monkeypatch):
    from app.api import steward
    key = _create(client, tenant_party="claimant")["id"]
    real = steward.claim_case_stage

    def swap_first(db, case, stage, **kwargs):
        if stage == "lock":
            monkeypatch.setattr(steward, "claim_case_stage", real)
            assert _roles(client, key, "respondent", "respondent").status_code == 200
        return real(db, case, stage, **kwargs)

    monkeypatch.setattr(steward, "claim_case_stage", swap_first)
    accept_procedure(client, key)
    doc = client.post(f"/cases/{key}/documents/text", headers=actor_headers(key, "claimant"),
                      json=dict(name="extrato.txt", content=TEXT, submitted_by="claimant",
                                material_type="evidence", purpose="Caução"))
    complete_contradictory(client, key, doc.json()["document"]["id"])
    try:
        declare_submissions_ready(client, key)
    except AssertionError:
        pass  # a última declaração dispara a trava, que agora recusa
    saved = client.get(f"/cases/{key}").json()
    assert saved["status"] == "draft" and not saved["locked_manifest"]
    assert not saved["consent"]["complete"]
