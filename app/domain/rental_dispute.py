"""Manifestações das partes sobre a memória locatícia e o checklist documental.

Nada aqui calcula valores: os números vêm da memória travada
(app.domain.rental_ledger). Este módulo só organiza o que cada parte disse
sobre cada lançamento e sobre cada documento esperado, e separa o que está
incontroverso, contestado, indeterminado ou ainda sem manifestação.

Regras que valem para todas as funções:

- concordar com um lançamento não é aceitar a proposta. O aceite da proposta
  continua sendo o ato próprio, sobre o hash da proposta ou da decisão;
- uma manifestação vale para a memória e para o cenário cujos hashes ela
  carrega. Se a memória mudar, as antigas continuam no histórico, marcadas
  como de versão anterior, e não contam para a consolidação;
- cenários são alternativos: os totais de um nunca se somam aos de outro;
- valor indeterminado nunca vira zero e saldo condicional nunca vira saldo
  definitivo.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, List, Optional

from app.core.canonical import canonical_hash
from app.core.hashing import sha256_text
from app.domain.frameworks import RENTAL_EXIT

PARTIES = ("claimant", "respondent")
LINE = "line"
CHECKLIST = "checklist"

# Concordância e contestação recaem sobre um destes níveis. Concordar com o
# fato (o que aconteceu) não implica concordar com a interpretação (a regra
# aplicada) nem com o lançamento (o valor que resulta dos dois).
SCOPES = {
    "fato": "o fato descrito e os documentos que o provam",
    "interpretacao": "a regra contratual ou legal aplicada ao fato",
    "lancamento": "o valor deste lançamento, como calculado",
}
LINE_STANCES = {
    "concorda": "Concorda",
    "contesta": "Contesta",
    "esclarecer": "Pede esclarecimento",
    "responde": "Responde a esclarecimento",
}
CHECKLIST_STANCES = {
    "vincula": "Vinculou documento",
    "desvincula": "Retirou o vínculo",
    "nao_se_aplica": "Declarou que não se aplica",
    "insuficiente": "Apontou insuficiência",
    "suficiente": "Considerou suficiente",
}
MIN_TEXT = 10

# Documentos esperados num acerto de saída. A finalidade explica o que cada um
# prova. O status nunca vem do nome do arquivo: só de um vínculo expresso, da
# resposta da outra parte e das marcações das duas partes.
CHECKLIST_ITEMS: List[Dict[str, str]] = [
    {"key": "contrato", "label": "Contrato de locação",
     "purpose": "Prazo, aluguel, caução, multa por saída antecipada e quem paga cada encargo."},
    {"key": "aditivos", "label": "Aditivos e renovações",
     "purpose": "Mudanças de valor, prazo ou cláusulas depois da assinatura."},
    {"key": "vistoria_entrada", "label": "Laudo de vistoria de entrada",
     "purpose": "Estado do imóvel na entrega ao locatário, com as ressalvas (Lei 8.245/91, art. 22, V)."},
    {"key": "vistoria_saida", "label": "Laudo de vistoria de saída",
     "purpose": "Estado do imóvel na devolução, item por item, para comparar com a entrada."},
    {"key": "fotos", "label": "Fotos e vídeos datados",
     "purpose": "Complementam as vistorias. A Valinor não interpreta imagens sem descrição em texto."},
    {"key": "chaves", "label": "Termo ou recibo de entrega das chaves",
     "purpose": "Data em que a posse voltou ao locador; encerra a contagem de aluguel e encargos."},
    {"key": "aviso", "label": "Aviso de desocupação",
     "purpose": "Antecedência do aviso e eventual dispensa da multa (art. 4º, parágrafo único, e art. 6º)."},
    {"key": "caucao", "label": "Comprovante do depósito da caução",
     "purpose": "Valor e data do depósito em dinheiro."},
    {"key": "extrato_caucao", "label": "Extrato da conta da caução",
     "purpose": "Rendimentos que pertencem ao locatário (art. 38, § 2º). Sem extrato, o rendimento fica indeterminado."},
    {"key": "recibos_aluguel", "label": "Recibos e comprovantes de aluguel",
     "purpose": "O que já foi pago e até quando."},
    {"key": "encargos", "label": "Condomínio, IPTU e contas de consumo",
     "purpose": "Competência, valor e responsável de cada encargo; separa despesa ordinária de extraordinária."},
    {"key": "reparos", "label": "Orçamentos, notas e recibos de reparos",
     "purpose": "Custo de cada reparo. Orçamento mostra preço, não prova quem causou o dano."},
    {"key": "comunicacoes", "label": "Mensagens e notificações entre as partes",
     "purpose": "Combinações, contestações e eventual acordo de compensação."},
]
CHECKLIST_KEYS = {item["key"] for item in CHECKLIST_ITEMS}
CHECKLIST_STATUS = {
    "apresentado": "Apresentado",
    "faltante": "Faltante",
    "contestado": "Contestado",
    "insuficiente": "Insuficiente",
    "nao_se_aplica": "Não se aplica",
    "aguardando_resposta": "Aguardando resposta",
}
POSITIONS = {
    "incontroverso": "Incontroverso",
    "contestado": "Contestado",
    "indeterminado": "Indeterminado",
    "esclarecimento_pendente": "Esclarecimento pendente",
    "aguardando_manifestacao": "Aguardando manifestação",
}


# Texto que cada parte autoriza quando o contrato não traz a cláusula.
OFFSET_STATEMENT = (
    "Autorizo que, neste acerto, os débitos comprovados do inquilino sejam descontados da caução "
    "e dos rendimentos dela, para chegar a um valor único, mesmo que o contrato não preveja isso. "
    "Não estou reconhecendo nenhum débito nem aceitando nenhum valor: a proposta vem depois e só "
    "vale se os dois aceitarem. A autorização só produz efeito se a outra parte também autorizar, "
    "e posso retirá-la até os documentos serem travados."
)


def offset_view(case_data: Dict[str, Any]) -> Dict[str, Any]:
    given = (case_data.get("pathway") or {}).get("offset_authorization") or {}
    return {"statement": OFFSET_STATEMENT, "statement_sha256": sha256_text(OFFSET_STATEMENT),
            "authorized": {party: bool(given.get(party)) for party in PARTIES}}


def is_rental(case_data: Dict[str, Any]) -> bool:
    return ((case_data.get("pathway") or {}).get("matter_framework_id")) == RENTAL_EXIT


def memory_of(case_data: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    return (case_data.get("locked_manifest") or {}).get("rental_memory")


def memory_hash(memory: Optional[Dict[str, Any]]) -> Optional[str]:
    return canonical_hash(memory) if memory else None


def roles(scenario: Dict[str, Any]) -> Dict[str, Optional[str]]:
    tenant = scenario.get("tenant")
    if tenant not in PARTIES:
        return {party: None for party in PARTIES}
    return {party: ("locatário" if party == tenant else "locador") for party in PARTIES}


def counts(line: Dict[str, Any]) -> bool:
    """O lançamento entra nos totais da memória? Só comprovado e sem pendência."""
    return line.get("result") is not None and not line.get("issue") and line.get("status") == "comprovado"


def _latest(statements: Iterable[Dict[str, Any]]) -> Dict[tuple, Dict[str, Any]]:
    latest: Dict[tuple, Dict[str, Any]] = {}
    for item in statements:
        if item["stance"] in ("concorda", "contesta"):
            latest[(item["party"], item.get("scope"))] = item
    return latest


def _open_questions(statements: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    answered = {item.get("reply_to") for item in statements if item["stance"] == "responde"}
    return [item for item in statements if item["stance"] == "esclarecer" and item["id"] not in answered]


def line_position(line: Dict[str, Any], statements: List[Dict[str, Any]]) -> Dict[str, Any]:
    latest = _latest(statements)
    contested = sorted({scope for (_, scope), item in latest.items() if item["stance"] == "contesta"})
    agreed = {
        party: sorted(scope for (who, scope), item in latest.items()
                      if who == party and item["stance"] == "concorda")
        for party in PARTIES
    }
    questions = _open_questions(statements)
    if not counts(line):
        # Fora dos totais da memória: prova pendente, contestação já
        # registrada nos documentos ou valor que não pôde ser calculado.
        position = "contestado" if contested or line.get("status") == "contestado" else "indeterminado"
    elif contested:
        position = "contestado"
    elif all("lancamento" in agreed[party] for party in PARTIES):
        position = "incontroverso"
    elif questions:
        position = "esclarecimento_pendente"
    else:
        position = "aguardando_manifestacao"
    return {
        "position": position,
        "position_label": POSITIONS[position],
        "contested_scopes": contested,
        "agreed_scopes": agreed,
        "open_questions": [item["id"] for item in questions],
    }


def scenario_view(index: int, scenario: Dict[str, Any], statements: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Consolida um cenário. Só usa manifestações deste cenário, nesta versão."""
    mine = [s for s in statements if s.get("scenario_sha256") == scenario["sha256"]
            and s.get("scenario_index") == index]
    totals = {key: {"crédito": 0, "débito": 0} for key in POSITIONS}
    lines = []
    for line in scenario["lines"]:
        own = [s for s in mine if s["item"] == line["id"]]
        state = line_position(line, own)
        amount = line.get("result") if counts(line) else None  # fora dos totais: nunca vira zero
        if amount is not None:
            totals[state["position"]][line["side"]] += amount
        # Efeito direto no saldo se o lançamento for afastado: o crédito do
        # locatário diminui o que ele recebe, o débito aumenta. Não recalcula
        # a memória; pendências que dependam do lançamento continuam.
        impact = None
        if amount is not None:
            impact = -amount if line["side"] == "crédito" else amount
        lines.append({
            "id": line["id"],
            "label": line.get("label"),
            "side": line.get("side"),
            "status": line.get("status"),
            "result": line.get("result"),
            "display": line.get("display"),
            "issue": line.get("issue"),
            "impact_if_removed": impact,
            "statements": [s["id"] for s in own],
            **state,
        })
    indeterminate = [line["id"] for line in lines if line["position"] == "indeterminado"]
    uncontested = totals["incontroverso"]
    return {
        "index": index,
        "sha256": scenario["sha256"],
        "premise": scenario.get("premise"),
        "roles": roles(scenario),
        "net": scenario.get("net"),
        "net_is_final": scenario.get("net") is not None,
        "summary": scenario.get("summary"),
        "pending": list(scenario.get("pending") or []),
        "lines": lines,
        "totals": totals,
        "indeterminate_lines": indeterminate,
        # Saldo só do que as duas partes já reconhecem. Serve para negociar,
        # não é proposta nem saldo final.
        "uncontested_balance": uncontested["crédito"] - uncontested["débito"],
        "all_lines_uncontested": bool(lines) and all(l["position"] == "incontroverso" for l in lines),
    }


