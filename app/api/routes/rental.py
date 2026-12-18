"""Manifestações por lançamento da memória locatícia e checklist documental.

A memória travada continua sendo a única fonte dos valores. Estas rotas só
acrescentam manifestações, cada uma com autor, momento e o hash da memória e
do cenário a que se refere. Nenhuma delas altera a memória nem equivale ao
aceite da proposta.
"""

from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.api.common import _assert_procedure_open, _case_or_404, _require_actor, _require_case_view
from app.core.hashing import sha256_text
from app.db.repository import add_rental_statement, append_audit, case_to_dict, get_case, get_document
from app.db.session import get_db
from app.domain.acceptance import acceptance_status
from app.domain.rental_dispute import (
    CHECKLIST,
    LINE,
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


def _party(db: Session, case, token: str):
    """Só locador e locatário se manifestam. O gestor legado não fala por eles."""
    for party in ("claimant", "respondent"):
        try:
            return party, _require_actor(db, case, token, party)
        except HTTPException as exc:
            if exc.status_code != 403:
                raise
    raise HTTPException(status_code=403, detail="Somente as partes do caso podem se manifestar.")


def _assert_open(case_data: Dict[str, Any]) -> None:
    for round_ in case_data.get("conciliation_rounds") or []:
        if (round_.get("agreement") or {}).get("complete"):
            raise HTTPException(status_code=409, detail="O acordo já foi fechado; o histórico fica preservado.")
    if acceptance_status(case_data)["complete"]:
        raise HTTPException(status_code=409, detail="As duas partes já aceitaram a proposta; o histórico fica preservado.")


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
    party, user = _party(db, case, x_actor_token)
    _assert_procedure_open(case)
    data = _case_data(case)
    _require_rental(data)
    _assert_open(data)
    body = payload.model_dump()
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
    data = _case_data(get_case(db, case.id))
    return dispute_view(data, data["rental_statements"])


__all__ = ["router", "CHECKLIST", "LINE"]
