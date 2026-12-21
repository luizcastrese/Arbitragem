"""Materiais do caso: envio, contraditório, admissão, conteúdo, originais e
busca.
"""

from __future__ import annotations

from datetime import datetime, timezone
from io import BytesIO
from typing import Dict

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from starlette.concurrency import run_in_threadpool
from sqlalchemy.orm import Session

from app.api import context as ctx
from app.api.common import (
    _assert_evidence_mutable,
    _assert_not_purged,
    _assert_procedure_open,
    _case_or_404,
    _counterparty,
    _document_or_404,
    _require_actor,
    _require_case_view,
    _require_steward_actuator,
    _retrieve,
)
from app.api.steward import _conduct_steward
from app.core.hashing import sha256_text
from app.core.signed_url import (
    SignedUrlError,
    sign_download_token,
    verify_download_token,
)
from app.db.access_repository import create_notification
from app.db.repository import (
    acknowledge_document as persist_acknowledgement,
    add_document as persist_document,
    admit_document as persist_admission,
    case_to_dict,
    document_to_dict,
    get_case,
    load_document_original,
    record_submission_ready,
    respond_to_document as persist_response,
)
from app.db.session import get_db
from app.documents.chunker import chunk_text
from app.documents.embeddings import build_embedding
from app.documents.reader import OCR_MAX_PAGES, PDF, UnreadableFile, media_type_of, read_upload
from app.documents.storage import StorageError, get_document_storage
from app.schemas import AddDocumentRequest, EvidenceActionRequest

router = APIRouter()


def _process_document(
    db: Session,
    case,
    name: str,
    content: str,
    submitted_by: str,
    material_type: str,
    purpose: str,
    original_bytes: bytes | None = None,
    original_filename: str | None = None,
    original_media_type: str | None = None,
    text_source: str | None = None,
    caption: str | None = None,
) -> Dict:
    if case.manifest_locked:
        raise HTTPException(
            status_code=409,
            detail="Documentos não podem mudar após o manifesto ser travado",
        )

    chunks = chunk_text(content)
    if not chunks:
        raise HTTPException(status_code=400, detail="Documento sem texto legível")

    chunk_records = []
    for chunk in chunks:
        record = {
            "text": chunk,
            "sha256": sha256_text(chunk),
            "embedding": None,
            "embedding_error": False,
        }
        if ctx.settings.embeddings_enabled:
            try:
                record["embedding"] = build_embedding(chunk)
            except Exception:
                record["embedding_error"] = True
        chunk_records.append(record)

    document = persist_document(
        db=db,
        case=case,
        name=name.strip() or "documento",
        content=content,
        document_hash=sha256_text(content),
        chunk_records=chunk_records,
        submitted_by=submitted_by,
        material_type=material_type,
        purpose=purpose,
        original_bytes=original_bytes,
        original_filename=original_filename,
        original_media_type=original_media_type,
        text_source=text_source,
        caption=caption,
    )
    counterparty = "respondent" if submitted_by == "claimant" else "claimant"
    create_notification(
        db,
        case.id,
        counterparty,
        "evidence_disclosed",
        "Novo material disponível para manifestação",
        f"{name} foi apresentado. Confirme a ciência e registre sua resposta.",
    )
    return document_to_dict(document, include_content=False)


