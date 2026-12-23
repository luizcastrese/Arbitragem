"""Termo final em PDF: acordo ou encerramento, legível no celular.

Como a versão Word, o PDF é renderizado a partir do auto já emitido e
assinado, nunca do estado vivo do caso. Página A5 em coluna única, para ler
no telefone sem zoom. Traz o resumo do saldo, os lançamentos acordados e
contestados, a data e a hora do aceite de cada parte e um bloco de
identificação e assinatura. O hash do auto vai no rodapé de cada página.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from html import escape
from io import BytesIO
from typing import Any, Dict, List, Optional

import pymupdf

from app.reports.decision_record import PARTY_LABELS, format_money

BRASILIA = timezone(timedelta(hours=-3))  # sem horário de verão desde 2019
PAGE = pymupdf.paper_rect("a5")
MARGIN = 30
FOOTER = 26

TITLES = {
    "agreement": "Termo de acordo",
    "withdrawn": "Termo de encerramento sem acordo",
    "decision": "Termo de encerramento",
    "no_merit_decision": "Termo de encerramento",
}
GROUPS = (
    ("incontroverso", "Acordado pelas duas partes"),
    ("contestado", "Contestado"),
    ("esclarecimento_pendente", "Esclarecimento pendente"),
    ("aguardando_manifestacao", "Sem manifestação das duas partes"),
    ("indeterminado", "Valor indeterminado"),
    (None, "Lançamentos da memória"),
)

SCOPES = {"fato": "fato", "interpretacao": "interpretação", "lancamento": "lançamento"}

# Atenção: o motor de layout do MuPDF perde conteúdo quando um bloco com
# padding se parte entre duas páginas. Espaçamento interno vai nos filhos
# (margin), nunca em padding de div. Ver test_final_pdf_never_drops_content.
CSS = """
* { font-family: sans-serif; }
body { font-size: 10px; line-height: 1.4; color: #1d2a24; }
h1 { font-size: 17px; color: #0f5132; margin: 0 0 2px 0; }
h2 { font-size: 12px; color: #0f5132; margin: 14px 0 4px 0; border-bottom: 1px solid #cfe0d6; }
h3 { font-size: 10.5px; margin: 8px 0 2px 0; }
p { margin: 0 0 5px 0; }
.kicker { font-size: 8px; color: #5d6b64; letter-spacing: 1px; text-transform: uppercase; }
.muted { color: #5d6b64; font-size: 8.5px; }
.callout { border: 1px solid #8fbfa3; border-left: 4px solid #0f5132; margin: 8px 0; }
.callout p { margin: 5px 8px; }
.warning { border: 1px solid #e0b860; border-left: 4px solid #b7791f; }
.big { font-size: 13px; font-weight: bold; }
.line { margin: 0 0 3px 0; }
.value { font-weight: bold; }
.excluded { color: #8a5a00; }
.party { border: 1px solid #cfd8d3; margin: 6px 0; }
.party p { margin: 4px 8px; }
.party p.sign { margin: 18px 8px 6px 8px; border-top: 1px solid #1d2a24; font-size: 8px; color: #5d6b64; }
.hash { font-family: monospace; font-size: 7px; color: #0f5132; }
"""


def _e(value: Any) -> str:
    return escape(str(value if value is not None else ""))


def when(value: Any) -> str:
    """Data e hora no horário de Brasília, como a parte as leria."""
    if not value:
        return "não registrado"
    try:
        moment = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return str(value)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(BRASILIA).strftime("%d/%m/%Y às %H:%M:%S") + " (horário de Brasília)"


def _name(record: Dict[str, Any], role: str) -> str:
    party = (record.get("parties") or {}).get(role) or {}
    return party.get("name") or PARTY_LABELS.get(role, role)


def _memory(record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    return ((record.get("agreement") or {}).get("rental_memory")
            or (record.get("decision") or {}).get("rental_memory"))


def _roles(record: Dict[str, Any]) -> Dict[str, str]:
    """Locador e locatário quando o caso é de locação; senão, os papéis do rito."""
    scenarios = ((record.get("rental_dispute") or {}).get("scenarios")
                 or (_memory(record) or {}).get("scenarios") or [])
    for scenario in scenarios:
        roles = scenario.get("roles")
        if roles and all(roles.values()):
            return {party: role.capitalize() for party, role in roles.items()}
        tenant = scenario.get("tenant")
        if tenant in ("claimant", "respondent"):
            return {party: ("Locatário" if party == tenant else "Locador") for party in PARTY_LABELS}
    return dict(PARTY_LABELS)


def _who(record: Dict[str, Any], party: str, roles: Dict[str, str]) -> str:
    return f"{_name(record, party)} ({roles.get(party, PARTY_LABELS.get(party, party)).lower()})"


def _balance_sentence(net: Optional[int], tenant: Optional[str], record, roles) -> str:
    if net is None:
        return "Saldo em aberto: a memória tem pendências e não chegou a um valor final."
    if net == 0:
        return "Ninguém paga nada: os créditos e os débitos se compensam."
    if tenant not in ("claimant", "respondent"):
        return format_money(abs(net), "BRL")
    landlord = "respondent" if tenant == "claimant" else "claimant"
    payer, payee = (landlord, tenant) if net > 0 else (tenant, landlord)
    return (f"{_who(record, payer, roles)} paga {format_money(abs(net), 'BRL')} "
            f"a {_who(record, payee, roles)}.")


def _header(record: Dict[str, Any], roles: Dict[str, str]) -> List[str]:
    outcome = record.get("outcome") or {}
    kind = outcome.get("kind")
    title = TITLES.get(kind, "Termo final")
    parts = [
        '<p class="kicker">Valinor · acerto privado e voluntário</p>',
        f"<h1>{_e(title)}</h1>",
        f"<p><b>{_e(record.get('case_title') or 'Procedimento Valinor')}</b></p>",
        f"<p>{_e(_who(record, 'claimant', roles))} e {_e(_who(record, 'respondent', roles))}</p>",
        f'<p class="muted">Caso {_e(record.get("case_id"))} · Auto nº {_e(record.get("record_number"))} · '
        f"emitido em {_e(when(record.get('issued_at_utc')))}</p>",
    ]
    warning = "" if kind == "agreement" or outcome.get("binding") else " warning"
    parts.append(
        f'<div class="callout{warning}"><p><b>{_e(outcome.get("conclusion_label") or title)}</b></p>'
        f"<p>{_e(outcome.get('summary') or '')}</p></div>"
    )
    return parts


def _balance(record: Dict[str, Any], roles: Dict[str, str]) -> List[str]:
    memory = _memory(record)
    dispute = record.get("rental_dispute") or {}
    scenarios = (memory or {}).get("scenarios") or []
    if not scenarios and not dispute:
        return []
    parts = ["<h2>Resumo do saldo</h2>"]
    revision = (record.get("agreement") or {}).get("revision")
    if revision:
        parts.append(
            '<div class="callout"><p class="big">'
            f"{_e(_balance_sentence(revision.get('revised_net'), revision.get('tenant'), record, roles))}</p>"
            "<p>Saldo da proposta revisada aceita pelas duas partes. Os lançamentos contestados "
            "ficaram fora deste acordo: nenhuma das partes renunciou a eles nem os reconheceu.</p></div>"
        )
    by_index = {item.get("index"): item for item in dispute.get("scenarios") or []}
    if len(scenarios) > 1:
        parts.append("<p>A memória tem cenários alternativos: os valores de um nunca se somam aos de outro.</p>")
    for index, scenario in enumerate(scenarios):
        consolidated = by_index.get(index) or {}
        if len(scenarios) > 1:
            parts.append(f"<h3>Cenário {index + 1}: {_e(scenario.get('premise'))}</h3>")
        label = "Saldo da memória de cálculo" if revision else "Saldo"
        parts.append(f"<p>{label}: <b>{_e(_balance_sentence(scenario.get('net'), scenario.get('tenant'), record, roles))}</b></p>")
        parts.append(
            f"<p class=\"muted\">Créditos do locatário {_e(format_money(scenario.get('credits') or 0, 'BRL'))} · "
            f"débitos do locatário {_e(format_money(scenario.get('debits') or 0, 'BRL'))}</p>"
        )
        if consolidated:
            parts.append(
                "<p class=\"muted\">Saldo só do que as duas partes já reconhecem: "
                f"{_e(format_money(consolidated.get('uncontested_balance') or 0, 'BRL'))}</p>"
            )
        if (scenario.get("agreement") or {}).get("kind") == "authorization":
            parts.append('<p class="muted">Desconto dos débitos na caução: autorizado pelas duas partes '
                         'neste caso, antes da trava dos documentos.</p>')
        for issue in scenario.get("pending") or []:
            parts.append(f'<p class="muted">Pendente: {_e(issue)}</p>')
    return parts


def _lines(record: Dict[str, Any]) -> List[str]:
    memory = _memory(record) or {}
    dispute = record.get("rental_dispute") or {}
    consolidated = dispute.get("scenarios") or []
    source = consolidated or [
        {"index": i, "premise": s.get("premise"), "lines": s.get("lines") or []}
        for i, s in enumerate(memory.get("scenarios") or [])
    ]
    if not any(scenario.get("lines") for scenario in source):
        return []
    excluded = {line.get("id") for line in ((record.get("agreement") or {}).get("revision") or {}).get("excluded_lines") or []}
    parts = ["<h2>Lançamentos acordados e contestados</h2>",
             '<p class="muted">Crédito: a favor do locatário. Débito: a favor do locador. '
             "Concordar com um lançamento não é o mesmo que aceitar a proposta.</p>"]
    for scenario in source:
        if len(source) > 1:
            parts.append(f"<h3>Cenário {int(scenario.get('index') or 0) + 1}: {_e(scenario.get('premise'))}</h3>")
        for position, title in GROUPS:
            lines = [line for line in scenario.get("lines") or [] if line.get("position") == position]
            if not lines:
                continue
            parts.append(f"<h3>{_e(title)} ({len(lines)})</h3>")
            for line in lines:
                value = line.get("display") or "valor indeterminado"
                scopes = ", ".join(SCOPES.get(item, item) for item in line.get("contested_scopes") or [])
                note = f" · contestado quanto a: {_e(scopes)}" if scopes else ""
                if line.get("id") in excluded:
                    note += ' · <span class="excluded">fora deste acordo</span>'
                if line.get("issue"):
                    note += f" · pendência: {_e(line['issue'])}"
                parts.append(
                    f'<p class="line">{_e(str(line.get("label") or "").capitalize())} · {_e(line.get("id"))} · '
                    f'{_e(line.get("side"))}: <span class="value">{_e(value)}</span>{note}</p>'
                )
    return parts


def _terms(record: Dict[str, Any]) -> List[str]:
    agreement = record.get("agreement") or {}
    if not agreement.get("terms"):
        return []
    parts = [f"<h2>Termos aceitos (rodada {_e(agreement.get('round_number'))})</h2>"]
    parts += [f"<p>• {_e(term)}</p>" for term in agreement["terms"]]
    return parts


def _decision(record: Dict[str, Any]) -> List[str]:
    """Dispositivo da decisão (ou proposta fundamentada): o que as partes
    aceitam quando acatam a decisão, com prazos e obrigações."""
    kind = (record.get("outcome") or {}).get("kind")
    decision = record.get("decision") or {}
    if kind not in ("decision", "no_merit_decision") or not decision:
        return []
    rental = bool(_memory(record))
    title = "Proposta fundamentada" if rental else "Dispositivo da decisão"
    parts = [f"<h2>{_e(title)}</h2>"]
    if decision.get("outcome_label"):
        parts.append(f"<p><b>{_e(decision['outcome_label'])}</b></p>")
    if decision.get("operative_text"):
        parts += [f"<p>{_e(paragraph)}</p>" for paragraph in str(decision["operative_text"]).split("\n") if paragraph.strip()]
    remedy = decision.get("remedy_calculation") or {}
    if remedy.get("result_minor_units") is not None:
        parts.append(f"<p>Valor apurado: <b>{_e(format_money(remedy['result_minor_units'], remedy.get('currency')))}</b></p>")
    reasons = [item.get("label") for item in decision.get("abstention_reasons") or [] if item.get("label")]
    if kind == "no_merit_decision" and reasons:
        parts.append("<p>Motivos da abstenção:</p>")
        parts += [f"<p>• {_e(reason)}</p>" for reason in reasons]
    return parts


def _acceptances(record: Dict[str, Any], roles: Dict[str, str]) -> Dict[str, List[str]]:
    """O que cada parte aceitou, e quando. Vai no bloco de assinatura dela."""
    kind = (record.get("outcome") or {}).get("kind")
    result: Dict[str, List[str]] = {party: [] for party in PARTY_LABELS}
    for party in PARTY_LABELS:
        consent = (((record.get("parties") or {}).get(party) or {}).get("consent") or {})
        if consent.get("accepted_at"):
            result[party].append(f"Aderiu ao procedimento em {when(consent['accepted_at'])}")
    if kind == "agreement":
        accepted = (record.get("agreement") or {}).get("accepted_at") or {}
        for party in PARTY_LABELS:
            result[party].append(f"Aceitou a proposta em {when(accepted.get(party))}")
    acceptance = (record.get("legal_effect") or {}).get("decision_acceptance") or {}
    for party, moment in (acceptance.get("accepted_at") or {}).items():
        if party in result:
            result[party].append(f"Aceitou a proposta fundamentada em {when(moment)}")
    withdrawal = record.get("withdrawal") or {}
    if kind == "withdrawn" and withdrawal.get("party") in result:
        result[withdrawal["party"]].append(f"Optou pela via judicial em {when(withdrawal.get('recorded_at'))}")
    return result


def _signatures(record: Dict[str, Any], roles: Dict[str, str]) -> List[str]:
    acts = _acceptances(record, roles)
    parts = ["<h2>Identificação e assinatura das partes</h2>",
             '<p class="muted">Os aceites abaixo foram dados eletronicamente na Valinor, cada um por '
             "uma conta própria, e estão na trilha de auditoria. A assinatura à mão é opcional e "
             "serve só à via impressa.</p>"]
    for party in PARTY_LABELS:
        info = (record.get("parties") or {}).get(party) or {}
        tax_id = info.get("tax_id") or {}
        document_label = (tax_id.get("kind") or "CPF/CNPJ").upper()
        rows = [
            f"<p><b>{_e(_name(record, party))}</b> · {_e(roles.get(party, ''))}</p>",
            f"<p>{_e(document_label)}: {_e(tax_id.get('formatted') or 'não informado pela parte')}</p>",
        ]
        rows += [f"<p>{_e(item)}</p>" for item in acts[party]]
        rows.append(f'<p class="sign">Assinatura de {_e(_name(record, party))}</p>')
        parts.append(f'<div class="party">{"".join(rows)}</div>')
    return parts


def _closing(record: Dict[str, Any]) -> List[str]:
    effect = record.get("legal_effect") or {}
    parts = []
    if effect.get("next_steps"):
        parts.append("<h2>Próximos passos</h2>")
        parts += [f"<p>• {_e(step)}</p>" for step in effect["next_steps"]]
    parts.append("<h2>Natureza deste documento</h2>")
    if effect.get("instrument_label"):
        parts.append(f"<p><b>{_e(effect['instrument_label'])}</b></p>")
    parts.append(f"<p>{_e(record.get('legal_notice') or '')}</p>")
    parts.append("<h2>Autenticidade</h2>")
    signature = f"{record.get('signature_algorithm') or ''} {record.get('key_id') or ''}".strip()
    parts.append(
        f"<p>Auto nº {_e(record.get('record_number'))}, assinado pela plataforma ({_e(signature)}). "
        "Para conferir, envie o auto em JSON (baixado na tela do caso) para "
        "POST /decision-records/verify: um único caractere alterado invalida o hash.</p>"
    )
    parts.append(f'<p class="hash">SHA-256 do auto: {_e(record.get("record_hash"))}</p>')
    return parts


def render_html(record: Dict[str, Any]) -> str:
    roles = _roles(record)
    sections = (_header(record, roles) + _balance(record, roles) + _lines(record)
                + _terms(record) + _decision(record) + _signatures(record, roles) + _closing(record))
    return "<body>" + "".join(sections) + "</body>"


def build_decision_record_pdf(record: Dict[str, Any]) -> BytesIO:
    story = pymupdf.Story(html=render_html(record), user_css=CSS)
    buffer = BytesIO()
    writer = pymupdf.DocumentWriter(buffer)
    area = PAGE + (MARGIN, MARGIN, -MARGIN, -(MARGIN + FOOTER))
    more = True
    while more:
        device = writer.begin_page(PAGE)
        more, _ = story.place(area)
        story.draw(device)
        writer.end_page()
    writer.close()

    document = pymupdf.open("pdf", buffer.getvalue())
    short = str(record.get("record_hash") or "")[:16]
    total = document.page_count
    for number, page in enumerate(document, start=1):
        page.insert_text(
            (MARGIN, PAGE.height - MARGIN),
            f"Valinor · Auto nº {record.get('record_number')} · {short}... · página {number} de {total}",
            fontsize=7,
            fontname="helv",
            color=(0.36, 0.42, 0.39),
        )
    document.set_metadata({
        "title": f"{TITLES.get((record.get('outcome') or {}).get('kind'), 'Termo final')} · "
                 f"{record.get('case_title') or ''}",
        "author": "Valinor",
        "subject": f"Auto {record.get('record_hash')}",
    })
    output = BytesIO(document.tobytes(garbage=3, deflate=True))
    output.seek(0)
    return output
