"""Seção "Tecnologia e critérios de análise", para as partes.

Monta a explicação só com o que está no manifesto travado e no registro de
execuções. Não expõe prompts, raciocínio interno, pesos nem credenciais.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from app.domain.pathway import non_binding_only
from app.llm.models import model_vendor
from app.llm.stage_requirements import STAGE_REQUIREMENTS

ROLES = {
    "extractor": ("Leitura dos documentos", "Lê contratos, vistorias e comprovantes e aponta valores, datas e cláusulas, sempre com o trecho de onde saíram."),
    "conciliator": ("Apoio à conciliação", "Identifica pontos em comum e o que falta para um acordo. Não decide."),
    "organizer": ("Organização do caso", "Separa fatos aceitos, fatos em disputa e provas."),
    "judge": ("Análise do caso", "Propõe uma conclusão fundamentada nos documentos e nas regras do procedimento."),
    "reviewer": ("Conferência independente", "Revê a análise com um modelo de outro desenvolvedor."),
    "appeal": ("Reexame", "Reavalia o caso quando uma parte contesta, com um terceiro desenvolvedor."),
    "embedding": ("Busca nos documentos", "Localiza os trechos relacionados a cada questão."),
    "selector": ("Escolha dos modelos", "Sugere modelos a partir de contagens do caso. Não recebe os documentos."),
}
WHY = {
    "optimizer": "Escolhido por cálculo entre os modelos autorizados, pesando qualidade, risco de erro, custo e tempo.",
    "selector_agent": "Sugerido por um agente e conferido por cálculo, dentro dos modelos autorizados.",
    "operator_pin": "Definido pela operação da Valinor para esta etapa.",
    "configuration": "Definido na configuração da Valinor para esta etapa.",
    "unavailable": "Não havia modelo que cumprisse as exigências desta etapa quando a análise começou.",
}
DETERMINISTIC = [
    "Somas, proporcionalidades, juros, multas e saldo final",
    "Conferência de que cada trecho citado existe no documento",
    "Conferência de que valores e datas aparecem no trecho citado",
    "Prazos, prazos de resposta e registro de cada ato",
]
LIMITS = [
    "Modelos de IA podem errar na leitura ou deixar passar informação. Confira os trechos citados.",
    "Fotografias não são interpretadas: só o texto lido nelas e a legenda entram na análise.",
    "Dois modelos concordarem não prova que a conclusão está certa.",
]


def _why(block: Dict[str, Any]) -> str:
    return WHY.get(block.get("source") or "", "Definido na configuração vigente quando a análise começou.")


def technology_view(case: Dict[str, Any], executions: Iterable[Any]) -> Dict[str, Any]:
    manifest = case.get("locked_manifest") or {}
    policy = manifest.get("model_policy") or {}
    selection = policy.get("selection") or {}
    voluntary = non_binding_only(case.get("pathway"))
    base = {
        "started": bool(manifest),
        "deterministic": DETERMINISTIC,
        "limitations": LIMITS + (
            ["O resultado é uma proposta. Só vale se as duas partes aceitarem."] if voluntary else []),
    }
    if not manifest:
        return {**base, "models": [], "substitutions": [], "independence": None, "frozen": None}

    used: Dict[str, List[Any]] = {}
    for item in executions:
        used.setdefault("appeal" if item.agent == "judge" and item.task == "appeal" else item.agent, []).append(item)
    models, substitutions = [], []
    stages = [name for name in STAGE_REQUIREMENTS if isinstance(policy.get(name), dict)]
    if "selector" in used:
        stages.append("selector")
    for stage in stages:
        # A leitura estruturada dos documentos só existe no acerto locatício.
        if stage == "extractor" and "rental_memory" not in manifest and stage not in used:
            continue
        block = policy.get(stage) or {}
        role, description = ROLES[stage]
        calls = used.get(stage, [])
        answered = [c for c in calls if c.effective_model]
        chosen = block.get("model") if stage != "selector" else None
        ran = list(dict.fromkeys(c.effective_model for c in answered))
        models.append({
            "stage": stage, "role": role, "description": description,
            "model": chosen, "developer": model_vendor(chosen) if chosen else None,
            "executed": ran, "calls": len(calls),
            # A indexação acontece no envio dos documentos e não é registrada por caso.
            "status": "configurado" if stage == "embedding" else
            "indisponivel" if block.get("unavailable") else
            "usado" if answered else "sem_resposta" if calls else "previsto",
            "why": WHY["configuration"] if stage == "selector" else _why(block),
        })
        for call in answered:
            if call.fallback_used or call.escalated:
                substitutions.append({
                    "role": role, "from": call.requested_model, "to": call.effective_model,
                    "reason": "Nova leitura porque parte dos dados não se confirmou no trecho citado."
                    if call.escalated else "O modelo previsto não respondeu; entrou uma alternativa já autorizada.",
                })
    return {
        **base,
        "models": models,
        "substitutions": substitutions,
        "independence": _independence(policy, stages),
        "frozen": {
            "at": manifest.get("locked_at") or manifest.get("generated_at"),
            "policy_version": (selection.get("policy") or {}).get("version"),
            "complexity": (selection.get("complexity") or {}).get("label"),
        },
        "case_limitations": selection.get("limitations") or [],
    }


def _independence(policy: Dict[str, Any], stages: List[str]) -> Optional[Dict[str, Any]]:
    judge, reviewer = policy.get("judge") or {}, policy.get("reviewer") or {}
    if not judge.get("model") or not reviewer.get("model"):
        return None
    distinct = model_vendor(judge["model"]) != model_vendor(reviewer["model"])
    return {"distinct": distinct, "text": (
        "Quando há análise e conferência, elas usam modelos de desenvolvedores diferentes."
        if distinct else "Análise e conferência estão previstas com modelos do mesmo desenvolvedor, o que reduz a independência.")}
