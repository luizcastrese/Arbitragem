from types import SimpleNamespace

from app.agents import rental
from app.domain.frameworks import RENTAL_EXIT
from test_api import (CASE_CREDENTIALS, accept_procedure, actor_headers, client,
                      complete_contradictory, declare_submissions_ready, steward_headers)


def test_lock_round_decision_review(client, monkeypatch):
    text = "Em 01/01/2024 o locatário pagou caução de 100,00. Aluguel de 100,00. Rendimentos de 10,00."

    def extract(user_payload, **kwargs):
        chunk = next(iter(user_payload["chunks"]))
        output = rental.Reading.model_validate({"scenarios": [dict(
            premise="Extrato", tenant="claimant", pending=[], items=[dict(
                id="d", kind="caução", description="Garantia", basis="Extrato",
                status="comprovado", amount=10000, start="2024-01-01", income=1000,
                rent=10000, sources=[dict(chunk=chunk, quote=text)])])]})
        return SimpleNamespace(parsed_output=output, effective_provider="test",
                               effective_model="fixture", provider_response_id=None)

    monkeypatch.setattr(rental, "generate_structured", extract)
    response = client.post("/cases", json=dict(title="Devolução de caução", claimant="Ana",
                           respondent="Luís", matter_framework_id=RENTAL_EXIT))
    assert response.status_code == 201, response.text
    case = response.json()
    key = case["id"]
    url = "/cases/" + key
    CASE_CREDENTIALS[key] = case["access_credentials"]
    accept_procedure(client, key)
    doc = client.post(url+"/documents/text", headers=actor_headers(key, "claimant"),
                      json=dict(name="extrato.txt", content=text, submitted_by="claimant",
                                material_type="evidence", purpose="Conferir rendimento da caução"))
    complete_contradictory(client, key, doc.json()["document"]["id"])
    declare_submissions_ready(client, key)
    assert client.get(url+"/manifest/verify").json()["valid"]
    for stage in ("conciliation", "organize", "decide", "review"):
        result = client.post(url+"/"+stage+"?wait=120", headers=steward_headers())
        assert result.status_code == 200, result.text
        if stage == "conciliation":
            assert "110,00" in result.json()["possible_terms"][0]
    saved = client.get(url).json()
    assert saved["decision"]["rental_memory"] == saved["locked_manifest"]["rental_memory"]
    assert saved["decision"]["verification_summary"]["valid"]
    from app.rental_replay import replay
    assert replay(saved)[0]["net"] == 11000
    assert client.get(url+"/audit").json()["valid"]
