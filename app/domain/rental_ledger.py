"""Liquidação em centavos. Intervalos [início, fim), taxas em pontos-base."""
import re
from calendar import monthrange
from datetime import date
from fractions import Fraction
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.canonical import canonical_hash
from app.core.hashing import sha256_text
from app.domain.calculation import format_brl

VERSION = "locacao-1"
ROUND = "meio para cima, uma vez por obrigação"
Money = Annotated[int, Field(strict=True, ge=0, le=10**12)]
Text = Annotated[str, Field(min_length=1, max_length=1500)]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Reference(Model):
    chunk: Text
    quote: Text


class Dated(Model):
    @field_validator("start", "end", "day", "keys", "due", "through", mode="before", check_fields=False)
    @classmethod
    def calendar_only(cls, value):
        if value is not None and type(value) is not date and (
            not isinstance(value, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value)
        ):
            raise ValueError("Use datas civis AAAA-MM-DD")
        return value


class Payment(Dated):
    id: Text
    day: date
    amount: Money
    source: Reference


class Item(Dated):
    id: Text
    kind: Literal["caução", "multa", "aluguel", "ordinário", "extraordinário",
                  "IPTU", "água", "energia", "gás", "outro", "reparo", "crédito"]
    description: Text
    basis: Text
    status: Literal["comprovado", "alegado", "contestado", "estimado", "indeterminado"]
    sources: list[Reference]
    amount: Money | None = None
    start: date | None = None
    end: date | None = None
    keys: date | None = None
    rent: Money | None = None
    income: Money | None = None
    allocation: Literal["locatário", "locador", "dispensa", "desgaste", "preexistente", "melhoria"] | None = None
    convention: Literal["calendário", "30", "integral"] | None = None
    depreciation_bps: Money | None = None
    payments: list[Payment] = []
    due: date | None = None
    through: date | None = None
    daily_bps: Money | None = None
    fine_bps: Money | None = None
    adjustment_bps: Money | None = None
    index: Text | None = None


class Scenario(Model):
    premise: Text
    tenant: Literal["claimant", "respondent"] | None
    items: list[Item] = Field(max_length=200)
    pending: list[Text]
    offset_agreement: Reference | None = None


def require(condition, message):
    if not condition:
        raise ValueError(message)


def evidence(manifest, chunks):
    docs = {d["id"]: d for d in manifest["documents"] if d.get("admitted")}
    locked = {c["id"]: c for c in manifest["chunks"]}
    result = {}
    for chunk in chunks:
        c = locked.get(chunk["id"])
        if not c or c["document_id"] != chunk["document_id"]:
            continue
        doc = docs.get(c["document_id"])
        if doc and doc.get("sha256") and c["sha256"] == sha256_text(chunk["text"]):
            result[c["id"]] = dict(c, document_sha256=doc["sha256"],
                                   name=doc.get("name"), text=chunk["text"])
    return result


def cite(ref, pool):
    chunk = pool.get(ref.chunk)
    require(chunk and ref.quote in chunk["text"], "Trecho admitido ausente ou alterado")
    return {**{k: v for k, v in chunk.items() if k != "text"}, "quote": ref.quote}


def check_values(obj, text):
    if isinstance(obj, Item):
        if obj.index:
            require(obj.index.casefold() in text.casefold(), "Comprovar índice contratual")
        if obj.convention == "30":
            require(re.search(r"\b30\s+dias\b", text, re.I), "Comprovar divisor de 30 dias")
        if obj.kind == "IPTU" and obj.allocation == "locatário":
            require("iptu" in text.casefold(), "Comprovar cláusula de IPTU")
        if obj.depreciation_bps is not None:
            require("deprecia" in text.casefold(), "Comprovar depreciação técnica ou contratual")
        if obj.income is not None:
            require(re.search("rendiment|poupança", text, re.I), "Comprovar rendimentos")
    for key, value in vars(obj).items():
        if isinstance(value, date):
            require(value.isoformat() in text or value.strftime("%d/%m/%Y") in text,
                    f"Comprovar data de {key}")
        if type(value) is not int:
            continue
        plain = f"{value//100},{value%100:02}"
        if key.endswith("_bps"):
            token = plain.rstrip("0").rstrip(",")
            pattern = re.escape(token) + (r"(?:,0+)?" if "," not in token else "0*") + r"\s*%"
        else:
            pattern = "(?:" + re.escape(plain) + "|" + re.escape(format_brl(value)[3:]) + r")(?!\s*%)"
        require(re.search(r"(?<![\d.,-])" + pattern + r"(?!\d)", text),
                f"Comprovar {key} em trecho literal")


