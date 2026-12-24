"""Painel de operação: "Inteligência e seleção de modelos".

Só dados reais: catálogo gravado, benchmarks próprios feitos com o modelo de
verdade e chamadas de `llm_executions`. O que não existe volta nulo ou vazio.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.api.common import _require_admin
from app.db import admin_repository as repo
from app.db.session import get_db
from app.llm import store
from app.llm.catalog import ATTRIBUTION
from app.llm.models import normalize_openrouter_model
from app.llm.policy import CHAT_STAGES, STATES, TRANSITIONS, Policy, PolicyError, with_model_state
from app.llm.selection import SelectionInfeasible, build_context, evidence_gap, pick_from_rank
from app.llm.stage_requirements import TASKS
from app.llm.stats import wilson
from app.schemas import AdminAiModelRequest, AdminAiPolicyRequest

router = APIRouter(prefix="/admin/ai")
EDITABLE = ("weights", "min_quality", "max_critical_rate", "min_sample", "evidence_max_age_days", "budget_usd",
            "max_latency_ms", "fallback", "escalation", "selector", "catalog")


def _view(db: Session) -> Dict[str, Any]:
    policy = store.policy_from(db)
    catalog = store.stored_catalog(db)
    evidence = store.evidence_from(db, policy.payload["evidence_max_age_days"])
    observed = store.observed_from(db)
    inputs = {"policy": policy, "evidence": evidence, "observed": observed}
    ctx = build_context(catalog, **inputs)
    try:
        picks = {
            stage: {"model": item.model, "source": item.source, "unavailable": item.unavailable,
                    "alternates": [a["model"] for a in item.alternates]}
            for stage, item in pick_from_rank(catalog, **inputs).assignments.items()}
        infeasible = None
    except SelectionInfeasible as exc:
        picks, infeasible = {}, str(exc)
    listed = {m.id for m in catalog.models}
    tracked = [m for m in catalog.models if m.id in policy.payload["models"]]
    return {
        "policy": {"version": policy.version, "sha256": policy.sha256, "payload": policy.payload,
                   "history": store.policy_history(db)},
        "states": {"all": STATES, "transitions": {k: sorted(v) for k, v in TRANSITIONS.items()}},
        "stages": list(CHAT_STAGES),
        "tasks": [vars(task) for task in TASKS],
        "catalog": {
            "source": catalog.source, "fetched_at": catalog.fetched_at, "models": len(catalog.models),
            "versions": store.stored_catalogs(db), "sha256": catalog.sha256,
            "benchmarks": catalog.benchmarks_meta, "attribution": ATTRIBUTION,
            "discovered": sorted({m.id for m in catalog.chat_models() if ":" not in m.id
                                  and not m.id.startswith(("openrouter/", "~"))} - set(policy.payload["models"])),
        },
        "models": [
            {**(m.as_public()), "state": policy.state(m.id), "entry": policy.payload["models"][m.id]}
            for m in tracked
        ] + [
            {"id": name, "state": entry["state"], "entry": entry, "absent": True}
            for name, entry in policy.payload["models"].items() if name not in listed
        ],
        "ranking": {stage: [row.as_public() for row in rows] for stage, rows in ctx.candidates.items()},
        "discarded": {
            stage: {m: r for m, r in dropped.items() if m in policy.payload["models"] or m in ctx.pins.values()}
            for stage, dropped in ctx.discarded.items()},
        "picks": picks,
        "infeasible": infeasible,
        "benchmarks": [
            {"stage": r.stage, "model": r.model, "dataset": r.dataset, "split": r.split, "n": r.n,
             "correct": r.correct, "minor": r.minor, "critical": r.critical,
             "interval": list(wilson(r.correct, r.n)), "created_at": store._aware(r.created_at).isoformat()}
            for r in store.benchmark_rows(db, 200)],
        "observed": observed,
        "consumption": store.consumption_by_day(db),
    }


def _conflict(exc: Exception) -> HTTPException:
    return HTTPException(status_code=409, detail=str(exc))


@router.get("")
def ai_overview(x_session_token: str = Header(default=""), db: Session = Depends(get_db)):
    _require_admin(db, x_session_token)
    return _view(db)


@router.post("/catalog/refresh")
def ai_refresh_catalog(x_session_token: str = Header(default=""), db: Session = Depends(get_db)):
    admin = _require_admin(db, x_session_token)
    try:
        catalog = store.refresh_catalog(db)
    except RuntimeError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    repo.log_action(db, admin, "ai_catalog_refreshed", target_type="ai_catalog", target_id=catalog.sha256,
                    detail=f"{len(catalog.models)} modelos")
    return _view(db)


@router.put("/policy")
def ai_save_policy(
    payload: AdminAiPolicyRequest, x_session_token: str = Header(default=""), db: Session = Depends(get_db),
):
    """Orçamento, mínimos, pesos, escalonamento e agente seletor. Vale para
    casos travados daqui em diante; os já travados não mudam."""
    admin = _require_admin(db, x_session_token)
    unknown = sorted(set(payload.policy) - set(EDITABLE))
    if unknown:
        raise HTTPException(status_code=422, detail=f"Campos não editáveis aqui: {', '.join(unknown)}")
    merged = {**copy.deepcopy(store.policy_from(db).payload), **payload.policy}
    try:
        saved = store.save_policy(db, merged, payload.base_version, payload.reason, admin.id)
    except (PolicyError, AttributeError, KeyError, TypeError) as exc:
        detail = str(exc) if isinstance(exc, PolicyError) else "Política malformada"
        raise HTTPException(status_code=409, detail=detail) from exc
    _log(db, admin, "ai_policy_changed", saved, f"{', '.join(sorted(payload.policy))}: {payload.reason}")
    return _view(db)


@router.post("/models")
def ai_set_model_state(
    payload: AdminAiModelRequest, x_session_token: str = Header(default=""), db: Session = Depends(get_db),
):
    """Muda o estado de um modelo. Homologar exige benchmark próprio suficiente
    em cada etapa nova, ou uma exceção expressa, que fica gravada na política."""
    admin = _require_admin(db, x_session_token)
    policy = store.policy_from(db)
    model = normalize_openrouter_model(payload.model)
    if store.stored_catalog(db).by_id(model) is None and policy.state(model) == "descoberto":
        raise HTTPException(status_code=404, detail="Modelo não consta do catálogo gravado")
    basis, note = "", payload.reason
    if payload.state in ("homologado", "restrito"):
        gaps = _gaps(db, policy, model, payload.stages)
        if gaps and not payload.exception:
            raise HTTPException(status_code=409, detail="Falta evidência: " + "; ".join(gaps))
        basis = "excecao" if gaps else "benchmark"
    try:
        changed = with_model_state(policy, model, payload.state, payload.stages, basis, note)
        saved = store.save_policy(db, changed, payload.base_version, f"{model} → {payload.state}: {note}", admin.id)
    except PolicyError as exc:
        raise _conflict(exc) from exc
    _log(db, admin, "ai_model_state_changed", saved, f"{model} → {payload.state} ({basis or 'sem base'}): {note}")
    return _view(db)


def _gaps(db: Session, policy: Policy, model: str, stages: List[str]) -> List[str]:
    entry = policy.payload["models"].get(model) or {}
    # Etapas já liberadas continuam como estavam; só as novas pedem prova.
    known = set(entry.get("stages") or []) if entry.get("state") in ("homologado", "restrito") else set()
    evidence = store.evidence_from(db, policy.payload["evidence_max_age_days"])
    gaps = []
    for stage in stages:
        if stage in known or stage not in CHAT_STAGES:
            continue
        found = evidence.get(stage, {}).get(model)
        gap = evidence_gap(found, stage, policy) if found else "sem benchmark próprio"
        if gap:
            gaps.append(f"{stage}: {gap}")
    return gaps


def _log(db: Session, admin, action: str, saved: Policy, detail: str) -> None:
    repo.log_action(db, admin, action, target_type="ai_policy", target_id=str(saved.version), detail=detail)
