"""Frameworks versionados do procedimento.

Não são legislação. São conjuntos contratuais e computacionais fixados no
manifesto: regras com IDs estáveis, exclusões e condições de abstenção.

Há duas camadas, e todo caso usa as duas:

- **abordagem**: como a IA trata qualquer caso — equilíbrio, proporcionalidade,
  boa-fé, vedação ao enriquecimento injusto. Hoje é `commercial_balanced_v1`;
- **matéria**: as regras do assunto em disputa, com escopo, exclusões e limite
  de valor próprios. O primeiro setor é `consumer_banking_v1` (disputas
  bancárias de massa); `digital_services_b2b_v1` continua disponível. Um setor
  novo entra como outra matéria, sem tocar no núcleo.

A abordagem não concorre com a matéria: o manifesto trava uma de cada, e a
decisão é verificada contra a composição das duas (`compose_framework`).
Manifestos travados antes da composição não têm abordagem e continuam
resolvidos só pela matéria que fixaram.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from app.core.canonical import canonical_hash


@dataclass(frozen=True)
class FrameworkRule:
    id: str
    version: str
    title: str
    description: str
    required_findings: Sequence[str] = field(default_factory=tuple)
    allowed_outcomes: Sequence[str] = field(default_factory=tuple)
    calculation_policy: str = ""
    exclusions: Sequence[str] = field(default_factory=tuple)
    abstention_conditions: Sequence[str] = field(default_factory=tuple)

    def as_dict(self) -> Dict:
        return {
            "id": self.id,
            "version": self.version,
            "title": self.title,
            "description": self.description,
            "required_findings": list(self.required_findings),
            "allowed_outcomes": list(self.allowed_outcomes),
            "calculation_policy": self.calculation_policy,
            "exclusions": list(self.exclusions),
            "abstention_conditions": list(self.abstention_conditions),
        }


@dataclass(frozen=True)
class Framework:
    id: str
    version: str
    name: str
    description: str
    in_scope: Sequence[str]
    exclusions: Sequence[str]
    rules: Sequence[FrameworkRule]
    principles: Sequence[str] = field(default_factory=tuple)
    disclaimer: str = (
        "Este framework é um conjunto contratual e computacional do "
        "procedimento Valinor. Não constitui legislação, sentença judicial "
        "nem sentença arbitral."
    )
    case_value_limit_minor_units: Optional[int] = None
    case_value_currency: str = "BRL"
    # Preenchido só na composição matéria + abordagem. Ausente, não entra no
    # dict nem no hash, e os frameworks publicados mantêm o hash de sempre.
    approach: Optional[Dict] = None
    # Matéria de relação de consumo (CDC). Liga as salvaguardas da via
    # arbitral: só vale se o consumidor escolher a arbitragem depois do
    # conflito (Lei 9.307/96, art. 4º, §2º; CDC, art. 51, VII). Falso não entra
    # no dict, para não mudar o hash das matérias já publicadas.
    consumer_relation: bool = False

    def rule_by_id(self, rule_id: str) -> Optional[FrameworkRule]:
        for rule in self.rules:
            if rule.id == rule_id:
                return rule
        return None

    def rule_ids(self) -> List[str]:
        return [rule.id for rule in self.rules]

    def hash(self) -> str:
        return canonical_hash(self.as_dict())

    def as_dict(self) -> Dict:
        data = {
            "id": self.id,
            "version": self.version,
            "name": self.name,
            "description": self.description,
            "in_scope": list(self.in_scope),
            "exclusions": list(self.exclusions),
            "principles": list(self.principles),
            "disclaimer": self.disclaimer,
            "case_value_limit_minor_units": self.case_value_limit_minor_units,
            "case_value_currency": self.case_value_currency,
            "rules": [rule.as_dict() for rule in self.rules],
        }
        if self.approach is not None:
            data["approach"] = dict(self.approach)
        if self.consumer_relation:
            data["consumer_relation"] = True
        return data

    def lock_summary(self) -> Dict:
        """Recorte fixado no manifesto: identidade, hash e IDs das regras."""
        data = {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "hash": self.hash(),
            "principles": list(self.principles),
            "exclusions": list(self.exclusions),
            "rule_ids": self.rule_ids(),
            "disclaimer": self.disclaimer,
            "case_value_limit_minor_units": self.case_value_limit_minor_units,
            "case_value_currency": self.case_value_currency,
        }
        if self.id == RENTAL_EXIT:
            # O julgador recebe o manifesto. Incluir a íntegra só na nova matéria.
            data["rules"] = [rule.as_dict() for rule in self.rules]
            data["in_scope"] = list(self.in_scope)
        if self.approach is not None:
            data["approach"] = dict(self.approach)
        if self.consumer_relation:
            data["consumer_relation"] = True
        return data


def _commercial_balanced() -> Framework:
    prefix = "commercial_balanced_v1"
    rules = (
        FrameworkRule(
            id=f"{prefix}:contract:priority",
            version="1.0.0",
            title="Prioridade contratual",
            description="Obrigações expressas no contrato prevalecem sobre alegações posteriores sem lastro.",
            required_findings=("contract_terms",),
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy="none",
            abstention_conditions=("insufficient_evidence",),
        ),
        FrameworkRule(
            id=f"{prefix}:delivery:partial",
            version="1.0.0",
            title="Cumprimento parcial",
            description="Cumprimento parcial pode justificar pagamento proporcional quando a fração for documentada.",
            required_findings=("delivery_extent",),
            allowed_outcomes=("partial", "inconclusive"),
            calculation_policy="proportional_to_established_fraction",
            abstention_conditions=("unsupported_calculation", "insufficient_evidence"),
        ),
        FrameworkRule(
            id=f"{prefix}:good_faith",
            version="1.0.0",
            title="Boa-fé",
            description="A boa-fé mitiga penalidades quando demonstrada no registro admitido.",
            required_findings=(),
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy="none",
        ),
        FrameworkRule(
            id=f"{prefix}:unjust_enrichment",
            version="1.0.0",
            title="Vedação ao enriquecimento injusto",
            description="Nenhuma parte deve reter valor sem contraprestação correspondente no registro.",
            required_findings=("payment_status",),
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy="net_of_established_consideration",
        ),
        FrameworkRule(
            id=f"{prefix}:delay:contextual",
            version="1.0.0",
            title="Atraso contextual",
            description="Atrasos devem ser analisados à luz de dependências e comunicações admitidas.",
            required_findings=("delay_attribution",),
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy="none",
            abstention_conditions=("contradictory_material_evidence",),
        ),
    )
    return Framework(
        id="commercial_balanced_v1",
        version="1.0.0",
        name="Comercial Equilibrado",
        description="Framework genérico de equilíbrio comercial para disputas documentais.",
        in_scope=(
            "obrigações contratuais documentadas",
            "entrega e pagamento em relações comerciais",
            "atraso e cumprimento parcial",
        ),
        exclusions=(
            "dano corporal",
            "saúde",
            "trabalho",
            "família",
            "fraude relevante",
            "atividade criminal",
            "direito indisponível",
        ),
        principles=(
            "prioridade contratual",
            "proporcionalidade",
            "boa-fé",
            "vedação ao enriquecimento injusto",
            "análise contextual de atrasos",
            "cumprimento parcial pode justificar pagamento proporcional",
            "prioridade à solução consensual quando houver convergência de interesses",
        ),
        rules=rules,
    )


def _digital_services_b2b() -> Framework:
    prefix = "digital_services_b2b_v1"
    rules = (
        FrameworkRule(
            id=f"{prefix}:scope:original",
            version="1.0.0",
            title="Escopo original",
            description="O escopo é o descrito no contrato ou proposta admitida, sem ampliar pedidos não documentados.",
            required_findings=("original_scope",),
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy="none",
            abstention_conditions=("insufficient_evidence", "out_of_scope"),
        ),
        FrameworkRule(
            id=f"{prefix}:scope:change_order",
            version="1.0.0",
            title="Alteração de escopo",
            description="Alteração de escopo só produz efeito se houver ordem de mudança ou aceite documentado.",
            required_findings=("scope_change",),
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy="add_or_subtract_documented_change",
            abstention_conditions=("insufficient_evidence",),
        ),
        FrameworkRule(
            id=f"{prefix}:delivery:full",
            version="1.0.0",
            title="Entrega integral",
            description="Entrega integral do escopo documentado autoriza o pagamento contratual correspondente.",
            required_findings=("delivery_complete",),
            allowed_outcomes=("respondent", "inconclusive"),
            calculation_policy="contract_price_if_established",
        ),
        FrameworkRule(
            id=f"{prefix}:delivery:partial",
            version="1.0.0",
            title="Entrega parcial",
            description="Entrega parcial documentada autoriza pagamento proporcional, nunca um percentual inventado.",
            required_findings=("delivery_extent",),
            allowed_outcomes=("partial", "inconclusive"),
            calculation_policy="proportional_to_established_fraction",
            abstention_conditions=("unsupported_calculation", "insufficient_evidence"),
        ),
        FrameworkRule(
            id=f"{prefix}:acceptance:express",
            version="1.0.0",
            title="Aceite expresso",
            description="Aceite expresso documentado confirma a entrega na extensão aceita.",
            required_findings=("express_acceptance",),
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy="none",
        ),
        FrameworkRule(
            id=f"{prefix}:acceptance:silence_not_consent",
            version="1.0.0",
            title="Silêncio não é aceite",
            description="O silêncio da contratante não equivale a aceite, salvo cláusula admitida em sentido contrário.",
            required_findings=(),
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy="none",
        ),
        FrameworkRule(
            id=f"{prefix}:delay:provider",
            version="1.0.0",
            title="Atraso imputável ao prestador",
            description="Atraso imputável ao prestador, com prazo documentado, pode justificar correção, redução ou rescisão proporcional.",
            required_findings=("delay_by_provider",),
            allowed_outcomes=("claimant", "partial", "inconclusive"),
            calculation_policy="none",
            abstention_conditions=("contradictory_material_evidence",),
        ),
        FrameworkRule(
            id=f"{prefix}:delay:client_dependency",
            version="1.0.0",
            title="Atraso por dependência do cliente",
            description="Atraso causado por dependência não satisfeita da contratante não se imputa ao prestador.",
            required_findings=("client_dependency",),
            allowed_outcomes=("respondent", "partial", "inconclusive"),
            calculation_policy="none",
        ),
        FrameworkRule(
            id=f"{prefix}:payment:proportional",
            version="1.0.0",
            title="Pagamento proporcional",
            description="Valores devidos seguem a fração estabelecida da entrega, em minor units e moeda do contrato.",
            required_findings=("delivery_extent", "contract_price"),
            allowed_outcomes=("partial", "claimant", "respondent", "inconclusive"),
            calculation_policy="result = contract_price_minor_units * established_bps / 10000",
            abstention_conditions=("unsupported_calculation",),
        ),
        FrameworkRule(
            id=f"{prefix}:termination:refund",
            version="1.0.0",
            title="Rescisão e reembolso",
            description="Rescisão documentada pode gerar reembolso do valor pago não coberto por entrega estabelecida.",
            required_findings=("termination", "payments_made"),
            allowed_outcomes=("claimant", "partial", "inconclusive"),
            calculation_policy="refund = payments_made_minor_units - value_of_established_delivery",
        ),
    )
    return Framework(
        id="digital_services_b2b_v1",
        version="1.0.0",
        name="Serviços digitais B2B",
        description=(
            "Framework contratual do procedimento para disputas documentais de "
            "serviços digitais entre empresas: sites, software simples sob "
            "encomenda, design, marketing, conteúdo, audiovisual, consultoria "
            "operacional e automação não crítica."
        ),
        in_scope=(
            "desenvolvimento de sites",
            "software simples sob encomenda",
            "design",
            "marketing",
            "gestão de conteúdo",
            "produção audiovisual",
            "consultoria operacional",
            "automação não crítica",
            "entrega, atraso, pagamento, reembolso, alteração de escopo, aceite, rescisão, correção e pagamento proporcional",
        ),
        exclusions=(
            "dano corporal",
            "saúde",
            "trabalho",
            "família",
            "fraude relevante",
            "atividade criminal",
            "incapacidade",
            "discriminação",
            "assédio",
            "segurança crítica",
            "vazamento de dados",
            "propriedade intelectual complexa",
            "perícia técnica indispensável",
            "lucros cessantes elevados",
            "urgência",
            "direito indisponível",
            "valor acima do limite configurado",
        ),
        principles=(
            "escopo documental prevalece",
            "silêncio não é aceite",
            "entrega parcial autoriza apenas pagamento proporcional lastreado",
            "atraso depende de imputação documentada",
            "o sistema pode se abster; nunca é obrigado a declarar um vencedor",
        ),
        rules=rules,
        case_value_limit_minor_units=5_000_000_00,
        case_value_currency="BRL",
    )


def _consumer_banking() -> Framework:
    """Primeiro setor: disputas bancárias de massa entre consumidor e banco.

    Alto volume, processo lento e mérito pouco subjetivo: cobrança, desconto e
    tarifa se resolvem com contrato, extrato e regra objetiva. O que depende de
    perícia, de juízo de valor aberto (dano moral) ou de procedimento próprio
    (superendividamento) fica fora, e o sistema se abstém.

    As referências legais são parâmetros explícitos para a IA e para quem lê a
    decisão; não substituem a lei nem a jurisprudência vigente.
    """
    prefix = "consumer_banking_v1"
    rules = (
        FrameworkRule(
            id=f"{prefix}:contract:proof",
            version="1.0.0",
            title="Prova da contratação",
            description=(
                "Cobrança, desconto ou débito exige contrato, autorização ou "
                "registro de contratação no material admitido. Cabe à "
                "instituição provar a contratação e, impugnada a assinatura, "
                "a autenticidade (CDC, art. 6º, VIII; STJ, Súmula 297 e Tema "
                "1061). Autenticidade que dependa de perícia leva à abstenção."
            ),
            required_findings=("contract_existence",),
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy="none",
            abstention_conditions=(
                "technical_expertise_required",
                "insufficient_evidence",
            ),
        ),
        FrameworkRule(
            id=f"{prefix}:charge:undue_refund",
            version="1.0.0",
            title="Restituição de cobrança indevida",
            description=(
                "Valor cobrado ou descontado sem lastro contratual ou "
                "regulatório é restituído, item a item, conforme extratos e "
                "faturas admitidos."
            ),
            required_findings=("undue_charges",),
            allowed_outcomes=("claimant", "partial", "respondent", "inconclusive"),
            calculation_policy="refund = soma das cobranças indevidas comprovadas, em minor units",
            abstention_conditions=("unsupported_calculation",),
        ),
        FrameworkRule(
            id=f"{prefix}:charge:double_refund",
            version="1.0.0",
            title="Repetição em dobro",
            description=(
                "Quem pagou quantia indevida tem direito à devolução em dobro, "
                "salvo engano justificável (CDC, art. 42, parágrafo único). "
                "Observa-se a modulação temporal fixada pelo STJ no EAREsp "
                "676.608; sem data de pagamento no registro, aplica-se só a "
                "restituição simples."
            ),
            required_findings=("undue_charges", "payment_dates"),
            allowed_outcomes=("claimant", "partial", "inconclusive"),
            calculation_policy="refund = 2 * valor pago indevidamente no período alcançado pela modulação",
            abstention_conditions=("unsupported_calculation",),
        ),
        FrameworkRule(
            id=f"{prefix}:fees:regulated",
            version="1.0.0",
            title="Tarifas reguladas",
            description=(
                "Só é devida a tarifa prevista na regulamentação do CMN/Bacen "
                "e no contrato, informada ao consumidor; serviço essencial "
                "não é tarifado."
            ),
            required_findings=("fee_basis",),
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy="refund = soma das tarifas sem previsão regulatória ou contratual",
            abstention_conditions=("insufficient_evidence",),
        ),
        FrameworkRule(
            id=f"{prefix}:interest:market_rate",
            version="1.0.0",
            title="Juros remuneratórios",
            description=(
                "Juros acima de 12% ao ano, por si só, não indicam abusividade "
                "(STJ, Súmula 382). A revisão exige abusividade demonstrada "
                "frente à taxa média de mercado divulgada pelo Bacen para a "
                "mesma operação e período (STJ, REsp 1.061.530)."
            ),
            required_findings=("contract_rate", "market_average_rate"),
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy="difference = encargos cobrados - encargos recalculados à taxa média, quando a abusividade for estabelecida",
            abstention_conditions=("insufficient_evidence", "unsupported_calculation"),
        ),
        FrameworkRule(
            id=f"{prefix}:payroll:unrecognized",
            version="1.0.0",
            title="Desconto ou consignado não reconhecido",
            description=(
                "Sem contratação provada, os descontos são restituídos, "
                "abatido o valor comprovadamente creditado ao consumidor, "
                "para que nenhuma parte enriqueça sem causa."
            ),
            required_findings=("contract_existence", "deductions", "amount_credited"),
            allowed_outcomes=("claimant", "partial", "respondent", "inconclusive"),
            calculation_policy="refund = descontos comprovados - valor comprovadamente creditado ao consumidor",
            abstention_conditions=("unsupported_calculation", "technical_expertise_required"),
        ),
        FrameworkRule(
            id=f"{prefix}:fraud:internal_risk",
            version="1.0.0",
            title="Fraude de terceiro em operação bancária",
            description=(
                "A instituição responde objetivamente por fraude de terceiro "
                "no âmbito das operações bancárias (STJ, Súmula 479), quando a "
                "operação contestada e a comunicação ao banco estão "
                "documentadas. Culpa exclusiva do consumidor precisa estar "
                "demonstrada no registro."
            ),
            required_findings=("disputed_transaction", "bank_notice"),
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy="refund = valor das operações contestadas e não atribuídas ao consumidor",
            abstention_conditions=(
                "technical_expertise_required",
                "contradictory_material_evidence",
            ),
        ),
        FrameworkRule(
            id=f"{prefix}:clause:abusive",
            version="1.0.0",
            title="Cláusula abusiva",
            description=(
                "Cláusula que coloque o consumidor em desvantagem exagerada "
                "não prevalece sobre a regra protetiva (CDC, art. 51), mesmo "
                "que esteja no contrato."
            ),
            required_findings=("contract_terms",),
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy="none",
        ),
    )
    return Framework(
        id="consumer_banking_v1",
        version="1.0.0",
        name="Disputas bancárias de consumo",
        description=(
            "Matéria de disputas bancárias de massa entre consumidor e "
            "instituição financeira: cobranças, descontos, tarifas, juros, "
            "consignados e operações não reconhecidas, com prova documental."
        ),
        in_scope=(
            "cobrança ou desconto não reconhecido",
            "tarifas bancárias",
            "juros e encargos de contratos bancários",
            "empréstimo consignado não reconhecido",
            "operações contestadas por fraude de terceiro",
            "restituição simples ou em dobro e cancelamento de cobrança",
        ),
        exclusions=(
            "superendividamento (repactuação da Lei 14.181/2021)",
            "autenticidade que dependa de perícia grafotécnica ou digital",
            "quantificação de dano moral sem parâmetro fixado pelas partes",
            "financiamento imobiliário",
            "ação coletiva",
            "matéria suspensa por tema repetitivo ou IRDR",
            "tutela de urgência",
            "relação sem consumidor",
            "direito indisponível",
            "valor acima do limite configurado",
        ),
        principles=(
            "o consumidor é a parte vulnerável e a prova da contratação cabe à instituição",
            "cada valor reconhecido aparece com fórmula, entradas e documento de origem",
            "dano moral não é arbitrado pela IA; pode entrar no acordo, se as partes quiserem",
            "na dúvida sobre fato, prova ou regra, o sistema se abstém",
        ),
        disclaimer=(
            "Este framework é o conjunto de regras do procedimento Valinor "
            "para a matéria bancária de consumo. As referências legais e "
            "jurisprudenciais são parâmetros explícitos, não substituem a lei "
            "e não dispensam a verificação de sua vigência."
        ),
        rules=rules,
        case_value_limit_minor_units=100_000_00,
        case_value_currency="BRL",
        consumer_relation=True,
    )


RENTAL_EXIT = "residential_rental_exit_v1"


def _rental_exit() -> Framework:
    """Piloto documental entre locador e locatário. Sem liquidação automática."""
    def rule(key, title, description, findings, calculation):
        return FrameworkRule(
            id=f"{RENTAL_EXIT}:{key}",
            version="1.0.0",
            title=title,
            description=description,
            required_findings=findings,
            allowed_outcomes=("claimant", "respondent", "partial", "inconclusive"),
            calculation_policy=calculation,
            abstention_conditions=("insufficient_evidence", "technical_expertise_required"),
        )

    return Framework(
        id=RENTAL_EXIT,
        version="1.0.0",
        name="Encerramento de locação residencial",
        description="Acerto documental entre locador e locatário após a saída do imóvel.",
        in_scope=("vistoria e reparos", "caução em dinheiro", "multa por saída antecipada",
                  "aluguel e encargos finais"),
        exclusions=(
            "despejo, posse, cobrança coercitiva ou tutela urgente",
            "locação comercial, por temporada ou litígio com imobiliária ou garantidora",
            "sinistro de seguro, fiança, dano moral ou questão que exija perícia",
        ),
        principles=(
            "Solução voluntária. A proposta da IA não autoriza retenção, débito ou "
            "pagamento automático. Só há acordo com aceites expressos de ambas as partes.",
            "Identificar locador e locatário pelo contrato, sem presumir quem abriu o caso. "
            "Verificar entrega das chaves e ouvir as duas versões.",
            "Comparar por item os laudos de entrada e saída e as contestações. Separar "
            "desgaste normal e defeito anterior de dano imputável. Orçamento não prova autoria.",
            "Conferir caução em dinheiro, rendimentos e devoluções. Discriminar multa "
            "proporcional, eventuais dispensas e encargos por período, sem duplicidade.",
            "Citar documentos e fórmula de cada valor em centavos. Não inferir imagens "
            "ausentes do texto. Abster-se se faltar prova essencial ou for necessária perícia.",
        ),
        rules=(
            rule(
                "condition", "Vistorias e reparos",
                "Comparar o mesmo item antes e depois, incluindo ressalvas. Excluir "
                "desgaste normal e dano preexistente (Lei 8.245/91, art. 23, III e V). "
                "Não atribuir responsabilidade apenas com laudo unilateral contestado.",
                ("initial_condition", "final_condition", "damage_attribution"),
                "Somar apenas reparos comprovados e atribuíveis, sem melhorias ou duplicatas.",
            ),
            rule(
                "deposit", "Caução em dinheiro",
                "Conferir depósito, limite de três aluguéis e vantagens da poupança "
                "(art. 38, § 2º). Não inventar índices nem presumir rendimento zero.",
                ("deposit_paid", "savings_income", "prior_refunds"),
                "Depósito + rendimentos demonstrados − devoluções − débitos comprovados "
                "ainda não abatidos. Sem base suficiente, não fechar o saldo.",
            ),
            rule(
                "penalty", "Saída antes do prazo",
                "Verificar prazo determinado, cláusula, data de devolução e dispensas. "
                "Considerar transferência pelo empregador para outra localidade com aviso "
                "escrito de pelo menos 30 dias (art. 4º, parágrafo único).",
                ("lease_term", "return_date", "penalty_clause", "exemptions"),
                "Se aplicável, multa integral pactuada × prazo restante / prazo total "
                "na mesma unidade. Não arbitrar multa sem cláusula.",
            ),
            rule(
                "charges", "Acerto de aluguel e encargos",
                "Identificar competência, responsável e comprovantes. Separar despesas "
                "ordinárias de extraordinárias e conferir cláusula de IPTU (arts. 22 e 23).",
                ("billing_period", "charge_allocation", "payments"),
                "Apurar por rubrica e período documentado, deduzir pagamentos e explicitar "
                "a base de qualquer rateio. Não presumir mês de 30 dias.",
            ),
        ),
    )


APPROACH = "approach"
MATTER = "matter"

_REGISTRY: Dict[str, Framework] = {}
_KINDS: Dict[str, str] = {}


def register_framework(framework: Framework, kind: str = MATTER) -> Framework:
    if kind not in {APPROACH, MATTER}:
        raise ValueError(f"tipo de framework desconhecido: {kind}")
    _REGISTRY[framework.id] = framework
    _KINDS[framework.id] = kind
    return framework


# O conteúdo de cada framework é imutável depois de publicado: o hash dele está
# em manifestos travados. `commercial_balanced_v1` nasceu como alternativa de
# matéria e passou a ser a abordagem; o texto e o hash continuam os mesmos.
register_framework(_commercial_balanced(), kind=APPROACH)
register_framework(_digital_services_b2b(), kind=MATTER)
register_framework(_consumer_banking(), kind=MATTER)
register_framework(_rental_exit(), kind=MATTER)

# Primeiro setor da Valinor. Os demais entram como outra matéria.
DEFAULT_FRAMEWORK_ID = "consumer_banking_v1"
DEFAULT_APPROACH_ID = "commercial_balanced_v1"


def get_framework(framework_id: str) -> Framework:
    try:
        return _REGISTRY[framework_id]
    except KeyError as exc:
        raise LookupError(f"framework desconhecido: {framework_id}") from exc


def framework_kind(framework_id: str) -> str:
    get_framework(framework_id)
    return _KINDS[framework_id]


def list_frameworks() -> List[Framework]:
    return [item for _, item in sorted(_REGISTRY.items())]


def resolve_framework(framework_id: Optional[str] = None) -> Framework:
    return get_framework(framework_id or DEFAULT_FRAMEWORK_ID)


def _merge_unique(*groups: Sequence[str]) -> tuple:
    merged: List[str] = []
    for group in groups:
        for item in group:
            if item not in merged:
                merged.append(item)
    return tuple(merged)


def compose_framework(matter: Framework, approach: Framework) -> Framework:
    """Framework efetivo do caso: regras da matéria e da abordagem juntas.

    A identidade (id, versão, escopo e limite de valor) é a da matéria, que é o
    que a decisão declara aplicar. A abordagem entra com seus princípios, suas
    regras e suas exclusões, e fica identificada pelo hash no próprio dict.
    """
    if framework_kind(matter.id) != MATTER:
        raise ValueError(f"{matter.id} não é um framework de matéria")
    if framework_kind(approach.id) != APPROACH:
        raise ValueError(f"{approach.id} não é um framework de abordagem")
    return Framework(
        id=matter.id,
        version=matter.version,
        name=matter.name,
        description=matter.description,
        in_scope=tuple(matter.in_scope),
        exclusions=_merge_unique(matter.exclusions, approach.exclusions),
        rules=tuple(matter.rules) + tuple(approach.rules),
        principles=_merge_unique(approach.principles, matter.principles),
        disclaimer=matter.disclaimer,
        case_value_limit_minor_units=matter.case_value_limit_minor_units,
        case_value_currency=matter.case_value_currency,
        consumer_relation=matter.consumer_relation,
        approach={
            "id": approach.id,
            "name": approach.name,
            "version": approach.version,
            "hash": approach.hash(),
        },
    )


def resolve_case_framework(
    matter_id: Optional[str] = None, approach_id: Optional[str] = None
) -> Framework:
    """Framework a travar num caso novo: sempre matéria + abordagem."""
    matter = resolve_framework(matter_id)
    approach = get_framework(approach_id or DEFAULT_APPROACH_ID)
    return compose_framework(matter, approach)


def framework_from_lock(locked: Optional[Dict]) -> Framework:
    """Reconstrói o framework efetivo a partir do recorte travado no manifesto.

    Recorte com `approach` é composição; sem ela, é um manifesto anterior à
    separação, resolvido só pelo id que fixou.
    """
    locked = locked or {}
    approach = locked.get("approach") or {}
    if approach.get("id"):
        return compose_framework(
            resolve_framework(locked.get("id")), get_framework(approach["id"])
        )
    return resolve_framework(locked.get("id"))