def days(a, b):
    require(a and b and b > a, "Comprovar período crescente")
    return (b-a).days


def principal(i):
    require(i.amount is not None, "Comprovar valor original")
    a = i.amount
    if i.kind == "caução":
        require(i.start and i.rent and i.income is not None, "Comprovar depósito, aluguel e rendimento")
        require(a <= 3*i.rent, "Caução acima de três aluguéis. Revisar excedente")
        return a+i.income, "depósito + rendimentos", {"limite": 3*i.rent}
    if i.kind == "multa":
        total = days(i.start, i.end)
        require(i.keys and i.keys >= i.start, "Conferir devolução das chaves")
        require(i.allocation in ("dispensa", "locatário"), "Verificar dispensa")
        left = max(0, (i.end-i.keys).days)
        waived = i.allocation == "dispensa"
        return (0 if waived else Fraction(a*left, total),
                "dispensa" if waived else "multa × dias restantes / dias totais",
                {"cumpridos": total-left, "restantes": left, "total": total})
    if i.kind == "crédito":
        return a, "crédito documentado", {}
    if i.kind == "reparo":
        require(i.allocation in ("locatário", "locador", "desgaste", "preexistente", "melhoria"),
                "Conferir vistorias e responsabilidade")
        if i.allocation != "locatário":
            return 0, "excluído por atribuição", {}
        if i.depreciation_bps is None:
            return a, "custo atribuído", {}
        require(i.depreciation_bps <= 10000, "Depreciação acima de 100%")
        return Fraction(a*(10000-i.depreciation_bps), 10000), "custo × (1 − depreciação)", {}
    duration = days(i.start, i.end)
    require(i.allocation in ("locador", "locatário"), "Comprovar responsabilidade")
    if i.allocation == "locador":
        return 0, "encargo do locador", {}
    require(i.kind != "extraordinário", "Rever encargo extraordinário")
    require(i.convention, "Comprovar convenção de rateio")
    if i.kind == "aluguel":
        require(i.keys and i.end <= i.keys, "Conferir limite das chaves")
    if i.convention == "integral":
        return a, "valor integral da competência", {}
    denominator = 30 if i.convention == "30" else monthrange(i.start.year, i.start.month)[1]
    require(duration <= denominator and duration <= monthrange(i.start.year, i.start.month)[1]-i.start.day+1,
            "Separar competências ou revisar divisor")
    return Fraction(a*duration, denominator), "base × dias / divisor", {"dias": duration, "divisor": denominator}


def settle(i, base):
    payments = sorted(i.payments, key=lambda p: (p.day, p.id))
    if i.kind == "caução":
        require(all(p.day >= i.start for p in payments), "Devolução anterior ao depósito")
    balance = base - sum(p.amount for p in payments)
    require(balance >= 0, "Pagamento excedente. Segregar crédito")
    if not any(x is not None for x in (i.due, i.through, i.daily_bps, i.fine_bps, i.adjustment_bps, i.index)):
        return balance, ""
    days(i.due, i.through)
    require(base and all(p.day <= i.through for p in payments), "Revisar incidência de mora")
    require(bool(i.index) == (i.adjustment_bps is not None), "Comprovar índice e variação")
    require(i.adjustment_bps is None or not payments, "Segmentar correção com pagamentos")
    require(any((i.daily_bps, i.fine_bps, i.adjustment_bps)), "Comprovar taxa contratual")
    outstanding = base
    cursor = i.due
    weighted = 0
    for p in payments:
        if p.day > cursor:
            weighted += outstanding*(p.day-cursor).days
            cursor = p.day
        outstanding -= p.amount
    weighted += outstanding*(i.through-cursor).days
    overdue = base-sum(p.amount for p in payments if p.day <= i.due)
    extra = weighted*(i.daily_bps or 0) + overdue*((i.fine_bps or 0)+(i.adjustment_bps or 0))
    return balance + Fraction(extra, 10000), " + [Σ(saldo × dias) × juros diários + vencido × (multa única + variação)] / 10000"


