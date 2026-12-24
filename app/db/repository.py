import json
import uuid
import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session, selectinload

from app.core.audit import build_audit_event
from app.core.encryption import decrypt_chunk_text, encrypt_chunk_text
from app.core.hashing import sha256_text
from app.db.access_repository import deadline_to_dict, invitation_to_dict, notification_to_dict
from app.db.models import (
    AttestationRecord,
    AuditEvent,
    AutomaticAppeal,
    AutomaticReviewRun,
    Case,
    CaseMember,
    Chunk,
    DecisionRun,
    DecisionVerification,
    Document,
    LLMExecution,
)
from app.domain.legacy import public_decision_view, public_review_view
from app.domain.acceptance import ACCEPTED_EVENT, acceptances_from_audit
from app.domain.arbitration import (
    AWARD_DECLINED_EVENT,
    AWARD_SIGNED_EVENT,
    award_from_audit,
    record_acceptance,
    record_confirmation,
)
from app.domain.pathway import clear_election, public_pathway, record_election
from app.documents.storage import (
    StorageError,
    build_content_key,
    build_original_key,
    get_document_storage,
)


def _json_dump(value: Any) -> Optional[str]:
    if value is None:
        return None
    return json.dumps(value, ensure_ascii=False)


def _json_load(value: Optional[str], default: Any = None) -> Any:
    if not value:
        return default
    return json.loads(value)


def _conciliation_rounds(value: Any) -> List[Dict[str, Any]]:
    if not value:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, dict):
        legacy_round = dict(value)
        legacy_round.setdefault("round_number", 1)
        legacy_round.setdefault("continue_recommended", False)
        legacy_round.setdefault("recommended_additional_rounds", 0)
        legacy_round.setdefault("next_round_focus", "")
        legacy_round.setdefault(
            "stop_reason",
            "Triagem criada antes do suporte a múltiplas rodadas.",
        )
        return [legacy_round]
    return []


def _chunk_to_dict(chunk: Chunk, include_embedding: bool = True) -> Dict[str, Any]:
    result = {
        "id": chunk.id,
        "document_id": chunk.document_id,
        "text": decrypt_chunk_text(chunk.text),
        "sha256": chunk.sha256,
        "embedding_error": chunk.embedding_error,
    }
    if include_embedding:
        result["embedding"] = _json_load(chunk.embedding_json)
    return result


def load_document_content(document: Document) -> str:
    """Carrega o texto canônico do documento a partir do object store."""
    if not document.content_key:
        return ""
    try:
        return get_document_storage().get(document.content_key).decode("utf-8")
    except StorageError:
        return ""


def load_document_original(document: Document) -> Optional[bytes]:
    """Carrega o arquivo original (por exemplo o PDF) do object store."""
    if not document.original_key:
        return None
    try:
        return get_document_storage().get(document.original_key)
    except StorageError:
        return None


def _document_to_dict(document: Document, include_content: bool = True) -> Dict[str, Any]:
    counterparty = (
        "respondent" if document.submitted_by == "claimant" else "claimant"
    )
    result = {
        "id": document.id,
        "name": document.name,
        "sha256": document.sha256,
        "byte_size": document.byte_size,
        "has_original": bool(document.original_key),
        "original_media_type": document.original_media_type,
        "text_source": document.text_source,
        "caption": document.caption,
        "submitted_by": document.submitted_by,
        "counterparty": counterparty,
        "material_type": document.material_type,
        "purpose": document.purpose,
        "disclosed_at": document.disclosed_at,
        "acknowledged_at": document.acknowledged_at,
        "acknowledged_by": document.acknowledged_by,
        "response_status": document.response_status,
        "response_text": document.response_text,
        "responded_at": document.responded_at,
        "admitted": document.admitted,
        "admitted_at": document.admitted_at,
        "contradictory_complete": bool(
            document.disclosed_at
            and document.acknowledged_at
            and document.response_status in {"answered", "waived", "challenged"}
            and document.admitted
        ),
        "chunks_count": document.chunks_count,
        "created_at": document.created_at.isoformat(),
        "content_purged_at": (
            document.content_purged_at.isoformat()
            if document.content_purged_at
            else None
        ),
    }
    if include_content:
        result["content"] = load_document_content(document)
    return result


def document_to_dict(
    document: Document,
    include_content: bool = True,
) -> Dict[str, Any]:
    return _document_to_dict(document, include_content=include_content)


def rental_statement_to_dict(item) -> Dict[str, Any]:
    return {
        "id": item.id,
        "sequence": item.sequence,
        "party": item.party,
        "target": item.target,
        "item": item.item,
        "scenario_index": item.scenario_index,
        "scenario_sha256": item.scenario_sha256,
        "memory_sha256": item.memory_sha256,
        "stance": item.stance,
        "scope": item.scope,
        "text": item.text,
        "document_id": item.document_id,
        "reply_to": item.reply_to,
        "created_at": item.created_at.isoformat() if item.created_at else None,
    }


def add_rental_statement(db: Session, case: Case, party: str, user_id, payload: Dict[str, Any]):
    from app.db.models import RentalStatement

    sequence = (
        db.query(RentalStatement.sequence)
        .filter(RentalStatement.case_id == case.id)
        .order_by(RentalStatement.sequence.desc())
        .limit(1)
        .scalar()
        or 0
    ) + 1
    item = RentalStatement(
        id=f"{case.id}-M{sequence}",
        case_id=case.id,
        sequence=sequence,
        party=party,
        user_id=user_id,
        target=payload["target"],
        item=payload["item"],
        scenario_index=payload.get("scenario_index"),
        scenario_sha256=payload.get("scenario_sha256"),
        memory_sha256=payload.get("memory_sha256"),
        stance=payload["stance"],
        scope=payload.get("scope"),
        text=(payload.get("text") or "").strip(),
        document_id=payload.get("document_id"),
        reply_to=payload.get("reply_to"),
    )
    db.add(item)
    db.flush()
    return item