@router.post("/cases/{case_id}/documents/text", status_code=201)
def add_text_document(
    case_id: str,
    payload: AddDocumentRequest,
    x_actor_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    case = _case_or_404(db, case_id)
    _require_actor(db, case, x_actor_token, payload.submitted_by)
    _assert_procedure_open(case)
    document = _process_document(
        db,
        case,
        payload.name,
        payload.content,
        payload.submitted_by,
        payload.material_type,
        payload.purpose,
    )
    _reopen_submission_if_ready(db, case_id, payload.submitted_by)
    return {"message": "Documento adicionado", "document": document}


TEXT_SOURCE_LABELS = {
    "texto": "Texto lido do PDF",
    "ocr": "Texto lido por OCR",
    "legenda": "Sem texto legível: vale só a legenda de quem enviou",
    "sem_texto": "Sem texto legível",
}


async def _upload(
    db: Session,
    case_id: str,
    file: UploadFile,
    submitted_by: str,
    material_type: str,
    purpose: str,
    caption: str,
    x_actor_token: str,
    only_pdf: bool = False,
) -> Dict:
    case = _case_or_404(db, case_id)
    filename = file.filename or ("documento.pdf" if only_pdf else "arquivo")
    if only_pdf and not filename.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Apenas PDFs são aceitos")
    if submitted_by not in {"claimant", "respondent"}:
        raise HTTPException(status_code=422, detail="Parte apresentadora inválida")
    if material_type not in {"evidence", "argument"}:
        raise HTTPException(status_code=422, detail="Tipo de material inválido")
    _require_actor(db, case, x_actor_token, submitted_by)
    _assert_procedure_open(case)

    file_bytes = await file.read(ctx.settings.max_upload_bytes + 1)
    if len(file_bytes) > ctx.settings.max_upload_bytes:
        raise HTTPException(status_code=413, detail="Arquivo excede o limite configurado")

    try:
        if only_pdf and media_type_of(filename, file_bytes) != PDF:
            raise UnreadableFile("Apenas PDFs são aceitos")
        # OCR leva segundos: fora do laço de eventos.
        reading = await run_in_threadpool(read_upload, filename, file_bytes, caption)
    except UnreadableFile as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    # O OCR leva segundos: o caso pode ter sido travado ou encerrado nesse
    # meio tempo. Relê antes de gravar.
    db.expire_all()
    case = _case_or_404(db, case_id)
    _assert_procedure_open(case)
    document = _process_document(
        db,
        case,
        filename,
        reading.content,
        submitted_by,
        material_type,
        purpose,
        original_bytes=file_bytes,
        original_filename=filename,
        original_media_type=reading.media_type,
        text_source=reading.text_source,
        caption=" ".join((caption or "").split()) or None,
    )
    _reopen_submission_if_ready(db, case_id, submitted_by)
    legible = reading.text_source in ("texto", "ocr")
    warning = None if legible else (
        "Não encontramos texto legível neste arquivo. A Valinor não interpreta "
        "imagens: escreva na legenda ou num documento de texto o que ele mostra."
    )
    if legible and reading.unread_pages:
        # Leitura parcial nunca passa como leitura completa.
        warning = (
            "Parte do arquivo não foi lida e não entra na análise: "
            f"página(s) {_pages(reading.unread_pages)}, digitalizada(s) sem texto "
            "legível ou em branco."
        )
        if reading.skipped_pages:
            warning += (
                f" As páginas {_pages(reading.skipped_pages)} passaram do limite de "
                f"{OCR_MAX_PAGES} páginas com leitura automática por arquivo: divida o PDF e envie o resto."
            )
    return {
        "message": "Arquivo processado",
        "document": document,
        "text_preview": reading.preview,
        "text_source": reading.text_source,
        "text_source_label": TEXT_SOURCE_LABELS[reading.text_source],
        "ocr_pages": reading.ocr_pages,
        "legible": legible,
        "unread_pages": reading.unread_pages,
        "warning": warning,
    }


def _pages(numbers) -> str:
    return ", ".join(str(number) for number in numbers)


@router.post("/cases/{case_id}/documents/pdf", status_code=201)
async def upload_pdf(
    case_id: str,
    file: UploadFile = File(...),
    submitted_by: str = Form(...),
    material_type: str = Form("evidence"),
    purpose: str = Form(""),
    caption: str = Form(""),
    x_actor_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    result = await _upload(db, case_id, file, submitted_by, material_type, purpose,
                           caption, x_actor_token, only_pdf=True)
    return dict(result, message="PDF processado")


@router.post("/cases/{case_id}/documents/file", status_code=201)
async def upload_file(
    case_id: str,
    file: UploadFile = File(...),
    submitted_by: str = Form(...),
    material_type: str = Form("evidence"),
    purpose: str = Form(""),
    caption: str = Form(""),
    x_actor_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    """PDF (com texto ou escaneado), JPG ou PNG, com legenda curta opcional.

    PDF escaneado passa por OCR quando o Tesseract está instalado. De uma foto
    só entram a legenda e o texto que o OCR ler nela: não há visão
    computacional. Sem texto legível o arquivo é aceito e a resposta avisa.
    """
    return await _upload(db, case_id, file, submitted_by, material_type, purpose,
                         caption, x_actor_token)


def _reopen_submission_if_ready(db: Session, case_id: str, party: str) -> None:
    """Material novo reabre a apresentação de quem o enviou."""
    case = get_case(db, case_id)
    if case is None or case.manifest_locked:
        return
    if getattr(case, f"{party}_submission_ready", False):
        record_submission_ready(db, case, party, False)


@router.post("/cases/{case_id}/documents/{document_id}/acknowledge")
def acknowledge_evidence(
    case_id: str,
    document_id: str,
    payload: EvidenceActionRequest,
    x_actor_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    case = _case_or_404(db, case_id)
    _assert_evidence_mutable(case)
    document = _document_or_404(db, case_id, document_id)
    expected_party = _counterparty(document)
    _require_actor(db, case, x_actor_token, expected_party)
    _assert_procedure_open(case)
    if payload.party != expected_party:
        raise HTTPException(
            status_code=403,
            detail=f"A ciência deve ser confirmada pela contraparte: {expected_party}",
        )
    if not document.disclosed_at:
        raise HTTPException(status_code=409, detail="Material ainda não disponibilizado")
    persist_acknowledgement(db, case, document, payload.party)
    return case_to_dict(
        get_case(db, case_id),
        include_content=False,
        include_embeddings=False,
    )


@router.post("/cases/{case_id}/documents/{document_id}/respond")
def respond_to_evidence(
    case_id: str,
    document_id: str,
    payload: EvidenceActionRequest,
    x_actor_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    case = _case_or_404(db, case_id)
    _assert_evidence_mutable(case)
    document = _document_or_404(db, case_id, document_id)
    expected_party = _counterparty(document)
    _require_actor(db, case, x_actor_token, expected_party)
    _assert_procedure_open(case)
    if payload.party != expected_party:
        raise HTTPException(
            status_code=403,
            detail=f"A resposta deve ser apresentada pela contraparte: {expected_party}",
        )
    if not document.acknowledged_at:
        raise HTTPException(
            status_code=409,
            detail="Confirme a ciência antes de responder ao material",
        )
    if payload.response_status != "waived" and not payload.response_text.strip():
        raise HTTPException(
            status_code=422,
            detail="Informe a manifestação ou escolha renúncia à resposta",
        )
    persist_response(
        db,
        case,
        document,
        payload.party,
        payload.response_status,
        payload.response_text,
    )
    _conduct_steward(db, get_case(db, case_id), wait=0, run_model_stages=True)
    db.expire_all()
    return case_to_dict(
        get_case(db, case_id),
        include_content=False,
        include_embeddings=False,
    )


@router.post("/cases/{case_id}/documents/{document_id}/admit")
def admit_evidence(
    case_id: str,
    document_id: str,
    x_actor_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    case = _case_or_404(db, case_id)
    _assert_procedure_open(case)
    _assert_evidence_mutable(case)
    _require_steward_actuator(x_actor_token)
    document = _document_or_404(db, case_id, document_id)
    if not document.acknowledged_at:
        raise HTTPException(status_code=409, detail="A contraparte ainda não confirmou ciência")
    if document.response_status not in {"answered", "waived", "challenged"}:
        raise HTTPException(status_code=409, detail="A oportunidade de resposta ainda está aberta")
    persist_admission(db, case, document)
    return case_to_dict(
        get_case(db, case_id),
        include_content=False,
        include_embeddings=False,
    )


@router.get("/cases/{case_id}/documents/{document_id}/content")
def get_document_content(
    case_id: str,
    document_id: str,
    x_session_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    """Devolve o teor do material para quem participa do caso.

    O detalhe do caso omite o conteúdo para manter a listagem leve; sem este
    endpoint a contraparte confirmaria ciência e responderia sem conseguir
    ler o que foi apresentado.
    """
    case = _case_or_404(db, case_id)
    _require_case_view(db, case, x_session_token)
    document = _document_or_404(db, case_id, document_id)
    _assert_not_purged(document)
    payload = document_to_dict(document, include_content=True)
    return {
        "id": payload["id"],
        "name": payload["name"],
        "content": payload.get("content") or "",
        "sha256": payload["sha256"],
        "submitted_by": payload["submitted_by"],
        "purpose": payload["purpose"],
        "has_original": payload["has_original"],
        "material_type": payload["material_type"],
    }


@router.get("/cases/{case_id}/documents/{document_id}/original")
def download_document_original(
    case_id: str,
    document_id: str,
    x_session_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    case = _case_or_404(db, case_id)
    _require_case_view(db, case, x_session_token)
    document = _document_or_404(db, case_id, document_id)
    _assert_not_purged(document)
    original = load_document_original(document)
    if original is None:
        raise HTTPException(
            status_code=404,
            detail="Este documento não possui arquivo original armazenado",
        )
    return StreamingResponse(
        BytesIO(original),
        media_type=document.original_media_type or "application/octet-stream",
        headers={
            "Content-Disposition": f'attachment; filename="{document.name}"'
        },
    )


@router.post("/cases/{case_id}/documents/{document_id}/original-url")
def issue_original_download_url(
    case_id: str,
    document_id: str,
    x_session_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    """Emite um link temporário e assinado para o arquivo original. O link
    expira em `DOWNLOAD_URL_TTL_SECONDS` e dispensa nova autenticação."""
    case = _case_or_404(db, case_id)
    _require_case_view(db, case, x_session_token)
    document = _document_or_404(db, case_id, document_id)
    _assert_not_purged(document)
    if not document.original_key:
        raise HTTPException(
            status_code=404,
            detail="Este documento não possui arquivo original armazenado",
        )
    ttl = ctx.settings.download_url_ttl_seconds
    token, expires_at = sign_download_token(
        key=document.original_key,
        filename=document.name,
        media_type=document.original_media_type or "application/octet-stream",
        expires_in=ttl,
    )
    return {
        "url": f"{ctx.settings.public_base_url}/documents/download?token={token}",
        "expires_at": datetime.fromtimestamp(expires_at, tz=timezone.utc).isoformat(),
        "expires_in": ttl,
    }


@router.get("/documents/download")
def download_via_signed_url(token: str):
    """Endpoint público: valida o token assinado e devolve o objeto (decifrado
    pela camada de storage). Sem token válido e não expirado, nega o acesso."""
    try:
        claims = verify_download_token(token)
    except SignedUrlError as exc:
        raise HTTPException(status_code=403, detail=f"Link inválido: {exc}") from exc
    try:
        data = get_document_storage().get(claims["k"])
    except StorageError as exc:
        raise HTTPException(status_code=404, detail="Objeto não encontrado") from exc
    filename = claims.get("n") or "documento"
    return StreamingResponse(
        BytesIO(data),
        media_type=claims.get("m") or "application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/cases/{case_id}/chunks")
def list_chunks(
    case_id: str,
    x_session_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    case = _case_or_404(db, case_id)
    _require_case_view(db, case, x_session_token)
    return case_to_dict(
        case, include_content=False, include_embeddings=False
    )["chunks"]


@router.get("/cases/{case_id}/retrieve")
def retrieve_chunks(
    case_id: str,
    query: str,
    method: str = "embedding",
    x_session_token: str = Header(default=""),
    db: Session = Depends(get_db),
):
    if not query.strip():
        raise HTTPException(status_code=400, detail="Consulta não pode ser vazia")
    case = _case_or_404(db, case_id)
    _require_case_view(db, case, x_session_token)
    return _retrieve(case_to_dict(case, include_content=False), query, method)
