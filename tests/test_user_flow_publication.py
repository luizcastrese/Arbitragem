"""O caso precisa ser percorrível por duas pessoas reais.

Dois pontos travavam o piloto: a contraparte não lia o teor do material
antes de responder, e um convite perdido não tinha reemissão. Sem isso o
rito corre no vazio.
"""

from dataclasses import replace

from tests.test_api import (  # noqa: F401 - a fixture `client` vem daqui
    CASE_CREDENTIALS,
    add_contract,
    accept_procedure,
    client,
    create_case,
    register_user,
)

from app.api import context


def open_case_between(client, claimant, respondent_email):
    """Caso aberto pelo reclamante, com convite pendente para a contraparte."""
    created = client.post(
        "/cases",
        headers={"X-Session-Token": claimant["session_token"]},
        json={
            "title": "Cobrança contestada",
            "claimant": "Cliente Carlos",
            "respondent": "Empresa Delta",
        },
    )
    assert created.status_code == 201
    case = created.json()
    CASE_CREDENTIALS[case["id"]] = case.get("access_credentials") or {}
    invite = client.post(
        f"/cases/{case['id']}/invitations",
        headers={"X-Actor-Token": claimant["session_token"]},
        json={"email": respondent_email, "role": "respondent"},
    )
    assert invite.status_code == 201
    return case["id"], invite.json()


def _production(monkeypatch, verification=False):
    monkeypatch.setattr(
        context,
        "settings",
        replace(context.settings, app_env="production", auth_required=True,
                email_verification_required=verification),
    )
    assert context.settings.allow_role_tokens is False


def test_invitation_link_is_returned_to_the_inviter_in_production(client, monkeypatch):
    """No piloto a contraparte é alcançada por WhatsApp ou link copiado.

    Em produção o e-mail continua sendo enviado e o link volta para quem
    convidou, pronto para ser copiado.
    """
    _production(monkeypatch)
    claimant = register_user(client, "Cliente Carlos", "cliente@example.com")
    case_id, invitation = open_case_between(client, claimant, "empresa@example.com")

    assert invitation["email_delivery"] == {"delivered": False, "transport": "log"}
    token = invitation["acceptance_token"]
    assert token and invitation["acceptance_path"] == f"/ui/?invite={token}"
    assert invitation["acceptance_url"] == f"{context.settings.public_base_url}/ui/?invite={token}"

    resent = client.post(
        f"/cases/{case_id}/invitations/{invitation['id']}/resend",
        headers={"X-Actor-Token": claimant["session_token"]},
    )
    assert resent.status_code == 200
    assert resent.json()["acceptance_token"] not in ("", token)


def test_shared_invitation_link_needs_a_confirmed_email_in_production(client, monkeypatch):
    """O link circula fora do e-mail; apresentá-lo não prova a caixa de e-mail.

    Quem viu o link e criou a conta com o e-mail convidado não entra no caso
    (nem lê os autos) enquanto não confirmar o endereço. Aceitar também não
    confirma o e-mail. Depois da confirmação, o mesmo link vale.
    """
    from app.db.access_repository import mark_email_verified
    from app.db.models import User
    from app.db.session import get_db
    from app.main import app

    _production(monkeypatch)
    claimant = register_user(client, "Cliente Carlos", "cliente@example.com")
    case_id, invitation = open_case_between(client, claimant, "empresa@example.com")
    _production(monkeypatch, verification=True)
    token = invitation["acceptance_token"]

    # Outra conta, mesmo com o link, não aceita o convite feito a outro e-mail.
    intruder = register_user(client, "Outra Pessoa", "outra@example.com")
    db = next(app.dependency_overrides[get_db]())
    mark_email_verified(db, db.query(User).filter(User.email == "outra@example.com").one())
    refused = client.post("/invitations/accept", headers={"X-Session-Token": intruder["session_token"]},
                          json={"token": token})
    assert refused.status_code == 409

    company = register_user(client, "Empresa Delta", "empresa@example.com")
    unverified = client.post("/invitations/accept", headers={"X-Session-Token": company["session_token"]},
                             json={"token": token})
    assert unverified.status_code == 403
    assert "Confirme seu e-mail" in unverified.json()["detail"]
    assert client.get(f"/cases/{case_id}", headers={"X-Session-Token": company["session_token"]}).status_code == 403
    me = client.get("/auth/me", headers={"X-Session-Token": company["session_token"]}).json()
    assert me["email_verified"] is False  # tentar aceitar não confirma nada

    mark_email_verified(db, db.query(User).filter(User.email == "empresa@example.com").one())
    accepted = client.post("/invitations/accept", headers={"X-Session-Token": company["session_token"]},
                           json={"token": token})
    assert accepted.status_code == 200, accepted.text
    assert client.get(f"/cases/{case_id}", headers={"X-Session-Token": company["session_token"]}).status_code == 200