def case_to_dict(
    case: Case,
    include_content: bool = True,
    include_embeddings: bool = True,
) -> Dict[str, Any]:
    conciliation_rounds = _conciliation_rounds(
        _json_load(case.conciliation_json)
    )
    documents = [
        _document_to_dict(document, include_content=include_content)
        for document in case.documents
    ]
    pending_documents = [
        document["id"]
        for document in documents
        if not document["contradictory_complete"]
    ]
    decision_runs = [_run_to_dict(item) for item in case.decision_runs]
    original_decision = None
    if case.decision_runs:
        first = min(case.decision_runs, key=lambda item: item.version or 0)
        original_decision = _public_decision(_json_load(first.payload_json))
    return {
        "id": case.id,
        "title": case.title,
        "claimant": case.claimant,
        "respondent": case.respondent,
        "status": case.status,
        "pathway": public_pathway(_json_load(case.pathway_json)),
        "framework_id": (_json_load(case.pathway_json) or {}).get("matter_framework_id"),
        "consent": {
            "claimant": {
                "accepted": case.claimant_consent,
                "accepted_at": case.claimant_consent_at,
                "terms_version": case.claimant_terms_version,
                "terms_sha256": case.claimant_terms_sha256,
                "tax_id": case.claimant_tax_id,
            },
            "respondent": {
                "accepted": case.respondent_consent,
                "accepted_at": case.respondent_consent_at,
                "terms_version": case.respondent_terms_version,
                "terms_sha256": case.respondent_terms_sha256,
                "tax_id": case.respondent_tax_id,
            },
            "complete": case.claimant_consent and case.respondent_consent,
        },
        "submission": {
            "claimant": {
                "ready": bool(case.claimant_submission_ready),
                "ready_at": case.claimant_submission_ready_at,
            },
            "respondent": {
                "ready": bool(case.respondent_submission_ready),
                "ready_at": case.respondent_submission_ready_at,
            },
            "complete": bool(
                case.claimant_submission_ready and case.respondent_submission_ready
            ),
        },
        "steward": _json_load(case.steward_json),
        "contradictory": {
            "complete": bool(documents) and not pending_documents,
            "pending_document_ids": pending_documents,
            "admitted_document_ids": [
                document["id"] for document in documents if document["admitted"]
            ],
        },
        "manifest_locked": case.manifest_locked,
        "locked_manifest": _json_load(case.locked_manifest_json),
        "conciliation": conciliation_rounds[-1] if conciliation_rounds else None,
        "conciliation_rounds": conciliation_rounds,
        "organized": _json_load(case.organized_json),
        "decision": _public_decision(_json_load(case.decision_json)),
        "original_decision": original_decision,
        "review": _public_review(_json_load(case.review_json)),
        "attestation": _json_load(case.attestation_json),
        "nostr_anchor": _json_load(case.nostr_anchor_json),
        "decision_record": (_json_load(case.decision_records_json) or [None])[-1],
        "decision_records": [
            _decision_record_summary(item)
            for item in _json_load(case.decision_records_json) or []
        ],
        "verification": _json_load(case.verification_json),
        "calculation": _json_load(case.calculation_json),
        "stability": _json_load(case.stability_json),
        "procedure_conclusion": case.procedure_conclusion,
        "withdrawal": _withdrawal(case),
        "arbitral_award": award_from_audit(
            [
                audit_to_dict(event)
                for event in case.audit_events
                if event.event_type in {AWARD_SIGNED_EVENT, AWARD_DECLINED_EVENT}
            ]
        ),
        "decision_acceptances": acceptances_from_audit(
            [
                audit_to_dict(event)
                for event in case.audit_events
                if event.event_type == ACCEPTED_EVENT
            ]
        ),
        "rental_statements": [rental_statement_to_dict(item) for item in case.rental_statements],
        "decision_runs": decision_runs,
        "review_runs": [_run_to_dict(item) for item in case.review_runs],
        "appeals": [_appeal_to_dict(item) for item in case.appeals],
        "attestation_records": [
            {
                "id": item.id,
                "version": item.version,
                "supersedes_id": item.supersedes_id,
                "attestation_hash": item.attestation_hash,
                "status": item.status,
                "created_at": item.created_at.isoformat() if item.created_at else None,
            }
            for item in case.attestation_records
        ],
        "contest": {
            "contested": bool(case.contested_at),
            "contested_at": case.contested_at,
            "contested_by": case.contested_by,
        },
        "created_at": case.created_at.isoformat(),
        "updated_at": case.updated_at.isoformat(),
        "documents": documents,
        "chunks": [
            _chunk_to_dict(chunk, include_embedding=include_embeddings)
            for chunk in case.chunks
        ],
        "audit_log": [audit_to_dict(event) for event in case.audit_events],
        "participants": [
            {
                "role": member.role,
                "display_name": member.user.display_name,
                "email": member.user.email,
                "joined_at": member.joined_at.isoformat(),
            }
            for member in case.members
        ],
        "invitations": [invitation_to_dict(item) for item in case.invitations],
        "deadlines": [deadline_to_dict(item) for item in case.deadlines],
        "notifications": [notification_to_dict(item) for item in case.notifications],
    }


def _decision_record_summary(record: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "record_number": record.get("record_number"),
        "record_hash": record.get("record_hash"),
        "outcome_kind": (record.get("outcome") or {}).get("kind"),
        "issued_at_utc": record.get("issued_at_utc"),
        "supersedes_record_hash": record.get("supersedes_record_hash"),
    }


