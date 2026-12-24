"""Necessidades de cada etapa do procedimento.

O seletor não escolhe "o melhor modelo do mundo": escolhe o modelo cujo perfil
combina com o trabalho da etapa. Julgador, revisor e recurso não podem cair na
mesma família.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple


STAGES: Tuple[str, ...] = (
    "extractor",
    "conciliator",
    "organizer",
    "judge",
    "reviewer",
    "appeal",
    "embedding",
)

# Índices da Artificial Analysis, publicados pela OpenRouter, na ordem de
# pertinência à etapa. Só um é usado por etapa e ele vale para todos os
# candidatos: índices diferentes nunca são misturados nem somados.
LEGAL = ("legal_index", "intelligence_index")
READING = ("intelligence_index",)
SCREENING = ("decision_index", "intelligence_index")


@dataclass(frozen=True)
class StageRequirement:
    agent: str
    summary: str
    primary_benchmark: str
    min_context: int
    # Tokens esperados: fixo + fração do material + saída. São estimativas de
    # projeto, usadas para custo e contexto; o realizado fica em llm_executions.
    input_base: int = 2_000
    input_share: float = 1.0
    output_tokens: int = 2_000
    indexes: Tuple[str, ...] = READING
    structured_output: bool = True
    embedding: bool = False
    independent_from: Tuple[str, ...] = ()
    # Etapa sem a qual o procedimento não chega ao fim.
    essential: bool = True
    # Etapas críticas não aceitam modelo em estado "restrito".
    critical: bool = False
    # O modelo vem da configuração do operador, não do otimizador.
    configured: bool = False


STAGE_REQUIREMENTS: Dict[str, StageRequirement] = {
    "extractor": StageRequirement(
        agent="extractor",
        summary=(
            "Leitura de contratos, vistorias e comprovantes: valores, datas e "
            "cláusulas com citação literal. Um dado errado muda a conta."
        ),
        primary_benchmark="extração locatícia (próprio)",
        min_context=64_000,
        output_tokens=6_000,
        critical=True,
    ),
    "conciliator": StageRequirement(
        agent="conciliator",
        summary=(
            "Triagem de convergência: saída estruturada, custo e latência "
            "baixos, sem inventar concessões."
        ),
        primary_benchmark="cenários de conciliação (próprio)",
        min_context=32_000,
        input_share=0.6,
    ),
    "organizer": StageRequirement(
        agent="organizer",
        summary=(
            "Organização do registro admitido: extração fiel, citações por ID "
            "e recusa a inventar fatos."
        ),
        primary_benchmark="cenários de organização (próprio)",
        min_context=64_000,
        output_tokens=3_000,
    ),
    "judge": StageRequirement(
        agent="judge",
        summary=(
            "Conclusão fundamentada em evidência: raciocínio jurídico, contexto "
            "longo, abstenção correta e saída verificável."
        ),
        primary_benchmark="cenários de decisão (próprio)",
        min_context=100_000,
        output_tokens=4_000,
        indexes=LEGAL,
        critical=True,
    ),
    "reviewer": StageRequirement(
        agent="reviewer",
        summary=(
            "Revisão independente da conclusão, em família distinta da do "
            "julgador."
        ),
        primary_benchmark="cenários de revisão (próprio)",
        min_context=100_000,
        indexes=LEGAL,
        independent_from=("judge",),
        critical=True,
    ),
    "appeal": StageRequirement(
        agent="appeal",
        summary=(
            "Recurso e reconstrução: reexame em família distinta da do julgador "
            "e da do revisor."
        ),
        primary_benchmark="cenários de decisão (próprio)",
        min_context=100_000,
        output_tokens=4_000,
        indexes=LEGAL,
        independent_from=("judge", "reviewer"),
        critical=True,
        essential=False,
    ),
    "embedding": StageRequirement(
        agent="embedding",
        summary=(
            "Indexação do material. Os vetores nascem no envio do documento, "
            "antes da trava; por isso vale sempre o modelo configurado."
        ),
        primary_benchmark="recuperação (sem benchmark próprio)",
        min_context=0,
        output_tokens=0,
        structured_output=False,
        embedding=True,
        essential=False,
        configured=True,
    ),
}


def requirement_list() -> List[StageRequirement]:
    return [STAGE_REQUIREMENTS[name] for name in STAGES]


@dataclass(frozen=True)
class Task:
    """Tarefa da taxonomia e quem a executa hoje. Categoria não é chamada."""

    name: str
    performed_by: str
    kind: str  # "ia", "deterministico" ou "nao_implementado"


TASKS: Tuple[Task, ...] = (
    Task("Classificação documental", "checklist locatício", "deterministico"),
    Task("Extração de dados estruturados", "extractor", "ia"),
    Task("Leitura e interpretação de contratos", "extractor", "ia"),
    Task("Extração de cláusulas contratuais", "extractor", "ia"),
    Task("Reconhecimento de documentos digitalizados", "OCR Tesseract", "deterministico"),
    Task("Interpretação de fotografias e imagens", "só legenda e texto lido por OCR", "nao_implementado"),
    Task("Comparação de vistorias", "extractor", "ia"),
    Task("Extração de datas, valores e encargos", "extractor", "ia"),
    Task("Identificação de contradições", "extractor e organizer", "ia"),
    Task("Recuperação de evidências", "embedding, com busca lexical de reserva", "ia"),
    Task("Organização de fatos", "organizer", "ia"),
    Task("Interpretação normativa", "judge, sobre regras versionadas", "ia"),
    Task("Atribuição de responsabilidade", "extractor e judge", "ia"),
    Task("Identificação de insuficiência probatória", "extractor, judge e verificador", "ia"),
    Task("Conciliação", "conciliator", "ia"),
    Task("Negociação", "conciliator, em rodadas", "ia"),
    Task("Formulação de propostas", "memória locatícia", "deterministico"),
    Task("Elaboração de sugestões fundamentadas", "judge", "ia"),
    Task("Revisão independente", "reviewer", "ia"),
    Task("Análise de recursos", "appeal", "ia"),
    Task("Auditoria de referências documentais", "verificador de citações", "deterministico"),
    Task("Geração de documentos finais", "relatórios PDF e Word", "deterministico"),
    Task("Embeddings e recuperação semântica", "embedding", "ia"),
)
