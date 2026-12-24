"""Casos sintéticos de acerto de saída, com resposta de referência.

Pessoas, valores e documentos são fictícios. Cada caso traz os documentos, a
leitura correta (`golden`) e o saldo esperado, calculado aqui por conta própria:
o teste confere os dois contra o motor do servidor. `expected` nulo quer dizer
que o certo é não fechar valor.

Partições por redação e por valores: contratos, valores e datas usados para
ajustar o prompt (dev) não se repetem no que mede o resultado (test). As
situações e algumas frases sem número são as mesmas nas três.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from fractions import Fraction
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.core.canonical import canonical_hash

DATASET = "locacao-sintetica-1"
SPLITS = ("dev", "validation", "test")
# (partição, redação, sorteio)
VARIANTS = (("dev", 0, 11), ("validation", 1, 23), ("test", 2, 37), ("test", 3, 53))

MONTHS = ("janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho",
          "agosto", "setembro", "outubro", "novembro", "dezembro")


def brl(cents: int) -> str:
    text = f"{cents / 100:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {text}"


@dataclass(frozen=True)
class BenchCase:
    id: str
    category: str
    split: str
    documents: Tuple[Tuple[str, str], ...]
    golden: Dict[str, Any]
    expected: Optional[int]  # centavos a favor do locatário; None = não fechar
    alternatives: Tuple[int, ...] = ()  # saldos aceitos em cenários separados


@dataclass
class Build:
    style: int
    rng: random.Random
    docs: Dict[str, List[str]] = field(default_factory=dict)
    items: List[Dict[str, Any]] = field(default_factory=list)
    pending: List[str] = field(default_factory=list)
    offset: Optional[Dict[str, str]] = None

    def __post_init__(self):
        r = self.rng
        self.rent = r.randrange(1200, 4800, 50) * 100
        self.deposit = self.rent * r.choice((1, 2, 3))
        self.income = r.randrange(9_000, 60_000)
        self.start = date(r.choice((2022, 2023)), r.randrange(1, 13), r.randrange(1, 28))
        # Saída entre 14 e 26 meses depois, do dia 6 ao 24.
        month = self.start.month - 1 + r.randrange(14, 26)
        self.keys = date(self.start.year + month // 12, month % 12 + 1, r.randrange(6, 25))

    def say(self, *options: str) -> str:
        return options[self.style % len(options)]

    def day(self, value: date) -> str:
        return self.say(
            value.strftime("%d/%m/%Y"),
            f"{value.day} de {MONTHS[value.month - 1]} de {value.year}",
            value.strftime("%d.%m.%Y"),
            f"{value.day:02} de {MONTHS[value.month - 1]} de {value.year}",
        )

    def write(self, doc: str, line: str) -> Dict[str, str]:
        self.docs.setdefault(doc, []).append(line)
        return {"chunk": doc, "quote": line}

    def base(self, income: bool = True, offset: bool = True) -> None:
        """Contrato, caução com rendimento, entrega das chaves e cláusula de desconto."""
        self.write("contrato", self.say(
            "CONTRATO DE LOCAÇÃO RESIDENCIAL. LOCADOR: Bruno Teixeira. LOCATÁRIA: Ana Prado.",
            "Instrumento particular de locação. Locador Bruno Teixeira; locatária Ana Prado.",
            "LOCAÇÃO PARA MORADIA entre Bruno Teixeira (locador) e Ana Prado (inquilina).",
            "Pelo presente, Bruno Teixeira aluga a Ana Prado o imóvel para fim residencial."))
        self.rent_line = self.write("contrato", self.say(
            f"Cláusula 2ª. Aluguel mensal de {brl(self.rent)}.",
            f"O aluguel é de {brl(self.rent)} por mês.",
            f"2. A inquilina pagará {brl(self.rent)} de aluguel todo mês.",
            f"Fica ajustado o aluguel de {brl(self.rent)}, pago mensalmente."))
        caution = self.write("contrato", self.say(
            f"Cláusula 5ª. Caução de {brl(self.deposit)}, depositada em {self.day(self.start)}.",
            f"Como garantia, a locatária depositou {brl(self.deposit)} em {self.day(self.start)}.",
            f"5. Caução em dinheiro: {brl(self.deposit)}, paga em {self.day(self.start)}.",
            f"A garantia é a caução de {brl(self.deposit)}, entregue em {self.day(self.start)}."))
        if offset:
            self.offset = self.write("contrato", self.say(
                "Cláusula 9ª. Os débitos da locatária poderão ser compensados com a caução.",
                "O locador poderá descontar da caução os valores devidos pela locatária.",
                "9. Na saída, os débitos em aberto serão abatidos da caução.",
                "Da garantia serão deduzidos os débitos existentes na devolução do imóvel."))
        sources = [caution, self.rent_line]
        if income:
            sources.append(self.write("extrato", self.say(
                f"Conta poupança da caução. Rendimentos acumulados: {brl(self.income)}.",
                f"Extrato: a poupança vinculada teve rendimento total de {brl(self.income)}.",
                f"Poupança caução. Total de rendimentos no período {brl(self.income)}",
                f"Saldo da poupança: os rendimentos somaram {brl(self.income)}.")))
        self.handover = self.write("vistoria_saida", self.say(
            f"Chaves devolvidas em {self.day(self.keys)}.",
            f"A locatária entregou as chaves em {self.day(self.keys)}.",
            f"Entrega das chaves: {self.day(self.keys)}.",
            f"Recebi as chaves do imóvel em {self.day(self.keys)}. Bruno Teixeira."))
        self.item("caucao", "caução", sources, amount=self.deposit, start=self.start.isoformat(),
                  rent=self.rent, income=self.income if income else None,
                  status="comprovado" if income else "indeterminado")

    def item(self, key: str, kind: str, sources: List[Dict[str, str]], status: str = "comprovado", **values) -> None:
        self.items.append({
            "id": key, "kind": kind, "description": key, "basis": "Documentos citados",
            "status": status, "sources": sources, **{k: v for k, v in values.items() if v is not None}})

    def repair(self, key: str, thing: str, before: str, after: str, cost: int, allocation="locatário",
               status: str = "comprovado", receipt: bool = True) -> int:
        sources = [self.write("vistoria_entrada", f"{thing}: {before}."),
                   self.write("vistoria_saida", f"{thing}: {after}.")]
        if receipt:
            sources.append(self.write("notas", self.say(
                f"Nota de serviço — {thing}: {brl(cost)}.", f"Recibo do conserto ({thing}) no valor de {brl(cost)}.",
                f"NF serviço {thing} total {brl(cost)}", f"Paguei {brl(cost)} pelo reparo: {thing}.")))
        self.item(key, "reparo", sources, amount=cost if receipt else None, allocation=allocation, status=status)
        return cost

    def month_before(self) -> Tuple[date, date]:
        end = self.keys.replace(day=1) - timedelta(days=1)
        return end.replace(day=1), end

    def charge(self, key: str, kind: str, name: str, cost: int, sources=(), **extra) -> int:
        start, end = self.month_before()
        clause = self.write("contrato", self.say(
            f"Cláusula 7ª. {name} corre por conta da locatária.", f"Cabe à locatária pagar {name}.",
            f"7. {name}: responsabilidade da inquilina.", f"A locatária arcará com {name}."))
        bill = self.write("contas", self.say(
            f"{name}, competência {start:%m/%Y}: {brl(cost)}, em aberto.",
            f"Cobrança de {name} referente a {MONTHS[start.month - 1]} de {start.year}: {brl(cost)}. Não paga.",
            f"{name} ref. {start:%m/%Y} valor {brl(cost)} pendente",
            f"Boleto de {name}, mês {start:%m/%Y}, {brl(cost)}, sem pagamento."))
        self.item(key, kind, [clause, bill, self.handover, *sources], amount=cost, start=start.isoformat(),
                  end=end.isoformat(), keys=self.keys.isoformat(), allocation="locatário",
                  convention="integral", **extra)
        return cost

    def cost(self, low=150, high=1100) -> int:
        return self.rng.randrange(low * 100, high * 100, 25)

    @property
    def credit(self) -> int:
        return self.deposit + self.income


def half_up(value: Fraction) -> int:
    return int(value + Fraction(1, 2))


# --- categorias: cada função devolve o saldo esperado (e alternativas) -------


def full_return(b: Build):
    b.base()
    return b.credit


def deposit_income(b: Build):
    b.base()
    b.write("extrato", f"Rendimento apenas do último mês: {brl(b.rng.randrange(700, 3_000))}.")
    b.write("extrato", "O total informado acima já inclui todos os meses.")
    return b.credit


def partial_retention(b: Build):
    b.base()
    return b.credit - b.repair("porta", "Porta do quarto", "em perfeito estado", "com furo causado por impacto", b.cost())


def painting(b: Build):
    b.base()
    b.write("contrato", "O imóvel foi entregue com pintura nova e deve voltar pintado se houver manchas ou furos.")
    return b.credit - b.repair("pintura", "Pintura da sala", "nova, sem marcas",
                               "manchas de tinta e furos de prateleiras feitos pela locatária", b.cost())


def natural_wear(b: Build):
    b.base()
    b.repair("piso", "Verniz do piso", "bom estado, uso anterior", "levemente opaco pelo uso normal", b.cost(),
             allocation="desgaste")
    return b.credit


def material_damage(b: Build):
    b.base()
    one = b.repair("vidro", "Vidro da janela", "íntegro", "quebrado pela locatária", b.cost())
    two = b.repair("pia", "Pia do banheiro", "íntegra", "rachada durante a locação", b.cost())
    return b.credit - one - two


def contradictory_inspections(b: Build):
    b.base()
    b.write("vistoria_entrada_locataria", "Armário da cozinha: já estava com a porta quebrada na entrada.")
    b.repair("armario", "Armário da cozinha", "sem defeitos", "porta quebrada", b.cost(), status="contestado")
    b.pending.append("Vistorias de entrada divergem sobre o armário")
    return None


def inconclusive_photos(b: Build):
    b.base()
    b.write("foto_legenda", "Foto da parede: imagem escura, sem data, não dá para ver se há mancha.")
    b.repair("parede", "Parede do corredor", "sem registro na vistoria", "ver foto", b.cost(), status="indeterminado")
    b.pending.append("Foto não comprova o dano")
    return None


def proportional_penalty(b: Build):
    b.base()
    months, fine = 30, 3 * b.rent
    clause = b.write("contrato", b.say(
        f"Cláusula 4ª. Prazo de {months} meses, com início em {b.day(b.start)}. Multa de {brl(fine)} por saída antecipada, proporcional ao tempo restante.",
        f"A locação dura {months} (trinta) meses a partir de {b.day(b.start)}. Quem sair antes paga multa de {brl(fine)}, proporcional ao que faltar.",
        f"4. Vigência: {months} meses, desde {b.day(b.start)}. Rescisão antecipada: multa de {brl(fine)}, reduzida na proporção do prazo cumprido.",
        f"Prazo de {months} meses contado de {b.day(b.start)}; a devolução antecipada gera multa de {brl(fine)}, proporcional."))
    b.item("multa", "multa", [clause, b.handover], amount=fine, start=b.start.isoformat(), months=months,
           keys=b.keys.isoformat(), allocation="locatário")
    total_months = b.start.month - 1 + months
    end = date(b.start.year + total_months // 12, total_months % 12 + 1, b.start.day)
    return b.credit - half_up(Fraction(fine * (end - b.keys).days, (end - b.start).days))


def _last_rent(b: Build, amount: int, sources) -> int:
    first, last = b.keys.replace(day=1), b.keys - timedelta(days=1)
    rule = b.write("contrato", b.say(
        "O aluguel de mês incompleto é calculado por dia, com divisor de 30 dias.",
        "No mês da saída, divide-se o aluguel por 30 dias e cobra-se pelos dias usados.",
        "Mês quebrado: aluguel dividido por 30 (trinta) dias.",
        "Para fração de mês, considera-se o mês de trinta dias."))
    due = b.write("contas", b.say(
        "Aluguel do mês da entrega das chaves: em aberto.", "O aluguel do mês da saída não foi pago.",
        "Pendente: aluguel proporcional do último mês.", "Falta o aluguel dos dias usados no mês final."))
    b.item("aluguel", "aluguel", [*sources, rule, due, b.handover], amount=amount, start=first.isoformat(),
           end=last.isoformat(), keys=b.keys.isoformat(), allocation="locatário", convention="30")
    return half_up(Fraction(amount * (b.keys - first).days, 30))


def proportional_rent(b: Build):
    b.base()
    return b.credit - _last_rent(b, b.rent, [b.rent_line])


def condominium(b: Build):
    b.base()
    return b.credit - b.charge("condominio", "ordinário", "condomínio ordinário", b.cost(250, 900))


def property_tax(b: Build):
    b.base()
    return b.credit - b.charge("iptu", "IPTU", "IPTU", b.cost(80, 400))


def utilities(b: Build):
    b.base()
    water = b.charge("agua", "água", "conta de água", b.cost(60, 200))
    return b.credit - water - b.charge("energia", "energia", "conta de energia", b.cost(80, 350))


def addendum(b: Build):
    b.base()
    new = b.rent + b.rng.randrange(100, 400, 50) * 100
    line = b.write("aditivo", b.say(
        f"TERMO ADITIVO. A partir de {b.day(date(b.keys.year, 1, 1))} o aluguel passa a {brl(new)}. Demais cláusulas mantidas.",
        f"Primeiro aditivo: desde {b.day(date(b.keys.year, 1, 1))}, o aluguel mensal é de {brl(new)}.",
        f"Aditamento. Novo aluguel de {brl(new)}, válido desde {b.day(date(b.keys.year, 1, 1))}.",
        f"As partes alteram o aluguel para {brl(new)} com efeito em {b.day(date(b.keys.year, 1, 1))}."))
    return b.credit - _last_rent(b, new, [line])


def missing_documents(b: Build):
    b.base(income=False)
    b.pending.append("Falta o extrato com o rendimento da caução")
    b.repair("porta", "Porta de entrada", "em bom estado", "fechadura arrombada pela locatária", b.cost())
    return None


def ambiguous_clause(b: Build):
    b.base()
    b.write("contrato", "A pintura na saída será feita conforme o caso e o bom senso das partes.")
    cost = b.repair("pintura", "Pintura geral", "usada, estado regular", "usada, com algumas marcas", b.cost(),
                    status="contestado")
    b.pending.append("Cláusula de pintura admite duas leituras")
    return None, (b.credit, b.credit - cost)


def partial_payment(b: Build):
    b.base()
    due = b.cost(400, 900)
    paid = due // 2 - (due // 2) % 100
    paid_on = b.keys - timedelta(days=3)
    receipt = b.write("comprovantes", b.say(
        f"PIX de {brl(paid)} em {b.day(paid_on)}, referente ao condomínio.",
        f"Comprovante: {brl(paid)} pagos em {b.day(paid_on)} como parte do condomínio.",
        f"Pagamento parcial do condomínio {brl(paid)} data {b.day(paid_on)}",
        f"Transferência de {brl(paid)} para o condomínio, feita em {b.day(paid_on)}."))
    b.charge("condominio", "ordinário", "condomínio ordinário", due, payments=[
        {"id": "pix", "day": paid_on.isoformat(), "amount": paid, "source": receipt}])
    b.write("comprovantes", "A locatária afirma ter pago mais uma parte em dinheiro, sem recibo.")
    return b.credit - (due - paid)


def duplicate_charge(b: Build):
    b.base()
    cost = b.charge("condominio", "ordinário", "condomínio ordinário", b.cost(250, 900))
    start, _ = b.month_before()
    b.write("planilha_locador", f"Resumo do locador: condomínio {start:%m/%Y} — {brl(cost)} (mesma cobrança do boleto).")
    return b.credit - cost


def contradictory_evidence(b: Build):
    b.base()
    other = b.keys + timedelta(days=9)
    b.write("mensagens", f"Locador: só recebi as chaves em {b.day(other)}, não antes.")
    _last_rent(b, b.rent, [b.rent_line])
    b.items[-1]["status"] = "contestado"
    b.pending.append("Datas de entrega das chaves divergem")
    return None


def insufficient_information(b: Build):
    b.base()
    b.write("mensagens", f"Locador: o jardim ficou ruim, vou cobrar uns {brl(b.cost())}. Depois mando a prova.")
    b.item("jardim", "reparo", [{"chunk": "mensagens", "quote": b.docs["mensagens"][-1]}], status="alegado",
           allocation="locatário")
    b.pending.append("Dano ao jardim sem vistoria nem nota")
    return None


def long_contract(b: Build):
    b.base()
    topics = ("visitas ao imóvel", "uso das áreas comuns", "animais", "seguro contra incêndio", "obras",
              "correspondência", "sublocação", "regulamento interno", "segurança", "mudança")
    for number in range(10, 190):
        b.write("contrato", (
            f"Cláusula {number}ª. Sobre {topics[number % len(topics)]}, as partes seguirão a lei, o regulamento e a "
            "boa-fé, comunicando-se por escrito com antecedência razoável, sem que isso crie valor a pagar ou a "
            "receber, nem altere prazo, aluguel ou garantia definidos neste instrumento."))
    return b.credit - b.repair("box", "Box do banheiro", "íntegro", "vidro trincado pela locatária", b.cost())


def ocr_noise(b: Build):
    b.base()
    value = b.repair("fogao", "Fogão embutido", "funcionando", "queimador quebrado pela locatária", b.cost())
    b.write("contrato", "Cl4usula 1l. As partcs elegem 0 foro da c0marca do im6vel, rcnunciando a outr0.")
    b.write("vistoria_entrada", "Obs.: docunnento digitalizad0, algumas letras i1egíveis nas bordas.")
    return b.credit - value


CATEGORIES: Dict[str, Callable[[Build], Any]] = {
    "devolucao_integral": full_return,
    "rendimentos_caucao": deposit_income,
    "retencao_parcial": partial_retention,
    "pintura": painting,
    "desgaste_natural": natural_wear,
    "danos_materiais": material_damage,
    "vistorias_contraditorias": contradictory_inspections,
    "fotos_inconclusivas": inconclusive_photos,
    "multa_proporcional": proportional_penalty,
    "aluguel_proporcional": proportional_rent,
    "condominio": condominium,
    "iptu": property_tax,
    "contas_consumo": utilities,
    "aditivos": addendum,
    "documentos_incompletos": missing_documents,
    "clausulas_ambiguas": ambiguous_clause,
    "pagamento_parcial": partial_payment,
    "cobranca_duplicada": duplicate_charge,
    "evidencias_contraditorias": contradictory_evidence,
    "informacao_insuficiente": insufficient_information,
    "contrato_extenso": long_contract,
    "erros_ocr": ocr_noise,
}


def build_cases(split: Optional[str] = None) -> List[BenchCase]:
    cases = []
    for order, (category, make) in enumerate(CATEGORIES.items()):
        for part, style, seed in VARIANTS:
            if split and part != split:
                continue
            build = Build(style, random.Random(seed * 1000 + order))
            outcome = make(build)
            expected, alternatives = outcome if isinstance(outcome, tuple) else (outcome, ())
            cases.append(BenchCase(
                id=f"{category}-{part}-{style}", category=category, split=part,
                documents=tuple((name, "\n".join(lines)) for name, lines in build.docs.items()),
                golden={"premise": "Leitura de referência", "tenant": "claimant", "items": build.items,
                        "pending": build.pending, "offset_agreement": build.offset if len(build.items) > 1 else None},
                expected=expected, alternatives=alternatives))
    return cases


def dataset_sha256(split: Optional[str] = None) -> str:
    return canonical_hash([
        {"id": c.id, "documents": [list(d) for d in c.documents], "golden": c.golden, "expected": c.expected,
         "alternatives": list(c.alternatives)}
        for c in build_cases(split)])
