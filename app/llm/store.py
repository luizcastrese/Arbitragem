"""Leitura e gravação do que a seleção usa: política, catálogo, benchmarks e
desempenho observado.

A trava de um caso só lê. Sessões próprias e curtas: uma falha aqui não pode
desfazer nem prender a transação do caso.
"""

from __future__ import annotations

import json
import logging
import threading
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

from sqlalchemy import func
from sqlalchemy.exc import DatabaseError, IntegrityError, ProgrammingError
from sqlalchemy.orm import Session

from app.db.models import AiBenchmarkResult, AiCatalogSnapshot, AiPolicyVersion, LLMExecution
from app.llm.catalog import ModelCatalog, fetch_live_catalog, snapshot_catalog
from app.llm.policy import Policy, PolicyError, default_policy, validate
from app.llm.stats import latency_summary

logger = logging.getLogger("valinor.llm")

KEPT_CATALOGS = 60
RETRY_AFTER_FAILURE = timedelta(minutes=10)

_lock = threading.Lock()
_catalog: Optional[ModelCatalog] = None
_catalog_checked: Optional[datetime] = None


def _session() -> Session:
    from app.api.background import _job_session

    return _job_session()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _missing_table(exc: DatabaseError) -> bool:
    """Só a ausência da tabela autoriza a política do pacote. Numa falha passageira,
    usá-la poderia reabilitar um modelo que a operação suspendeu."""
    return isinstance(exc, ProgrammingError) or "no such table" in str(exc)


def reset_cache() -> None:
    global _catalog, _catalog_checked
    with _lock:
        _catalog = _catalog_checked = None


# --- política ---------------------------------------------------------------


def policy_from(db: Session) -> Policy:
    row = db.query(AiPolicyVersion).order_by(AiPolicyVersion.version.desc()).first()
    if row is None:
        return default_policy()
    policy = Policy(json.loads(row.payload_json), row.version)
    if policy.sha256 != row.sha256:
        raise RuntimeError(f"Política de IA versão {row.version} não confere com o hash gravado")
    return policy


def current_policy() -> Policy:
    """Sem a tabela (bateria fora do servidor), vale a do pacote."""
    db = _session()
    try:
        return policy_from(db)
    except DatabaseError as exc:
        if not _missing_table(exc):
            raise
        return default_policy()
    finally:
        db.close()


def save_policy(db: Session, payload: Dict[str, Any], base_version: int, reason: str, user_id: Optional[str]) -> Policy:
    """Acrescenta uma versão. Quem editou sobre uma versão antiga é recusado."""
    current = policy_from(db)
    if current.version != base_version:
        raise PolicyError("A política mudou enquanto você editava. Recarregue e tente de novo.")
    policy = Policy(validate(payload), current.version + 1)
    if policy.sha256 == current.sha256:
        raise PolicyError("Nada mudou em relação à política vigente")
    db.add(AiPolicyVersion(
        version=policy.version, sha256=policy.sha256, reason=reason, created_by_user_id=user_id,
        payload_json=json.dumps(policy.payload, ensure_ascii=False, sort_keys=True),
    ))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise PolicyError("A política mudou enquanto você editava. Recarregue e tente de novo.") from exc
    return policy


def policy_history(db: Session, limit: int = 50) -> List[Dict[str, Any]]:
    rows = db.query(AiPolicyVersion).order_by(AiPolicyVersion.version.desc()).limit(limit).all()
    return [
        {"version": r.version, "sha256": r.sha256, "reason": r.reason,
         "created_at": _aware(r.created_at).isoformat()}
        for r in rows
    ]


# --- catálogo ---------------------------------------------------------------


def _latest(db: Session) -> Optional[ModelCatalog]:
    row = db.query(AiCatalogSnapshot).order_by(AiCatalogSnapshot.fetched_at.desc()).first()
    if row is None:
        return None
    return ModelCatalog.from_payload(json.loads(row.payload_json), _aware(row.fetched_at).isoformat())


def _age(catalog: ModelCatalog) -> timedelta:
    return _now() - datetime.fromisoformat(catalog.fetched_at) if catalog.fetched_at else timedelta.max