def test_invitation_preview_shows_who_invited_and_nothing_else(client, monkeypatch):
    """Quem abre o link vê o contexto antes do cadastro, sem dados do caso.

    O link circula por WhatsApp: a prévia não traz título, documentos nem o
    e-mail completo, e olhar não gasta o convite.
    """
    _production(monkeypatch)
    claimant = register_user(client, "Cliente Carlos", "cliente@example.com")
    case_id, invitation = open_case_between(client, claimant, "empresa@example.com")
    client.cookies.clear()

    preview = client.post("/invitations/preview", json={"token": invitation["acceptance_token"]})
    assert preview.status_code == 200, preview.text
    body = preview.json()
    assert set(body) == {
        "role", "inviter_name", "invited_name", "matter_framework_id", "email_hint", "expires_at",
        "invited_relation",
    }
    assert body["inviter_name"] == "Cliente Carlos"
    assert body["invited_name"] == "Empresa Delta"
    assert body["email_hint"] == "e****@example.com"
    assert body["invited_relation"] is None  # só o acerto de locação declara papéis
    for private in ("Cobrança contestada", "empresa@example.com", "cliente@example.com", case_id):
        assert private not in preview.text

    # Olhar de novo continua funcionando, e o convite ainda pode ser aceito.
    assert client.post("/invitations/preview", json={"token": invitation["acceptance_token"]}).status_code == 200
    company = register_user(client, "Empresa Delta", "empresa@example.com")
    accepted = client.post("/invitations/accept", headers={"X-Session-Token": company["session_token"]},
                           json={"token": invitation["acceptance_token"]})
    assert accepted.status_code == 200, accepted.text
    used = client.post("/invitations/preview", json={"token": invitation["acceptance_token"]})
    assert used.status_code == 404
    assert "Cliente Carlos" not in used.text


def test_wrong_invitation_email_can_be_corrected_and_the_old_link_dies(client):
    claimant = register_user(client, "Cliente Carlos", "cliente@example.com")
    case_id, invitation = open_case_between(client, claimant, "errado@example.com")
    actor = {"X-Actor-Token": claimant["session_token"]}
    url = f"/cases/{case_id}/invitations/{invitation['id']}/resend"
    assert client.post(url, headers=actor, json={"email": "sem-arroba"}).status_code == 422

    fixed = client.post(url, headers=actor, json={"email": " Empresa@Example.com "})
    assert fixed.status_code == 200, fixed.text
    assert (fixed.json()["id"], fixed.json()["email"]) == (invitation["id"], "empresa@example.com")

    # Quem recebeu o link no endereço errado não entra mais no caso.
    stranger = register_user(client, "Outra Pessoa", "errado@example.com")
    company = register_user(client, "Empresa Delta", "empresa@example.com")
    for person, token, expected in (
        (stranger, invitation["acceptance_token"], False),
        (stranger, fixed.json()["acceptance_token"], False),
        (company, fixed.json()["acceptance_token"], True),
    ):
        answer = client.post("/invitations/accept", headers={"X-Session-Token": person["session_token"]},
                             json={"token": token})
        assert (answer.status_code == 200) is expected, answer.text

    # Convite aceito não muda de dono.
    late = client.post(url, headers=actor, json={"email": "outro@example.com"})
    assert late.status_code == 409


def test_invitation_preview_refuses_links_that_no_longer_work(client):
    from datetime import timedelta

    from app.db.models import Invitation, utc_now
    from app.db.session import get_db
    from app.main import app

    claimant = register_user(client, "Cliente Carlos", "cliente@example.com")
    case_id, invitation = open_case_between(client, claimant, "empresa@example.com")
    resent = client.post(
        f"/cases/{case_id}/invitations/{invitation['id']}/resend",
        headers={"X-Actor-Token": claimant["session_token"]},
    ).json()

    unknown = client.post("/invitations/preview", json={"token": "x" * 40})
    replaced = client.post("/invitations/preview", json={"token": invitation["acceptance_token"]})
    assert unknown.status_code == replaced.status_code == 404
    # A resposta não diz se o link algum dia existiu.
    assert unknown.json() == replaced.json()

    db = next(app.dependency_overrides[get_db]())
    pending = db.query(Invitation).filter(Invitation.id == resent["id"]).one()
    pending.expires_at = utc_now() - timedelta(minutes=1)
    db.commit()
    expired = client.post("/invitations/preview", json={"token": resent["acceptance_token"]})
    assert expired.status_code == 404
    assert "expirou" in expired.json()["detail"]


