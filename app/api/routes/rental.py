"""Manifestações por lançamento da memória locatícia e checklist documental.

A memória travada continua sendo a única fonte dos valores. Estas rotas só
acrescentam manifestações, cada uma com autor, momento e o hash da memória e
do cenário a que se refere. Nenhuma delas altera a memória nem equivale ao
aceite da proposta.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.api.background import _issue_decision_record_safely
from app.api.common import _assert_procedure_open, _case_or_404, _require_actor, _require_case_view
from app.core.hashing import sha256_text
from app.db.repository import add_rental_statement, append_audit, case_to_dict, get_case, get_document
from app.db.session import get_db
from app.domain.rental_dispute import (
    CHECKLIST,
    LINE,
    closed_reason,
    dispute_view,
    is_rental,
    memory_of,
    validate_checklist_statement,
    validate_line_statement,
)
from app.schemas import RentalStatementRequest

router = APIRouter()

EVENT = "rental_statement_recorded"


def _case_data(case) -> Dict[str, Any]:
    return case_to_dict(case, include_content=False, include_embeddings=False)


def _require_rental(case_data: Dict[str, Any]) -> None:
    if not is_rental(case_data):
        raise HTTPException(status_code=409, detail="Manifestações por lançamento só existem no acerto de locação.")


def _party(db: Session, case, token: str, requested: Optional[str] = None):
    """Só locador e locatário se manifestam. O gestor legado não fala por eles.

    Quem tem os dois papéis indica em nome de qual fala; sem indicação, vale o
    único papel que a credencial tem. Recusas específicas (e-mail não
    confirmado, por exemplo) chegam à parte como foram dadas.
    """
    if requested:
        return requested, _require_actor(db, case, token, requested)
    found = []
    specific = None
    for party in ("claimant", "respondent"):
        try:
            found.append((party, _require_actor(db, case, token, party)))
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
            if not str(exc.detail).startswith("Credencial inválida"):
                specific = specific or exc
    if len(found) == 1:
        return found[0]
    if len(found) > 1:
        raise HTTPException(status_code=422, detail="Você tem os dois papéis neste caso: indique em nome de qual parte fala.")
    if specific:
        raise specific
    raise HTTPException(status_code=403, detail="Somente as partes do caso podem se manifestar.")


def _assert_open(case_data: Dict[str, Any]) -> None:
    reason = closed_reason(case_data)
    if reason:
        raise HTTPException(status_code=409, detail=reason)


@router.get("/cases/{case_id}/rental/dispute")
def get_dispute(
    case_id: str,
    x_session_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    case = _case_or_404(db, case_id)
    _require_case_view(db, case, x_session_token)
    data = _case_data(case)
    _require_rental(data)
    return dispute_view(data, data["rental_statements"])


@router.post("/cases/{case_id}/rental/statements", status_code=201)
def record_statement(
    case_id: str,
    payload: RentalStatementRequest,
    x_actor_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    case = _case_or_404(db, case_id)
    party, user = _party(db, case, x_actor_token, payload.party)
    _assert_procedure_open(case)
    # Serializa as manifestações do caso: a sequência é contada a partir da
    # última gravada (no PostgreSQL, a linha do caso fica travada até o commit).
    db.query(type(case)).filter(type(case).id == case.id).with_for_update().first()
    # Relê o caso já sob a trava: o que mudou enquanto a requisição esperava
    # (desistência, acordo, aceite, outra manifestação) entra na verificação.
    db.expire_all()
    case = get_case(db, case.id)
    data = _case_data(case)
    _require_rental(data)
    _assert_open(data)
    body = payload.model_dump(exclude={"party"})
    if body.get("document_id") and not get_document(db, case.id, body["document_id"]):
        raise HTTPException(status_code=422, detail="O documento indicado não pertence a este caso.")
    try:
        if body["target"] == LINE:
            validate_line_statement(memory_of(data), body, data["rental_statements"], party)
        else:
            validate_checklist_statement(body)
            body.update(scenario_index=None, scenario_sha256=None, memory_sha256=None)
    except LookupError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    item = add_rental_statement(db, case, party, getattr(user, "id", None), body)
    append_audit(db, case, EVENT, {
        "statement_id": item.id,
        "party": party,
        "target": item.target,
        "item": item.item,
        "stance": item.stance,
        "scope": item.scope,
        "scenario_index": item.scenario_index,
        "scenario_sha256": item.scenario_sha256,
        "memory_sha256": item.memory_sha256,
        "document_id": item.document_id,
        "reply_to": item.reply_to,
        "text_sha256": sha256_text(item.text),
    })
    db.commit()
    db.expire_all()
    if data.get("decision_record"):
        # O auto já emitido passa a registrar a nova manifestação (nova versão,
        # encadeada à anterior). Falha aqui não desfaz a manifestação.
        _issue_decision_record_safely(db, case.id)
        db.expire_all()
    data = _case_data(get_case(db, case.id))
    return dispute_view(data, data["rental_statements"])


__all__ = ["router", "CHECKLIST", "LINE"]