def refresh_catalog(db: Session) -> ModelCatalog:
    """Consulta a OpenRouter e grava. Falha de rede preserva o que já havia."""
    global _catalog, _catalog_checked
    live = fetch_live_catalog()
    if not live.fetched:
        raise RuntimeError("A OpenRouter não respondeu; o catálogo anterior foi mantido")
    fetched_at = datetime.fromisoformat(live.fetched_at)
    row = db.get(AiCatalogSnapshot, live.sha256)
    if row is None:
        db.add(AiCatalogSnapshot(
            sha256=live.sha256, source=live.source, fetched_at=fetched_at, models_count=len(live.models),
            payload_json=json.dumps(live.as_payload(), ensure_ascii=False, sort_keys=True),
        ))
    else:
        row.fetched_at = fetched_at
    db.flush()
    stale = db.query(AiCatalogSnapshot.sha256).order_by(
        AiCatalogSnapshot.fetched_at.desc()).offset(KEPT_CATALOGS).all()
    if stale:
        db.query(AiCatalogSnapshot).filter(
            AiCatalogSnapshot.sha256.in_([item[0] for item in stale])).delete(synchronize_session=False)
    db.commit()
    with _lock:
        _catalog, _catalog_checked = live, _now()
    return live


def current_catalog() -> ModelCatalog:
    """Memória, banco, consulta ao vivo e snapshot, nessa ordem."""
    global _catalog, _catalog_checked
    limits = current_policy().payload["catalog"]
    refresh, maximum = timedelta(hours=limits["refresh_hours"]), timedelta(hours=limits["max_age_hours"])
    with _lock:
        cached, checked = _catalog, _catalog_checked
    if cached is not None and _age(cached) < refresh:
        return cached
    stored = None
    try:
        db = _session()
        try:
            stored = _latest(db)
        finally:
            db.close()
    except Exception:
        logger.warning("ai_catalog_unreadable", exc_info=True)
    if stored is None or _age(stored) >= refresh:
        # Depois de uma falha, não prende cada trava em nova espera de rede.
        if checked is None or _now() - checked > RETRY_AFTER_FAILURE or stored is None:
            live = fetch_live_catalog()
            with _lock:
                _catalog_checked = _now()
            if live.fetched:
                stored = live
    if stored is None or _age(stored) > maximum:
        if stored is None:
            return snapshot_catalog()
        stored.stale = True
        return stored
    with _lock:
        _catalog = stored
    return stored


def refresh_if_due(session_factory: Callable[[], Session]) -> bool:
    """Atualização periódica, chamada pelo trabalhador de fundo."""
    from app.core.config import get_settings

    if not get_settings().openrouter_enabled:
        return False
    db = session_factory()
    try:
        hours = policy_from(db).payload["catalog"]["refresh_hours"]
        latest = _latest(db)
        if latest is not None and _age(latest) < timedelta(hours=hours):
            return False
        refresh_catalog(db)
        return True
    finally:
        db.close()


# --- benchmarks próprios ----------------------------------------------------


def save_benchmark(db: Session, report: Dict[str, Any]) -> List[AiBenchmarkResult]:
    """Grava um relatório da bateria. Só resultado com modelo real entra."""
    if report.get("origin") != "live":
        raise PolicyError("Só resultados obtidos com o modelo real podem ser gravados")
    rows = []
    for item in report["results"]:
        counts = item["counts"]
        if counts["correct"] + counts["minor"] + counts["critical"] != counts["n"]:
            raise PolicyError("Contagens do benchmark não fecham")
        rows.append(AiBenchmarkResult(
            id=str(uuid.uuid4()), stage=item["stage"], model=item["model"],
            dataset=report["dataset"], dataset_sha256=report["dataset_sha256"], split=report["split"],
            prompt_sha256=item["prompt_sha256"], n=counts["n"], correct=counts["correct"],
            minor=counts["minor"], critical=counts["critical"],
            metrics_json=json.dumps(item["metrics"], ensure_ascii=False, sort_keys=True),
        ))
    db.add_all(rows)
    db.commit()
    return rows


def _prompt_hashes() -> Dict[str, List[str]]:
    from app.agents.rental import PROMPT
    from app.core.hashing import sha256_text
    from app.core.manifest import _prompt_policy

    hashes = {agent: [ref["sha256"]] for agent, ref in _prompt_policy().items()}
    # Dois extratores: o bancário e o locatício, que é o avaliado aqui.
    hashes["extractor"] = [sha256_text(PROMPT)]
    # O recurso reexamina a decisão com o mesmo trabalho do julgador.
    hashes["appeal"] = hashes["judge"]
    return hashes