def checklist_view(statements: List[Dict[str, Any]], documents: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    by_id = {doc["id"]: doc for doc in documents}
    result = []
    for entry in CHECKLIST_ITEMS:
        own = [s for s in statements if s["target"] == CHECKLIST and s["item"] == entry["key"]]
        links: List[str] = []
        # Duas avaliações independentes. "Não se aplica" vale enquanto nada
        # for vinculado depois dela. A insuficiência só cai com uma marcação
        # expressa de suficiência: vincular outro documento não a apaga.
        not_applicable = None
        assessment = None
        for item in own:
            if item["stance"] == "vincula" and item.get("document_id") in by_id:
                if item["document_id"] not in links:
                    links.append(item["document_id"])
                not_applicable = None
            elif item["stance"] == "desvincula" and item.get("document_id") in links:
                links.remove(item["document_id"])
            elif item["stance"] == "nao_se_aplica":
                not_applicable = item
            elif item["stance"] in ("insuficiente", "suficiente"):
                assessment = item
        insufficient = assessment if assessment and assessment["stance"] == "insuficiente" else None
        flag = not_applicable if not links else insufficient
        linked = [by_id[doc_id] for doc_id in links]
        if not linked:
            status = "nao_se_aplica" if not_applicable else "faltante"
        elif any(doc.get("response_status") == "challenged" for doc in linked):
            status = "contestado"
        elif insufficient:
            status = "insuficiente"
        elif any(doc.get("response_status") == "pending" for doc in linked):
            status = "aguardando_resposta"
        else:
            status = "apresentado"
        result.append({
            **entry,
            "status": status,
            "status_label": CHECKLIST_STATUS[status],
            "documents": [{"id": doc["id"], "name": doc["name"], "submitted_by": doc["submitted_by"],
                           "response_status": doc.get("response_status")} for doc in linked],
            "note": flag.get("text") if flag else None,
            "statements": [s["id"] for s in own],
        })
    return result


def closed_reason(case_data: Dict[str, Any]) -> Optional[str]:
    """Por que não cabem mais manifestações; None enquanto o acerto está aberto.

    Uma proposta emitida (com auto) não fecha nada: as partes continuam
    podendo concordar, contestar e pedir esclarecimento até um acordo, o aceite
    das duas partes ou a opção pela via judicial.
    """
    from app.domain.acceptance import acceptance_status

    if case_data.get("status") == "withdrawn":
        return "O caso foi encerrado porque uma parte optou pela via judicial."
    for round_ in case_data.get("conciliation_rounds") or []:
        if (round_.get("agreement") or {}).get("complete"):
            return "O acordo já foi fechado; o histórico fica preservado."
    if acceptance_status(case_data)["complete"]:
        return "As duas partes já aceitaram a proposta; o histórico fica preservado."
    return None


def dispute_view(case_data: Dict[str, Any], statements: List[Dict[str, Any]]) -> Dict[str, Any]:
    from app.domain.acceptance import acceptance_status

    memory = memory_of(case_data)
    closed = closed_reason(case_data)
    current = memory_hash(memory)
    history = [dict(item, current=(item["target"] == CHECKLIST or item.get("memory_sha256") == current))
               for item in statements]
    lines = [s for s in history if s["target"] == LINE and s["current"]]
    return {
        "memory_sha256": current,
        "memory_version": ((memory or {}).get("scenarios") or [{}])[0].get("version") if memory else None,
        "scenarios_are_alternatives": True,
        "line_agreement_is_not_acceptance": True,
        "scenarios": [scenario_view(index, scenario, lines)
                      for index, scenario in enumerate((memory or {}).get("scenarios") or [])],
        "checklist": checklist_view(history, case_data.get("documents") or []),
        "offset": offset_view(case_data),
        "statements": history,
        "scopes": SCOPES,
        "stances": {**LINE_STANCES, **CHECKLIST_STANCES},
        "statements_open": closed is None,
        "closed_reason": closed,
        "proposal_accepted_by_both": acceptance_status(case_data)["complete"],
    }


def validate_line_statement(memory: Optional[Dict[str, Any]], payload: Dict[str, Any],
                            statements: List[Dict[str, Any]], party: str) -> Dict[str, Any]:
    """Confere uma manifestação sobre lançamento. Devolve o cenário e a linha."""
    if not memory:
        raise ValueError("A memória de cálculo só existe depois que o conjunto documental é travado.")
    if payload.get("memory_sha256") != memory_hash(memory):
        raise LookupError("A memória mudou desde que você a abriu. Recarregue e confira a versão vigente.")
    scenarios = memory.get("scenarios") or []
    index = payload.get("scenario_index")
    if not isinstance(index, int) or not 0 <= index < len(scenarios):
        raise ValueError("Cenário inexistente nesta memória.")
    scenario = scenarios[index]
    if payload.get("scenario_sha256") != scenario["sha256"]:
        raise LookupError("O cenário mudou desde que você o abriu. Recarregue a memória.")
    line = next((item for item in scenario["lines"] if item["id"] == payload.get("item")), None)
    if line is None:
        raise ValueError("Lançamento inexistente neste cenário.")
    stance = payload.get("stance")
    if stance not in LINE_STANCES:
        raise ValueError("Manifestação desconhecida.")
    text = (payload.get("text") or "").strip()
    if stance in ("concorda", "contesta"):
        if payload.get("scope") not in SCOPES:
            raise ValueError("Diga se a manifestação é sobre o fato, a interpretação ou o lançamento.")
    elif payload.get("scope"):
        raise ValueError("Pedido e resposta de esclarecimento não têm nível.")
    if stance != "concorda" and len(text) < MIN_TEXT:
        raise ValueError("Explique a manifestação em pelo menos uma frase.")
    if stance == "responde":
        question = next((s for s in statements if s["id"] == payload.get("reply_to")), None)
        if (not question or question["stance"] != "esclarecer" or question["item"] != line["id"]
                or question.get("memory_sha256") != payload["memory_sha256"]
                or question.get("scenario_index") != index):
            raise ValueError("Responda a um pedido de esclarecimento deste lançamento.")
        if question["party"] == party:
            raise ValueError("Quem responde ao esclarecimento é a outra parte.")
    elif payload.get("reply_to"):
        raise ValueError("Só a resposta a esclarecimento aponta para outra manifestação.")
    return {"scenario": scenario, "line": line}


def validate_checklist_statement(payload: Dict[str, Any]) -> None:
    if payload.get("item") not in CHECKLIST_KEYS:
        raise ValueError("Item do checklist desconhecido.")
    stance = payload.get("stance")
    if stance not in CHECKLIST_STANCES:
        raise ValueError("Marcação desconhecida.")
    if stance in ("vincula", "desvincula") and not payload.get("document_id"):
        raise ValueError("Indique o documento.")
    if stance in ("nao_se_aplica", "insuficiente", "suficiente") and len((payload.get("text") or "").strip()) < MIN_TEXT:
        raise ValueError("Explique a marcação em pelo menos uma frase.")
    if payload.get("scope") or payload.get("reply_to"):
        raise ValueError("Itens do checklist não têm nível nem resposta.")


# --- Proposta revisada depois das contestações -------------------------------
#
# Contestar um lançamento não recalcula a memória: ela está travada e assinada
# no manifesto. O caminho é uma proposta revisada, emitida a pedido de uma das
# partes, que tira do saldo os lançamentos contestados e mantém os demais
# valores exatamente como a memória os calculou. Os contestados ficam fora do
# acordo: ninguém renuncia a eles nem os reconhece.

REVISION_KIND = "rental_revision"


def revised_proposal(case_data: Dict[str, Any], statements: List[Dict[str, Any]],
                     party: str, round_number: int, requested_at: str) -> Dict[str, Any]:
    """Nova rodada com a proposta revisada. ValueError quando não cabe."""
    from app.domain.calculation import format_brl

    memory = memory_of(case_data)
    if not memory:
        raise ValueError("A memória de cálculo só existe depois que o conjunto documental é travado.")
    scenarios = memory.get("scenarios") or []
    if len(scenarios) != 1:
        raise ValueError("A memória tem cenários alternativos. A proposta revisada só sai com um cenário: "
                         "a escolha entre eles fica para a negociação ou para a proposta fundamentada.")
    scenario = scenarios[0]
    if scenario.get("net") is None:
        raise ValueError("A memória tem pendências e não chegou a um saldo. Não há base para uma proposta revisada.")
    view = dispute_view(case_data, statements)
    consolidated = view["scenarios"][0]
    contested = [line for line in consolidated["lines"]
                 if line["position"] == "contestado" and line["impact_if_removed"] is not None]
    if not contested:
        raise ValueError("Nenhum lançamento com valor na memória está contestado. A proposta atual continua valendo.")
    considered = [s for s in view["statements"]
                  if s["target"] == LINE and s.get("current") and s.get("scenario_index") == 0
                  and s["item"] in {line["id"] for line in contested}]
    statements_sha256 = canonical_hash([{k: s.get(k) for k in ("id", "party", "item", "stance", "scope", "text")}
                                        for s in considered])
    previous = (case_data.get("conciliation_rounds") or [])[-1:] or [{}]
    if ((previous[0].get("rental_revision") or {}).get("statements_sha256") == statements_sha256):
        raise LookupError("A última rodada já é a proposta revisada com estas contestações.")

    revised = scenario["net"] + sum(line["impact_if_removed"] for line in contested)
    tenant = scenario.get("tenant")
    if revised == 0:
        balance = "o saldo fica zerado e ninguém paga nada"
    else:
        payer, payee = ("locador", "locatário") if revised > 0 else ("locatário", "locador")
        balance = f"o {payer} paga {format_brl(abs(revised))} ao {payee}"
    excluded = [{"id": line["id"], "label": line["label"], "side": line["side"],
                 "result": line["result"], "display": line["display"],
                 "impact": line["impact_if_removed"]} for line in contested]
    listed = "; ".join(f"{item['label']} · {item['id']} ({item['side']}, {item['display']})" for item in excluded)
    term = (f"Proposta revisada. Sem os lançamentos contestados ({listed}), {balance}. "
            "Os demais valores são os da memória de cálculo travada. Os lançamentos contestados "
            "ficam fora deste acordo: nenhuma das partes renuncia a eles nem os reconhece.")
    summary = ("Proposta revisada pedida depois das contestações. A memória travada não foi "
               "recalculada: os lançamentos contestados saíram do saldo e os demais valores "
               "continuam os da memória.")
    return {
        "round_number": round_number,
        "kind": REVISION_KIND,
        "convergence": "undetermined",
        "recommended_path": "conciliation",
        "neutral_summary": summary,
        "common_interests": [],
        "negotiable_issues": [f"Contestado: {item['label']} · {item['id']} ({item['display']})" for item in excluded],
        "non_negotiable_issues": [],
        "possible_terms": [term],
        "reasoning": [
            "Contestar um lançamento não recalcula a memória: ela está travada no manifesto assinado.",
            "Cada lançamento contestado sai do saldo pelo seu efeito direto, sem refazer outras contas.",
        ],
        "confidence": 0.0,
        "continue_recommended": False,
        "recommended_additional_rounds": 0,
        "next_round_focus": "",
        "stop_reason": None,
        "requires_party_consent": True,
        "calculation": {"status": "rental", "sha256": memory_hash(memory)},
        "rental_revision": {
            "requested_by": party,
            "requested_at": requested_at,
            "memory_sha256": memory_hash(memory),
            "scenario_sha256": scenario["sha256"],
            "tenant": tenant,
            "base_net": scenario["net"],
            "revised_net": revised,
            "excluded_lines": excluded,
            "statement_ids": [s["id"] for s in considered],
            "statements_sha256": statements_sha256,
        },
        "execution": {"mode": "deterministic", "reason": REVISION_KIND},
    }