def calculate(scenario, pool):
    pending = set(scenario.pending)
    if not scenario.tenant or not scenario.items:
        pending.add("Identificar locatário e lançamentos")
    lines, seen, periods, keys = [], set(), {}, set()
    credit = debit = refunds = payments = 0
    rules = {"caução": "deposit", "multa": "penalty", "reparo": "condition"}
    for i in sorted(scenario.items, key=lambda x: (x.id, canonical_hash(x.model_dump(mode="json")))):
        data = i.model_dump(mode="json", exclude_none=True)
        data["payments"].sort(key=lambda p: p["id"])
        data["sources"].sort(key=canonical_hash)
        positive = i.kind in ("caução", "crédito")
        line = dict(id=i.id, label=i.kind, inputs=data, sources=[], status=i.status,
                    rule="residential_rental_exit_v1:" + rules.get(i.kind, "charges"),
                    side="crédito" if positive else "débito", unit="centavos BRL",
                    version=VERSION, rounding=ROUND, formula="", result=None)
        lines.append(line)
        try:
            require(i.sources, "Juntar evidências")
            refs = [cite(Reference(**r), pool) for r in data["sources"]]
            line["sources"] = refs
            check_values(i, "\n".join(r["quote"] for r in refs))
            require(len({r["document_sha256"] for r in refs}) ==
                    len({r["document_id"] for r in refs}), "Documentos duplicados")
            ids = [("id", i.id)]
            if i.kind in ("multa", "caução"):
                ids.append(("único", i.kind))
            ids.append((i.kind, i.start, i.end, i.amount,
                        tuple(sorted((r["document_sha256"], r["quote"]) for r in refs))))
            for p in sorted(i.payments, key=lambda p: p.id):
                ref = cite(p.source, pool)
                line["sources"].append(ref)
                check_values(p, ref["quote"])
                ids.extend([("id", p.id), ("pagamento", p.day, p.amount, ref["document_sha256"], ref["quote"])])
            require(len(set(ids)) == len(ids) and not seen.intersection(ids), "Duplicidade de lançamento ou pagamento")
            seen.update(ids)
            if i.keys:
                keys.add(i.keys)
            if i.kind in ("crédito", "reparo", "caução") and i.end:
                days(i.start, i.end)
            if i.kind == "caução" and i.keys:
                require(i.start and i.keys >= i.start, "Chaves anteriores ao depósito")
            if i.kind == "aluguel" and i.convention == "integral":
                days(i.start, i.end)
                require(i.start.day == 1 and (i.end-i.start).days ==
                        monthrange(i.start.year, i.start.month)[1], "Comprovar rateio do aluguel")
            if i.kind in ("crédito", "caução", "multa", "reparo"):
                require(i.convention is None, "Convenção incompatível")
            require(i.kind == "caução" or (i.income is None and i.rent is None), "Dados de caução incompatíveis")
            require(i.kind == "reparo" or i.depreciation_bps is None, "Depreciação incompatível")
            base, formula, details = principal(i)
            if i.kind not in ("caução", "multa", "crédito", "reparo"):
                prior = periods.setdefault(i.kind, [])
                require(all(i.end <= a or i.start >= b for a,b in prior), "Competências sobrepostas")
                prior.append((i.start, i.end))
            value, extra = settle(i, base)
            rounded = int(value + Fraction(1, 2))
            line.update(result=rounded, display=format_brl(rounded), details=details,
                        formula=formula+" − pagamentos/devoluções"+extra)
            require(i.status == "comprovado", "Resolver situação probatória")
            paid = sum(p.amount for p in i.payments)
            if positive:
                credit += rounded
                refunds += paid
            else:
                debit += rounded
                payments += paid
        except ValueError as exc:
            line["issue"] = str(exc)
            pending.add(f"{i.id} — {exc}")
    if len(keys) > 1:
        pending.add("Datas de entrega contraditórias")
    agreement = None
    if credit and debit:
        try:
            require(scenario.offset_agreement, "Comprovar acordo de compensação e exigibilidade")
            source = cite(scenario.offset_agreement, pool)
            require(re.search(r"compensa|abatimento", source["quote"], re.I),
                    "Identificar cláusula de compensação")
            agreement = source
        except ValueError as exc:
            pending.add(str(exc))
    net = None if pending else credit-debit
    creditor = ("locatário" if net > 0 else "locador") if net else None
    debtor = ("locador" if net > 0 else "locatário") if net else None
    result = dict(version=VERSION, tenant=scenario.tenant, premise=scenario.premise,
                  lines=lines, credits=credit, debits=debit, pending=sorted(pending),
                  gross_credits=credit+refunds, gross_debits=debit+payments,
                  refunds=refunds, payments=payments,
                  agreement=agreement, offset=None if pending else min(credit, debit),
                  net=net, creditor=creditor, debtor=debtor,
                  summary="Saldo em aberto" if pending else
                  f"{debtor.capitalize()} pagaria {format_brl(abs(net))} ao {creditor}" if net else "Saldo zerado")
    return dict(result, sha256=canonical_hash(result))