def benchmark_rows(db: Session, limit: int = 500) -> List[AiBenchmarkResult]:
    return db.query(AiBenchmarkResult).order_by(AiBenchmarkResult.created_at.desc()).limit(limit).all()


def evidence_from(db: Session, max_age_days: int, split: str = "test") -> Dict[str, Dict[str, Dict[str, Any]]]:
    """Última rodada válida por etapa e modelo.

    Valem o prompt em uso, a partição pedida (teste, na seleção de casos) e o
    prazo de validade. Rodadas
    não se somam: repetir os mesmos casos não aumenta a amostra.
    """
    prompts = _prompt_hashes()
    since = _now() - timedelta(days=max_age_days)
    found: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for row in benchmark_rows(db):
        if row.split != split or _aware(row.created_at) < since:
            continue
        if row.prompt_sha256 not in prompts.get(row.stage, []):
            continue
        found.setdefault(row.stage, {}).setdefault(row.model, {
            "n": row.n, "correct": row.correct, "minor": row.minor, "critical": row.critical,
            "dataset": row.dataset, "dataset_sha256": row.dataset_sha256,
            "measured_at": _aware(row.created_at).isoformat(),
        })
    if "judge" in found:
        found.setdefault("appeal", dict(found["judge"]))
    return found


def observed_from(db: Session, days: int = 30) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """Chamadas reais por etapa e modelo pedido: latência, falhas, tokens e custo."""
    rows = db.query(LLMExecution).filter(LLMExecution.created_at >= _now() - timedelta(days=days)).all()
    groups: Dict[tuple, List[LLMExecution]] = {}
    for row in rows:
        if row.requested_model:
            groups.setdefault((row.agent, row.requested_model), []).append(row)
    result: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for (agent, model), items in groups.items():
        answered = [i for i in items if i.effective_model]
        costs = [i.cost_microusd for i in answered if i.cost_microusd is not None]
        pairs = [(i.expected_cost_microusd, i.cost_microusd) for i in answered
                 if i.expected_cost_microusd is not None and i.cost_microusd is not None]
        result.setdefault(agent, {})[model] = {
            "calls": len(items),
            "failures": len(items) - len(answered),
            "fallbacks": sum(1 for i in items if i.fallback_used),
            "escalations": sum(1 for i in items if i.escalated),
            "tokens": sum(int(i.total_tokens or 0) for i in answered),
            "latency_ms": latency_summary([
                i.latency_ms for i in answered if i.latency_ms is not None and not (i.fallback_used or i.escalated)]),
            "cost_usd": sum(costs) / 1e6 if costs else None,
            "cost_calls": len(costs),
            "expected_vs_actual_usd": (
                [sum(p[0] for p in pairs) / 1e6, sum(p[1] for p in pairs) / 1e6] if pairs else None),
        }
    return result


def selection_inputs() -> Dict[str, Any]:
    """Tudo o que a trava precisa do banco, numa leitura só."""
    db = _session()
    try:
        policy = policy_from(db)
        return {
            "policy": policy,
            "evidence": evidence_from(db, policy.payload["evidence_max_age_days"]),
            "observed": observed_from(db),
        }
    except DatabaseError as exc:
        if not _missing_table(exc):
            raise
        return {"policy": default_policy(), "evidence": {}, "observed": {}}
    finally:
        db.close()


def stored_catalog(db: Session) -> ModelCatalog:
    """O que está gravado, sem consultar a rede. Usado pelo painel."""
    return _latest(db) or snapshot_catalog()


def consumption_by_day(db: Session, days: int = 30) -> List[Dict[str, Any]]:
    """Chamadas e custo conhecido por dia. Custo ausente não vira zero."""
    rows = db.query(LLMExecution.created_at, LLMExecution.cost_microusd).filter(
        LLMExecution.created_at >= _now() - timedelta(days=days)).all()
    found: Dict[str, Dict[str, Any]] = {}
    for created_at, cost in rows:
        day = found.setdefault(_aware(created_at).date().isoformat(), {"calls": 0, "priced": 0, "cost_usd": 0.0})
        day["calls"] += 1
        if cost is not None:
            day["priced"] += 1
            day["cost_usd"] += cost / 1e6
    return [{"day": day, **value} for day, value in sorted(found.items())]


def stored_catalogs(db: Session) -> int:
    return int(db.query(func.count(AiCatalogSnapshot.sha256)).scalar() or 0)