def test_invitation_can_be_reissued_when_the_link_is_lost(client):
    """Quem convidou e perdeu o link não pode ficar preso.

    Um novo convite para o mesmo papel colide com o pendente. A reemissão
    revoga o token anterior para nunca existirem duas entradas válidas.
    """
    claimant = register_user(client, "Cliente Carlos", "cliente@example.com")
    case_id, invitation = open_case_between(client, claimant, "empresa@example.com")
    old_token = invitation["acceptance_token"]

    duplicate = client.post(
        f"/cases/{case_id}/invitations",
        headers={"X-Actor-Token": claimant["session_token"]},
        json={"email": "empresa@example.com", "role": "respondent"},
    )
    assert duplicate.status_code == 409

    resent = client.post(
        f"/cases/{case_id}/invitations/{invitation['id']}/resend",
        headers={"X-Actor-Token": claimant["session_token"]},
    )
    assert resent.status_code == 200
    new_token = resent.json()["acceptance_token"]
    assert new_token != old_token
    assert resent.json()["email_delivery"]["delivered"] is False

    company = register_user(client, "Empresa Delta", "empresa@example.com")
    stale = client.post(
        "/invitations/accept",
        headers={"X-Session-Token": company["session_token"]},
        json={"token": old_token},
    )
    assert stale.status_code == 409

    accepted = client.post(
        "/invitations/accept",
        headers={"X-Session-Token": company["session_token"]},
        json={"token": new_token},
    )
    assert accepted.status_code == 200

    assert client.post(
        f"/cases/{case_id}/invitations/{invitation['id']}/resend",
        headers={"X-Actor-Token": claimant["session_token"]},
    ).status_code == 409

    events = client.get(
        f"/cases/{case_id}/audit",
        headers={"X-Session-Token": claimant["session_token"]},
    ).json()["events"]
    reissues = [item for item in events if item["event_type"] == "invitation_reissued"]
    assert len(reissues) == 1
    assert reissues[0]["payload"]["actor"] == "claimant"


def test_resend_is_limited_to_the_counterparty_invitation(client):
    claimant = register_user(client, "Cliente Carlos", "cliente@example.com")
    case_id, invitation = open_case_between(client, claimant, "empresa@example.com")

    outsider = register_user(client, "Alguém", "estranho@example.com")
    assert client.post(
        f"/cases/{case_id}/invitations/{invitation['id']}/resend",
        headers={"X-Actor-Token": outsider["session_token"]},
    ).status_code == 403

    assert client.post(
        f"/cases/{case_id}/invitations/nao-existe/resend",
        headers={"X-Actor-Token": claimant["session_token"]},
    ).status_code == 404


def test_counterparty_can_read_the_material_it_must_answer(client):
    """A parte lê o teor do material antes de dar ciência e responder."""
    case_id = create_case(client)["id"]
    accept_procedure(client, case_id)
    document = add_contract(client, case_id)["document"]

    read = client.get(f"/cases/{case_id}/documents/{document['id']}/content")
    assert read.status_code == 200
    body = read.json()
    assert "A Fornecedora entregará o sistema até 30 de junho." in body["content"]
    assert body["sha256"] == document["sha256"]
    assert body["submitted_by"] == "claimant"
    assert body["purpose"] == document["purpose"]
    assert body["has_original"] is False


def test_material_content_is_restricted_to_the_case(client, monkeypatch):
    monkeypatch.setattr(
        context,
        "settings",
        replace(context.settings, app_env="production", auth_required=True),
    )
    claimant = register_user(client, "Cliente Carlos", "cliente@example.com")
    case_id, _invitation = open_case_between(client, claimant, "empresa@example.com")
    client.post(
        f"/cases/{case_id}/consent",
        headers={"X-Actor-Token": claimant["session_token"]},
        json={"party": "claimant", "accepted": True},
    )
    document = client.post(
        f"/cases/{case_id}/documents/text",
        headers={"X-Actor-Token": claimant["session_token"]},
        json={
            "name": "recibo.txt",
            "content": "Comprovante de pagamento da fatura de março.",
            "submitted_by": "claimant",
            "material_type": "evidence",
            "purpose": "Comprovar o pagamento.",
        },
    ).json()["document"]

    outsider = register_user(client, "Alguém", "estranho@example.com")
    denied = client.get(
        f"/cases/{case_id}/documents/{document['id']}/content",
        headers={"X-Session-Token": outsider["session_token"]},
    )
    assert denied.status_code == 403

    anonymous = client.get(f"/cases/{case_id}/documents/{document['id']}/content")
    assert anonymous.status_code == 401