def operative(memory):
    scenarios = memory["scenarios"]
    if len(scenarios) != 1 or scenarios[0]["net"] is None:
        return None
    return "Proposta voluntária. " + scenarios[0]["summary"] + "."


def verify_rental(raw, manifest, chunks, admitted):
    memory = manifest["rental_memory"]
    if "manifest_hash" in manifest:
        unsigned = {k: v for k, v in manifest.items()
                    if k not in ("manifest_hash", "platform_signature", "signature_algorithm")}
        require(manifest["manifest_hash"] == canonical_hash(unsigned), "Manifesto alterado")
    pool = {k: v for k, v in evidence(manifest, chunks).items() if v["document_id"] in admitted}
    rebuilt = [calculate(Scenario.model_validate(s), pool) for s in memory["parameters"]["scenarios"]]
    require(canonical_hash(rebuilt) == canonical_hash(memory["scenarios"]), "Memória não reproduzível")
    require(raw.get("rental_memory") == memory, "Memória divergente ou ausente")
    require(raw.get("remedy_calculation") is None and not raw.get("calculation"),
            "Valor financeiro externo à memória")
    statements = list(raw.get("limitations") or [])
    for finding in raw.get("material_findings") or []:
        statements.extend([finding.get("proposition"), finding.get("reasoning")])
    for rule in raw.get("rule_applications") or []:
        statements.extend([rule.get("application_reasoning"), rule.get("conclusion")])
    for statement in statements:
        require(not re.search(r"R\s*\$|\bBRL\b|\breais\b|\bcentavos?\b|\d+,\d{2}\b",
                              statement or "", re.I), "Valor narrativo fora da memória")
    if raw.get("outcome") == "inconclusive":
        require(raw.get("decision") == "Sem proposta financeira.", "Texto financeiro não autorizado")
    else:
        require(operative(memory) and raw.get("decision") == operative(memory),
                "Proposta divergente ou saldo em aberto")
        s = rebuilt[0]
        if s["net"] and raw.get("outcome") != "partial":
            require((raw["outcome"] == s["tenant"]) == (s["net"] > 0), "Credor divergente")