def save_decision_record(db: Session, case: Case, record: Dict[str, Any]) -> Case:
    """Acrescenta uma versão do auto. Versões anteriores nunca são apagadas:
    uma correção por recurso emite novo auto que aponta para o anterior."""
    records = list(_json_load(case.decision_records_json) or [])
    records.append(record)
    case.decision_records_json = _json_dump(records)
    append_audit(
        db,
        case,
        "decision_record_issued",
        {
            "record_number": record.get("record_number"),
            "record_hash": record.get("record_hash"),
            "outcome_kind": (record.get("outcome") or {}).get("kind"),
            "supersedes_record_hash": record.get("supersedes_record_hash"),
            "signature_algorithm": record.get("signature_algorithm"),
        },
    )
    db.commit()
    return get_case(db, case.id)


def audit_to_dict(event: AuditEvent) -> Dict[str, Any]:
    return {
        "event_type": event.event_type,
        "timestamp_utc": event.timestamp_utc,
        "payload": _json_load(event.payload_json, {}),
        "previous_hash": event.previous_hash,
        "event_hash": event.event_hash,
    }


def _public_decision(value: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not value:
        return value
    return public_decision_view(value)


def _public_review(value: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    if not value:
        return value
    return public_review_view(value)


def _run_to_dict(item) -> Dict[str, Any]:
    payload = _json_load(getattr(item, "payload_json", None), {}) or {}
    if "material_findings" in payload or "framework_id" in payload:
        public_payload = _public_decision(payload)
    elif payload:
        public_payload = _public_review(payload)
    else:
        public_payload = None
    return {
        "id": item.id,
        "version": item.version,
        "supersedes_id": item.supersedes_id,
        "status": item.status,
        "role": getattr(item, "role", None),
        "execution_id": getattr(item, "execution_id", None),
        "input_hash": item.input_hash,
        "output_hash": item.output_hash,
        "outcome": getattr(item, "outcome", None) or (payload or {}).get("outcome"),
        "payload": public_payload,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "completed_at": item.completed_at.isoformat() if item.completed_at else None,
    }


def _appeal_to_dict(item: AutomaticAppeal) -> Dict[str, Any]:
    return {
        "id": item.id,
        "filed_by": item.filed_by,
        "grounds": _json_load(item.grounds_json, []),
        "original_decision_hash": item.original_decision_hash,
        "status": item.status,
        "appeal_provider": item.appeal_provider,
        "appeal_model": item.appeal_model,
        "result": _json_load(item.result_json),
        "result_hash": item.result_hash,
        "version": item.version,
        "supersedes_id": item.supersedes_id,
        "created_at": item.created_at.isoformat() if item.created_at else None,
        "completed_at": item.completed_at.isoformat() if item.completed_at else None,
    }
    return {
        "event_type": event.event_type,
        "timestamp_utc": event.timestamp_utc,
        "payload": _json_load(event.payload_json, {}),
        "previous_hash": event.previous_hash,
        "event_hash": event.event_hash,
    }


def _case_query(db: Session):
    return db.query(Case).options(
        selectinload(Case.documents),
        selectinload(Case.chunks),
        selectinload(Case.audit_events),
        selectinload(Case.members).selectinload(CaseMember.user),
        selectinload(Case.invitations),
        selectinload(Case.deadlines),
        selectinload(Case.notifications),
        selectinload(Case.decision_runs),
        selectinload(Case.review_runs),
        selectinload(Case.verifications),
        selectinload(Case.appeals),
        selectinload(Case.attestation_records),
        selectinload(Case.llm_executions),
        selectinload(Case.rental_statements),
    )


def save_arbitrator_acceptance(
    db: Session,
    case: Case,
    *,
    user_id: str,
    display_name: str,
    tax_id: str,
    qualification: str,
    disclosure: str,
) -> Case:
    pathway = record_acceptance(
        _json_load(case.pathway_json) or {},
        user_id=user_id,
        display_name=display_name,
        tax_id=tax_id,
        qualification=qualification,
        disclosure=disclosure,
    )
    case.pathway_json = json.dumps(pathway, ensure_ascii=False)
    arbitrator = pathway["arbitrator"]
    # A trilha guarda o hash da identidade e da declaração, não o CPF.
    append_audit(
        db,
        case,
        "arbitrator_accepted",
        {
            "user_id": user_id,
            "display_name": display_name,
            "identity_sha256": arbitrator["identity_sha256"],
            "disclosure_sha256": arbitrator["disclosure_sha256"],
        },
    )
    db.commit()
    return get_case(db, case.id)


def save_arbitrator_confirmation(
    db: Session, case: Case, *, party: str, terms_version: str
) -> Case:
    pathway = record_confirmation(
        _json_load(case.pathway_json) or {}, party=party, terms_version=terms_version
    )
    case.pathway_json = json.dumps(pathway, ensure_ascii=False)
    append_audit(
        db,
        case,
        "arbitrator_confirmed",
        {
            "party": party,
            "identity_sha256": pathway["arbitrator"]["identity_sha256"],
            "terms_version": terms_version,
        },
    )
    db.commit()
    return get_case(db, case.id)


def save_arbitral_award(
    db: Session, case: Case, *, adopted: bool, payload: Dict[str, Any]
) -> Case:
    append_audit(
        db,
        case,
        AWARD_SIGNED_EVENT if adopted else AWARD_DECLINED_EVENT,
        payload,
    )
    db.commit()
    return get_case(db, case.id)


def save_decision_acceptance(
    db: Session, case: Case, *, payload: Dict[str, Any]
) -> Case:
    """Grava o acatamento da decisão por uma parte. Só a trilha o guarda: ela
    é encadeada por hash e não há coluna paralela que possa divergir dela."""
    append_audit(db, case, ACCEPTED_EVENT, payload)
    db.commit()
    return get_case(db, case.id)


WITHDRAWAL_EVENT = "withdrawn_to_court"


def _withdrawal(case: Case) -> Optional[Dict[str, Any]]:
    """Opção de uma parte pela via judicial, lida da trilha de auditoria.

    A trilha é a fonte: o evento é encadeado por hash e não pode ser
    reescrito, então não há coluna paralela que possa divergir dele.
    """
    if case.status != "withdrawn":
        return None
    for event in reversed(case.audit_events):
        if event.event_type == WITHDRAWAL_EVENT:
            payload = _json_load(event.payload_json, {})
            return {
                "party": payload.get("party"),
                "reason": payload.get("reason") or "",
                "previous_status": payload.get("previous_status"),
                "recorded_at": event.timestamp_utc,
            }
    return None


def record_withdrawal(
    db: Session,
    case: Case,
    party: str,
    reason: str,
) -> Optional[Case]:
    """Encerra o caso porque uma parte optou pela via judicial.

    É um UPDATE condicional: só sai do estado em que estava se nenhuma etapa
    entrou em processamento nesse meio-tempo. Devolve None se perdeu a corrida.
    """
    previous_status = case.status
    updated = (
        db.query(Case)
        .filter(Case.id == case.id, Case.status == previous_status)
        .update(
            {
                Case.status: "withdrawn",
                Case.procedure_conclusion: "withdrawn",
                Case.processing_started_at: None,
                Case.row_version: Case.row_version + 1,
            },
            synchronize_session=False,
        )
    )
    if not updated:
        db.rollback()
        return None
    db.refresh(case)
    append_audit(
        db,
        case,
        WITHDRAWAL_EVENT,
        {
            "party": party,
            "reason": reason,
            "previous_status": previous_status,
            "manifest_locked": bool(case.manifest_locked),
        },
    )
    db.commit()
    return get_case(db, case.id)


def authorize_offset(
    db: Session, case: Case, party: str, statement: Optional[str], statement_sha256: Optional[str]
) -> bool:
    """Grava (ou retira, sem `statement`) a autorização de uma parte para
    descontar os débitos da caução. False se a trava já começou.

    O caso é relido sob a trava da linha: as duas partes podem autorizar ao
    mesmo tempo e uma não pode apagar a outra.
    """
    db.query(Case).filter(Case.id == case.id).with_for_update().first()
    db.refresh(case)
    pathway = _json_load(case.pathway_json) or {}
    given = dict(pathway.get("offset_authorization") or {})
    if bool(given.get(party)) == bool(statement) and case.status == "draft":
        db.rollback()
        return True
    given.pop(party, None)
    if statement:
        given[party] = {"authorized_at": datetime.now(timezone.utc).isoformat(),
                        "statement": statement, "statement_sha256": statement_sha256}
    pathway["offset_authorization"] = given
    claimed = db.query(Case).filter(
        Case.id == case.id, Case.status == "draft", Case.manifest_locked.is_(False),
        Case.row_version == case.row_version,
    ).update(
        {Case.pathway_json: json.dumps(pathway, ensure_ascii=False),
         Case.row_version: Case.row_version + 1},
        synchronize_session=False,
    )
    if not claimed:
        db.rollback()
        return False
    db.refresh(case)
    append_audit(db, case, "rental_offset_authorized" if statement else "rental_offset_withdrawn",
                 {"party": party, "statement_sha256": statement_sha256, "complete": len(given) == 2})
    db.commit()
    return True


def declare_tenant(
    db: Session, case: Case, party: str, tenant_party: str, reset: str
) -> Optional[bool]:
    """Troca o inquilino declarado. Devolve se o aceite de `reset` caiu, ou
    None se a trava já começou.

    O UPDATE é condicional ao rascunho: a leitura dos documentos demora, e uma
    troca no meio dela deixaria a conta travada com o papel antigo.
    """
    pathway = _json_load(case.pathway_json) or {}
    pathway["tenant_party"] = tenant_party
    # O aceite de `reset` cai, e com ele a autorização de desconto que ele deu.
    if (pathway.get("offset_authorization") or {}).get(reset):
        pathway["offset_authorization"] = {
            k: v for k, v in pathway["offset_authorization"].items() if k != reset}
    claimed = db.query(Case).filter(
        Case.id == case.id, Case.status == "draft", Case.manifest_locked.is_(False)
    ).update(
        {Case.pathway_json: json.dumps(pathway, ensure_ascii=False),
         Case.row_version: Case.row_version + 1},
        synchronize_session=False,
    )
    if not claimed:
        db.rollback()
        return None
    db.refresh(case)
    dropped = bool(getattr(case, f"{reset}_consent"))
    if dropped:
        for field in ("consent", "consent_at", "terms_version", "terms_sha256"):
            setattr(case, f"{reset}_{field}", False if field == "consent" else None)
    append_audit(db, case, "rental_roles_declared",
                 {"party": party, "tenant_party": tenant_party, "consent_reset": reset if dropped else None})
    db.commit()
    return dropped


def create_case(
    db: Session,
    title: str,
    claimant: str,
    respondent: str,
    claimant_token_hash: str,
    respondent_token_hash: str,
    manager_token_hash: str,
    pathway: Optional[Dict[str, Any]] = None,
) -> Case:
    case = Case(
        id=str(uuid.uuid4()),
        title=title.strip(),
        claimant=claimant.strip(),
        respondent=respondent.strip(),
        claimant_token_hash=claimant_token_hash,
        respondent_token_hash=respondent_token_hash,
        manager_token_hash=manager_token_hash,
        status="draft",
        pathway_json=json.dumps(pathway, ensure_ascii=False) if pathway else None,
    )
    db.add(case)
    db.flush()
    created_payload: Dict[str, Any] = {"title": case.title}
    if pathway:
        created_payload["pathway"] = {
            "entry_point": pathway.get("entry_point"),
            "lawsuit": pathway.get("lawsuit"),
            "matter_framework_id": pathway.get("matter_framework_id"),
            "consumer_party": pathway.get("consumer_party"),
        }
        if pathway.get("tenant_party"):
            created_payload["pathway"]["tenant_party"] = pathway["tenant_party"]
    append_audit(db, case, "case_created", created_payload)
    db.commit()
    return get_case(db, case.id)


def get_case(db: Session, case_id: str) -> Optional[Case]:
    return _case_query(db).filter(Case.id == case_id).one_or_none()


def get_document(
    db: Session,
    case_id: str,
    document_id: str,
) -> Optional[Document]:
    return (
        db.query(Document)
        .filter(Document.case_id == case_id, Document.id == document_id)
        .one_or_none()
    )


def list_cases(db: Session) -> List[Case]:
    return _case_query(db).order_by(Case.created_at.desc()).all()


def append_audit(
    db: Session,
    case: Case,
    event_type: str,
    payload: Dict[str, Any],
) -> AuditEvent:
    previous = (
        db.query(AuditEvent)
        .filter(AuditEvent.case_id == case.id)
        .order_by(AuditEvent.id.desc())
        .first()
    )
    event = build_audit_event(
        event_type,
        payload,
        previous_hash=previous.event_hash if previous else "",
    )
    record = AuditEvent(
        case_id=case.id,
        event_type=event_type,
        timestamp_utc=event["timestamp_utc"],
        payload_json=_json_dump(payload) or "{}",
        previous_hash=event["previous_hash"],
        event_hash=event["event_hash"],
    )
    db.add(record)
    db.flush()
    # Avisa por e-mail quem precisa agir por causa deste ato, na mesma transação.
    from app.notifications.rules import on_audit_event

    on_audit_event(db, case, record, payload)
    return record


def add_document(
    db: Session,
    case: Case,
    name: str,
    content: str,
    document_hash: str,
    chunk_records: List[Dict[str, Any]],
    submitted_by: str,
    material_type: str,
    purpose: str,
    original_bytes: Optional[bytes] = None,
    original_filename: Optional[str] = None,
    original_media_type: Optional[str] = None,
    text_source: Optional[str] = None,
    caption: Optional[str] = None,
) -> Document:
    sequence = len(case.documents) + 1
    document_id = f"{case.id[:8]}-D{sequence}"

    # Grava os bytes no object store antes de persistir a referência. Uma
    # eventual falha após esta etapa deixa apenas um objeto órfão (coletável),
    # nunca uma linha apontando para conteúdo inexistente.
    storage = get_document_storage()
    content_bytes = content.encode("utf-8")
    content_key = build_content_key(case.id, document_id)
    storage.put(content_key, content_bytes, "text/plain; charset=utf-8")

    original_key = None
    if original_bytes is not None:
        original_key = build_original_key(
            case.id, document_id, original_filename or name
        )
        storage.put(
            original_key,
            original_bytes,
            original_media_type or "application/octet-stream",
        )

    document = Document(
        id=document_id,
        case_id=case.id,
        name=name,
        content_key=content_key,
        original_key=original_key,
        original_media_type=original_media_type,
        text_source=text_source,
        caption=caption or None,
        byte_size=len(content_bytes),
        sha256=document_hash,
        submitted_by=submitted_by,
        material_type=material_type,
        purpose=purpose,
        disclosed_at=datetime.now(timezone.utc).isoformat(),
        chunks_count=len(chunk_records),
    )
    db.add(document)
    for index, record in enumerate(chunk_records, start=1):
        db.add(
            Chunk(
                id=f"{document_id}-C{index}",
                case_id=case.id,
                document_id=document.id,
                text=encrypt_chunk_text(record["text"]),
                sha256=record["sha256"],
                embedding_json=_json_dump(record.get("embedding")),
                embedding_error=record.get("embedding_error", False),
            )
        )
    append_audit(
        db,
        case,
        "document_added",
        {
            "document_id": document.id,
            "name": name,
            "sha256": document_hash,
            "submitted_by": submitted_by,
            "material_type": material_type,
            "chunks_count": len(chunk_records),
        },
    )
    append_audit(
        db,
        case,
        "evidence_disclosed",
        {
            "document_id": document.id,
            "submitted_by": submitted_by,
            "disclosed_to": (
                "respondent" if submitted_by == "claimant" else "claimant"
            ),
            "sha256": document_hash,
        },
    )
    db.commit()
    db.refresh(document)
    return document


def record_consent(
    db: Session,
    case: Case,
    party: str,
    accepted: bool,
    terms_version: str,
    terms_sha256: str,
    tax_id: Optional[str] = None,
    elects_arbitration: Optional[bool] = None,
) -> Case:
    """Registra o aceite com a versão E o hash do texto exibido à parte. Sem o
    hash não há como provar depois o que foi aceito.

    O CPF/CNPJ fica no caso para qualificar a parte no auto da decisão. A
    trilha de auditoria guarda só o hash dele: basta para provar qual documento
    foi declarado sem espalhar o número por cada evento.
    """
    now = datetime.now(timezone.utc).isoformat()
    setattr(case, f"{party}_consent", accepted)
    setattr(case, f"{party}_consent_at", now if accepted else None)
    setattr(case, f"{party}_terms_version", terms_version if accepted else None)
    setattr(case, f"{party}_terms_sha256", terms_sha256 if accepted else None)
    if accepted and tax_id:
        setattr(case, f"{party}_tax_id", tax_id)
    event_payload = {
        "party": party,
        "accepted": accepted,
        "terms_version": terms_version,
        "terms_sha256": terms_sha256,
    }
    declared_tax_id = getattr(case, f"{party}_tax_id") if accepted else None
    if declared_tax_id:
        event_payload["tax_id_sha256"] = sha256_text(declared_tax_id)
    pathway = _json_load(case.pathway_json)
    if accepted and pathway and pathway.get("tenant_party"):
        # Aderir confirma os papéis exibidos.
        event_payload["tenant_party"] = pathway["tenant_party"]
    if pathway is not None:
        # A escolha pela arbitragem acompanha o aceite: retirado o aceite, a
        # escolha cai junto. `None` mantém a escolha anterior.
        if not accepted:
            pathway = clear_election(pathway, party)
            if (pathway.get("offset_authorization") or {}).get(party):
                pathway["offset_authorization"] = {
                    k: v for k, v in pathway["offset_authorization"].items() if k != party}
        elif elects_arbitration is not None:
            pathway = record_election(
                pathway,
                party=party,
                elected=elects_arbitration,
                terms_version=terms_version,
                terms_sha256=terms_sha256,
            )
            event_payload["elects_arbitration"] = bool(elects_arbitration)
        case.pathway_json = json.dumps(pathway, ensure_ascii=False)
    append_audit(
        db,
        case,
        "consent_accepted" if accepted else "consent_withdrawn",
        event_payload,
    )
    db.commit()
    return get_case(db, case.id)


def record_submission_ready(
    db: Session,
    case: Case,
    party: str,
    ready: bool,
) -> Case:
    """A parte declara que encerrou (ou reabriu) a própria apresentação.

    Não trava o caso. Quem trava é o gestor, quando as duas declarações e o
    contraditório existem.
    """
    current = bool(getattr(case, f"{party}_submission_ready"))
    if current == ready:
        return case
    now = datetime.now(timezone.utc).isoformat() if ready else None
    setattr(case, f"{party}_submission_ready", ready)
    setattr(case, f"{party}_submission_ready_at", now)
    append_audit(
        db,
        case,
        "submission_ready" if ready else "submission_reopened",
        {"party": party, "ready": ready},
    )
    db.commit()
    return get_case(db, case.id)


def save_steward_state(
    db: Session,
    case: Case,
    decision: Dict[str, Any],
    state: str,
) -> Case:
    """Grava a última condução do gestor. Não é uma etapa do mérito."""
    stage_by_action = {
        "conciliate": "conciliation",
        "organize": "organize",
        "decide": "decide",
        "review": "review",
    }
    payload: Dict[str, Any] = {
        "action": decision.get("action"),
        "reason": decision.get("reason"),
        "waiting_on": decision.get("waiting_on") or [],
        "document_ids": decision.get("document_ids") or [],
        "allowed_actions": decision.get("allowed_actions") or [],
        "state": state,
        "actor": "steward",
        "execution": decision.get("execution") or {},
        "at": datetime.now(timezone.utc).isoformat(),
    }
    stage = stage_by_action.get(str(decision.get("action")))
    if state == "processing" and stage:
        payload["stage"] = stage
        payload["poll"] = f"/cases/{case.id}/stage/{stage}"
    case.steward_json = _json_dump(payload)
    db.commit()
    return get_case(db, case.id)


def acknowledge_document(
    db: Session,
    case: Case,
    document: Document,
    party: str,
) -> Document:
    now = datetime.now(timezone.utc).isoformat()
    document.acknowledged_at = now
    document.acknowledged_by = party
    append_audit(
        db,
        case,
        "notice_acknowledged",
        {"document_id": document.id, "party": party},
    )
    db.commit()
    db.refresh(document)
    return document


def respond_to_document(
    db: Session,
    case: Case,
    document: Document,
    party: str,
    response_status: str,
    response_text: str,
) -> Document:
    document.response_status = response_status
    document.response_text = response_text
    document.responded_at = datetime.now(timezone.utc).isoformat()
    append_audit(
        db,
        case,
        "response_submitted",
        {
            "document_id": document.id,
            "party": party,
            "response_status": response_status,
            "response_sha256": (
                hashlib.sha256(response_text.encode("utf-8")).hexdigest()
                if response_text
                else None
            ),
        },
    )
    db.commit()
    db.refresh(document)
    return document


def admit_document(
    db: Session,
    case: Case,
    document: Document,
) -> Document:
    document.admitted = True
    document.admitted_at = datetime.now(timezone.utc).isoformat()
    append_audit(
        db,
        case,
        "evidence_admitted",
        {
            "document_id": document.id,
            "sha256": document.sha256,
            "actor": "steward",
        },
    )
    db.commit()
    db.refresh(document)
    return document


def lock_manifest(db: Session, case: Case, manifest: Dict[str, Any]) -> Case:
    case.locked_manifest_json = _json_dump(manifest)
    case.manifest_locked = True
    case.status = "locked"
    append_audit(
        db,
        case,
        "manifest_locked",
        {
            "manifest_hash": manifest["manifest_hash"],
            "platform_signature": manifest["platform_signature"],
        },
    )
    db.commit()
    return get_case(db, case.id)


def save_stage(
    db: Session,
    case: Case,
    field: str,
    value: Dict[str, Any],
    status: str,
    event_type: str,
    event_payload: Dict[str, Any],
) -> Case:
    setattr(case, field, _json_dump(value))
    case.status = status
    append_audit(db, case, event_type, event_payload)
    db.commit()
    return get_case(db, case.id)


def save_calculation(
    db: Session,
    case: Case,
    value: Dict[str, Any],
    event_type: str,
    event_payload: Dict[str, Any],
) -> Case:
    """Grava a extração/memória de cálculo sem mexer no status do caso."""
    case.calculation_json = _json_dump(value)
    append_audit(db, case, event_type, event_payload)
    db.commit()
    return get_case(db, case.id)


def save_nostr_anchor(db: Session, case: Case, anchor: Dict[str, Any]) -> Case:
    """Registra a âncora Nostr da attestation. Não altera `case.status`: é
    metadado complementar, não uma etapa do fluxo do procedimento."""
    case.nostr_anchor_json = _json_dump(anchor)
    append_audit(
        db,
        case,
        "attestation_anchored_nostr",
        {"event_id": anchor.get("event_id"), "relays": anchor.get("relays")},
    )
    db.commit()
    return get_case(db, case.id)


def register_contest(
    db: Session,
    case: Case,
    contested_by: str,
    reason: str,
) -> Case:
    contested_at = datetime.now(timezone.utc).isoformat()
    case.contested_at = contested_at
    case.contested_by = contested_by
    case.status = "contested"
    append_audit(
        db,
        case,
        "contest_registered",
        {
            "contested_by": contested_by,
            "contested_at": contested_at,
            "reason": reason,
        },
    )
    db.commit()
    return get_case(db, case.id)


def revert_contest(
    db: Session,
    case: Case,
    appeal_id: str,
    status: str,
    reason: str,
) -> Case:
    """Desfaz a abertura de um recurso cuja execução falhou.

    A marca de contestação e a linha do recurso são gravadas antes de o
    recurso rodar, para que a idempotência funcione. Se a execução falha,
    deixá-las no lugar tem dois efeitos ruins: a repetição da chamada volta
    cedo com um recurso vazio, e a tentativa frustrada consome a cota de
    `MAX_APPEALS_PER_ATTESTATION`. A tentativa fica registrada na auditoria;
    o que sai é só o estado que impediria outra.
    """
    appeal = (
        db.query(AutomaticAppeal)
        .filter(
            AutomaticAppeal.case_id == case.id,
            AutomaticAppeal.id == appeal_id,
        )
        .one_or_none()
    )
    if appeal is not None and not appeal.result_json:
        db.delete(appeal)

    case.contested_at = None
    case.contested_by = None
    case.status = status
    case.processing_started_at = None
    case.row_version = (case.row_version or 1) + 1
    db.add(case)
    append_audit(
        db,
        case,
        "contest_attempt_failed",
        {"appeal_id": appeal_id, "error": reason, "restored_status": status},
    )
    db.commit()
    return get_case(db, case.id)


def next_decision_version(db: Session, case_id: str) -> int:
    current = (
        db.query(DecisionRun)
        .filter(DecisionRun.case_id == case_id)
        .order_by(DecisionRun.version.desc())
        .first()
    )
    return (current.version + 1) if current else 1


def _locked_model(case: Case, agent: str) -> Dict[str, Any]:
    manifest = _json_load(case.locked_manifest_json) or {}
    block = (manifest.get("model_policy") or {}).get(agent)
    return block if isinstance(block, dict) else {}


def _expected_cost(case: Case, agent: str) -> Optional[int]:
    value = _locked_model(case, agent).get("expected_cost_usd")
    return round(value * 1e6) if value is not None else None


def _execution_cost(case: Case, execution: Dict[str, Any], agent: str) -> Optional[int]:
    """Custo cobrado. Sem ele, tokens × preços travados; sem preço, desconhecido."""
    usage = execution.get("usage") or {}
    if usage.get("cost_usd") is not None:
        return round(usage["cost_usd"] * 1e6)
    if usage.get("mixed_models"):
        return None
    block = _locked_model(case, agent)
    # Com troca de modelo, os preços do titular não valem.
    used = next((item for item in [block, *(block.get("alternates") or [])]
                 if item.get("model") == execution.get("model")), {})
    prices = used.get("prices") or {}
    if None in (prices.get("prompt"), prices.get("completion"), usage.get("input_tokens"), usage.get("output_tokens")):
        return None
    return round(usage["input_tokens"] * prices["prompt"] + usage["output_tokens"] * prices["completion"]
                 + (prices.get("request") or 0) * 1e6)


def persist_llm_execution(
    db: Session,
    case: Case,
    execution: Dict[str, Any],
    *,
    agent: str,
    task: str = "",
    input_hash: Optional[str] = None,
    output_hash: Optional[str] = None,
    status: str = "completed",
) -> LLMExecution:
    record = LLMExecution(
        id=str(uuid.uuid4()),
        case_id=case.id,
        agent=agent,
        task=task or agent,
        requested_provider=execution.get("provider_requested") or "",
        requested_model=execution.get("model_requested") or "",
        effective_provider=execution.get("provider") or execution.get("mode") or "",
        effective_model=execution.get("model"),
        provider_response_id=execution.get("response_id"),
        prompt_tokens=(execution.get("usage") or {}).get("input_tokens"),
        completion_tokens=(execution.get("usage") or {}).get("output_tokens"),
        total_tokens=(execution.get("usage") or {}).get("total_tokens"),
        latency_ms=execution.get("latency_ms"),
        attempts=int(execution.get("attempts") or 1),
        fallback_used=bool(execution.get("fallback_used")),
        fallback_reason=execution.get("fallback_reason"),
        status=status,
        cost_microusd=_execution_cost(case, execution, agent),
        expected_cost_microusd=_expected_cost(case, agent),
        escalated=bool(execution.get("escalated")),
        input_hash=input_hash,
        output_hash=output_hash,
        completed_at=datetime.now(timezone.utc),
    )
    db.add(record)
    db.flush()
    return record


def persist_decision_run(
    db: Session,
    case: Case,
    payload: Dict[str, Any],
    *,
    status: str,
    role: str = "judge",
    supersedes_id: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    provenance: Optional[Dict[str, Any]] = None,
    input_hash: Optional[str] = None,
    output_hash: Optional[str] = None,
) -> DecisionRun:
    version = next_decision_version(db, case.id)
    record = DecisionRun(
        id=str(uuid.uuid4()),
        case_id=case.id,
        version=version,
        supersedes_id=supersedes_id,
        status=status,
        role=role,
        execution_id=(payload.get("execution") or {}).get("execution_id"),
        idempotency_key=idempotency_key,
        input_hash=input_hash,
        output_hash=output_hash or (provenance or {}).get("decision_payload_hash"),
        payload_json=_json_dump(payload),
        provenance_json=_json_dump(provenance),
        completed_at=datetime.now(timezone.utc),
    )
    db.add(record)
    db.flush()
    case.current_decision_run_id = record.id
    return record


def persist_review_run(
    db: Session,
    case: Case,
    payload: Dict[str, Any],
    *,
    status: str,
    decision_run_id: Optional[str] = None,
    input_hash: Optional[str] = None,
    output_hash: Optional[str] = None,
) -> AutomaticReviewRun:
    current = (
        db.query(AutomaticReviewRun)
        .filter(AutomaticReviewRun.case_id == case.id)
        .order_by(AutomaticReviewRun.version.desc())
        .first()
    )
    record = AutomaticReviewRun(
        id=str(uuid.uuid4()),
        case_id=case.id,
        decision_run_id=decision_run_id or case.current_decision_run_id,
        version=(current.version + 1) if current else 1,
        supersedes_id=current.id if current else None,
        status=status,
        outcome=payload.get("outcome"),
        execution_id=(payload.get("execution") or {}).get("execution_id"),
        input_hash=input_hash,
        output_hash=output_hash,
        payload_json=_json_dump(payload),
        completed_at=datetime.now(timezone.utc),
    )
    db.add(record)
    db.flush()
    case.current_review_run_id = record.id
    return record


def persist_verification(
    db: Session,
    case: Case,
    result: Dict[str, Any],
    *,
    result_hash: str,
    decision_run_id: Optional[str] = None,
) -> DecisionVerification:
    record = DecisionVerification(
        id=str(uuid.uuid4()),
        case_id=case.id,
        decision_run_id=decision_run_id or case.current_decision_run_id,
        valid=bool(result.get("valid")),
        result_json=_json_dump(result) or "{}",
        result_hash=result_hash,
        execution_id=result.get("execution_id"),
    )
    db.add(record)
    case.verification_json = _json_dump(result)
    db.flush()
    return record


def persist_appeal(
    db: Session,
    case: Case,
    *,
    filed_by: str,
    grounds: List[Any],
    original_decision_hash: str,
    idempotency_key: Optional[str] = None,
    status: str = "filed",
) -> AutomaticAppeal:
    current = (
        db.query(AutomaticAppeal)
        .filter(AutomaticAppeal.case_id == case.id)
        .order_by(AutomaticAppeal.version.desc())
        .first()
    )
    record = AutomaticAppeal(
        id=str(uuid.uuid4()),
        case_id=case.id,
        filed_by=filed_by,
        grounds_json=_json_dump(grounds) or "[]",
        original_decision_hash=original_decision_hash,
        status=status,
        idempotency_key=idempotency_key,
        version=(current.version + 1) if current else 1,
        supersedes_id=current.id if current else None,
    )
    db.add(record)
    db.flush()
    return record


def complete_appeal(
    db: Session,
    appeal: AutomaticAppeal,
    result: Dict[str, Any],
    *,
    result_hash: str,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    status: str = "completed",
) -> AutomaticAppeal:
    appeal.result_json = _json_dump(result)
    appeal.result_hash = result_hash
    appeal.status = status
    appeal.appeal_provider = provider
    appeal.appeal_model = model
    appeal.execution_id = (result.get("execution") or {}).get("execution_id")
    appeal.completed_at = datetime.now(timezone.utc)
    db.add(appeal)
    db.flush()
    return appeal


def persist_attestation_record(
    db: Session,
    case: Case,
    attestation: Dict[str, Any],
    *,
    decision_run_id: Optional[str] = None,
    review_run_id: Optional[str] = None,
    verification_id: Optional[str] = None,
    appeal_id: Optional[str] = None,
) -> AttestationRecord:
    current = (
        db.query(AttestationRecord)
        .filter(AttestationRecord.case_id == case.id)
        .order_by(AttestationRecord.version.desc())
        .first()
    )
    record = AttestationRecord(
        id=str(uuid.uuid4()),
        case_id=case.id,
        version=(current.version + 1) if current else 1,
        supersedes_id=current.id if current else None,
        status="issued",
        payload_json=_json_dump(attestation) or "{}",
        attestation_hash=attestation.get("attestation_hash") or "",
        decision_run_id=decision_run_id or case.current_decision_run_id,
        review_run_id=review_run_id or case.current_review_run_id,
        verification_id=verification_id,
        appeal_id=appeal_id,
    )
    db.add(record)
    db.flush()
    return record


def find_appeal_by_idempotency(
    db: Session,
    case_id: str,
    idempotency_key: str,
) -> Optional[AutomaticAppeal]:
    if not idempotency_key:
        return None
    return (
        db.query(AutomaticAppeal)
        .filter(
            AutomaticAppeal.case_id == case_id,
            AutomaticAppeal.idempotency_key == idempotency_key,
        )
        .one_or_none()
    )


def find_appeal_by_id(
    db: Session,
    case_id: str,
    appeal_id: str,
) -> Optional[AutomaticAppeal]:
    """Recarrega o recurso em outra sessão — a etapa de recurso roda fora do
    request e não pode reusar o objeto anexado à sessão que já fechou."""
    return (
        db.query(AutomaticAppeal)
        .filter(
            AutomaticAppeal.case_id == case_id,
            AutomaticAppeal.id == appeal_id,
        )
        .one_or_none()
    )


def count_appeals(db: Session, case_id: str) -> int:
    return db.query(AutomaticAppeal).filter(AutomaticAppeal.case_id == case_id).count()
