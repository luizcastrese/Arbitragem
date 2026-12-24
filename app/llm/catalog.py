"""Catálogo OpenRouter: modelos, preços, limites e índices de benchmark.

Sem chave ou sem rede, usa um snapshot local. Com `OPENROUTER_API_KEY`,
consulta `/models` e `/benchmarks` e sobrepõe os índices oficiais.

Estar no catálogo não autoriza o uso: quem libera um modelo é a política de
homologação (`app.llm.policy`). Dado ausente fica `None`, nunca estimado.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.core.canonical import canonical_hash
from app.llm.models import model_vendor, normalize_openrouter_model

# Índices da Artificial Analysis que a OpenRouter publica e a seleção usa. O
# índice de programação foi aposentado pela fonte e não entra na escolha.
INDEXES = ("intelligence_index", "legal_index", "decision_index", "multilingual_index")
ATTRIBUTION = "Índices de Artificial Analysis (artificialanalysis.ai), via OpenRouter."

# Snapshot de contingência. As notas `intelligence`/`coding` abaixo vieram com o
# projeto sem fonte, data ou versão registradas: servem só de ordem fraca quando
# não há catálogo ao vivo e nunca são misturadas com índices oficiais. Preço de
# saída, modalidades e retenção não constavam e ficam indisponíveis.
SNAPSHOT_MODELS: List[Dict[str, Any]] = [
    {
        "id": "anthropic/claude-sonnet-4",
        "intelligence": 72.0,
        "coding": 61.0,
        "prompt_price": 3.0,
        "context_length": 200_000,
        "embedding": False,
        "structured": True,
    },
    {
        "id": "openai/gpt-4.1",
        "intelligence": 68.0,
        "coding": 60.0,
        "prompt_price": 2.0,
        "context_length": 1_000_000,
        "embedding": False,
        "structured": True,
    },
    {
        "id": "google/gemini-2.5-pro",
        "intelligence": 70.0,
        "coding": 63.0,
        "prompt_price": 1.25,
        "context_length": 1_000_000,
        "embedding": False,
        "structured": True,
    },
    {
        "id": "google/gemini-2.5-flash",
        "intelligence": 58.0,
        "coding": 52.0,
        "prompt_price": 0.15,
        "context_length": 1_000_000,
        "embedding": False,
        "structured": True,
    },
    {
        "id": "openai/gpt-4.1-mini",
        "intelligence": 55.0,
        "coding": 50.0,
        "prompt_price": 0.4,
        "context_length": 1_000_000,
        "embedding": False,
        "structured": True,
    },
    {
        "id": "deepseek/deepseek-chat-v3.1",
        "intelligence": 64.0,
        "coding": 66.0,
        "prompt_price": 0.27,
        "context_length": 128_000,
        "embedding": False,
        "structured": True,
    },
    {
        "id": "qwen/qwen3-235b-a22b",
        "intelligence": 62.0,
        "coding": 64.0,
        "prompt_price": 0.22,
        "context_length": 128_000,
        "embedding": False,
        "structured": True,
    },
    {
        "id": "meta-llama/llama-3.3-70b-instruct",
        "intelligence": 50.0,
        "coding": 48.0,
        "prompt_price": 0.12,
        "context_length": 128_000,
        "embedding": False,
        "structured": True,
    },
    {
        "id": "mistralai/mistral-large-2411",
        "intelligence": 56.0,
        "coding": 54.0,
        "prompt_price": 2.0,
        "context_length": 128_000,
        "embedding": False,
        "structured": True,
    },
    {
        "id": "openai/text-embedding-3-small",
        "intelligence": 0.0,
        "coding": 0.0,
        "prompt_price": 0.02,
        "context_length": 8_191,
        "embedding": True,
        "structured": False,
    },
    {
        "id": "openai/text-embedding-3-large",
        "intelligence": 0.0,
        "coding": 0.0,
        "prompt_price": 0.13,
        "context_length": 8_191,
        "embedding": True,
        "structured": False,
    },
]


@dataclass(frozen=True)
class CatalogModel:
    id: str
    vendor: str  # desenvolvedor; o provedor de inferência só se conhece na execução
    intelligence: Optional[float] = None
    coding: Optional[float] = None
    prompt_price: Optional[float] = None  # USD por milhão de tokens
    context_length: int = 0
    embedding: bool = False
    structured: bool = True
    source: str = "snapshot"
    name: Optional[str] = None
    canonical_slug: Optional[str] = None
    completion_price: Optional[float] = None
    image_price: Optional[float] = None  # USD por imagem
    request_price: Optional[float] = None  # USD por chamada
    max_output: Optional[int] = None
    input_modalities: tuple = ()
    tools: Optional[bool] = None
    created: Optional[int] = None
    expires: Optional[str] = None
    # Só índices oficiais ao vivo. `intelligence` acima pode vir do snapshot.
    indexes: Dict[str, float] = field(default_factory=dict)

    def as_public(self) -> Dict[str, Any]:
        return {**asdict(self), "input_modalities": list(self.input_modalities)}

    @classmethod
    def from_public(cls, raw: Dict[str, Any]) -> "CatalogModel":
        known = {key: raw[key] for key in cls.__dataclass_fields__ if key in raw}
        known["input_modalities"] = tuple(known.get("input_modalities") or ())
        return cls(**known)


@dataclass
class ModelCatalog:
    models: List[CatalogModel] = field(default_factory=list)
    source: str = "snapshot"
    fetched: bool = False
    fetched_at: Optional[str] = None
    # Data e versão dos índices, como a fonte as declara.
    benchmarks_meta: Dict[str, Any] = field(default_factory=dict)
    stale: bool = False

    def by_id(self, model_id: str) -> Optional[CatalogModel]:
        slug = normalize_openrouter_model(model_id)
        for item in self.models:
            if item.id == slug or item.id == model_id:
                return item
        for item in self.models:
            if item.canonical_slug and item.canonical_slug == slug:
                return item
        return None

    def as_payload(self) -> Dict[str, Any]:
        return {
            "source": self.source,
            "benchmarks_meta": self.benchmarks_meta,
            "models": [item.as_public() for item in sorted(self.models, key=lambda m: m.id)],
        }

    @property
    def sha256(self) -> str:
        """Identidade do conteúdo; a data da consulta fica fora."""
        return canonical_hash(self.as_payload())

    @classmethod
    def from_payload(cls, payload: Dict[str, Any], fetched_at: Optional[str] = None) -> "ModelCatalog":
        return cls(
            models=[CatalogModel.from_public(item) for item in payload["models"]],
            source=payload["source"],
            fetched=payload["source"] != "snapshot",
            fetched_at=fetched_at,
            benchmarks_meta=payload.get("benchmarks_meta") or {},
        )

    def chat_models(self) -> List[CatalogModel]:
        return [item for item in self.models if not item.embedding]

    def embedding_models(self) -> List[CatalogModel]:
        return [item for item in self.models if item.embedding]


def snapshot_catalog() -> ModelCatalog:
    models = []
    for raw in SNAPSHOT_MODELS:
        slug = normalize_openrouter_model(raw["id"])
        models.append(
            CatalogModel(
                id=slug,
                vendor=model_vendor(slug),
                intelligence=raw.get("intelligence"),
                coding=raw.get("coding"),
                prompt_price=raw.get("prompt_price"),
                context_length=int(raw.get("context_length") or 0),
                embedding=bool(raw.get("embedding")),
                structured=bool(raw.get("structured", True)),
                source="snapshot",
            )
        )
    return ModelCatalog(models=models, source="snapshot", fetched=False)


def _parse_price(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        amount = float(value)
    except (TypeError, ValueError):
        return None
    # "-1" marca roteadores sem preço próprio: preço desconhecido, não grátis.
    if amount < 0:
        return None
    # A OpenRouter publica USD por token; o catálogo guarda USD por milhão.
    return round(amount * 1_000_000, 6)


def _raw_price(value: Any) -> Optional[float]:
    amount = _as_float(value)
    return amount if amount is not None and amount >= 0 else None


def _aa_indexes(row: Dict[str, Any]) -> Dict[str, float]:
    return {name: score for name in INDEXES if (score := _as_float(row.get(name))) is not None}


def _from_openrouter_model(raw: Dict[str, Any]) -> Optional[CatalogModel]:
    model_id = raw.get("id") or raw.get("canonical_slug")
    if not model_id:
        return None
    slug = normalize_openrouter_model(str(model_id))
    architecture = raw.get("architecture") or {}
    outputs = architecture.get("output_modalities") or architecture.get("modality") or []
    if isinstance(outputs, str):
        outputs = [outputs]
    embedding = "embeddings" in outputs or "embedding" in slug
    params = raw.get("supported_parameters") or []
    structured = (not embedding) and (
        not params
        or "response_format" in params
        or "structured_outputs" in params
        or "json" in params
    )
    benchmarks = raw.get("benchmarks") or {}
    aa = benchmarks.get("artificial_analysis") or {}
    pricing = raw.get("pricing") or {}
    provider = raw.get("top_provider") or {}
    return CatalogModel(
        id=slug,
        vendor=model_vendor(slug),
        intelligence=_as_float(aa.get("intelligence_index")),
        coding=_as_float(aa.get("coding_index")),
        prompt_price=_parse_price(pricing.get("prompt")),
        context_length=int(raw.get("context_length") or 0),
        embedding=embedding,
        structured=structured,
        source="openrouter",
        name=raw.get("name"),
        canonical_slug=raw.get("canonical_slug"),
        completion_price=_parse_price(pricing.get("completion")),
        image_price=_raw_price(pricing.get("image")),
        request_price=_raw_price(pricing.get("request")),
        max_output=provider.get("max_completion_tokens"),
        input_modalities=tuple(architecture.get("input_modalities") or ()),
        tools=("tools" in params) if params else None,
        created=raw.get("created"),
        expires=raw.get("expiration_date"),
        indexes=_aa_indexes(aa),
    )


def _as_float(value: Any) -> Optional[float]:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _merge_benchmark_row(catalog: ModelCatalog, row: Dict[str, Any]) -> None:
    slug = row.get("model_permaslug") or row.get("id") or row.get("model")
    if not slug:
        return
    slug = normalize_openrouter_model(str(slug))
    intelligence = _as_float(row.get("intelligence_index"))
    coding = _as_float(row.get("coding_index"))
    existing = catalog.by_id(slug)
    if existing is None:
        # Nota de um modelo que a listagem não oferece: não há o que chamar.
        return
    catalog.models = [
        replace(
            item,
            intelligence=intelligence if intelligence is not None else item.intelligence,
            coding=coding if coding is not None else item.coding,
            indexes={**item.indexes, **_aa_indexes(row)},
            source="openrouter",
        )
        if item.id == existing.id
        else item
        for item in catalog.models
    ]


def _http_get_json(url: str, api_key: str, timeout: float) -> Dict[str, Any]:
    import httpx

    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    response = httpx.get(url, headers=headers, timeout=timeout)
    response.raise_for_status()
    payload = response.json()
    return payload if isinstance(payload, dict) else {"data": payload}


def fetch_live_catalog(timeout: float = 8.0) -> ModelCatalog:
    from app.core.config import get_settings

    settings = get_settings()
    base = settings.openrouter_base_url.rstrip("/")
    catalog = snapshot_catalog()
    try:
        models_payload = _http_get_json(
            # Lista inteira: um corte por ranking faria um modelo homologado
            # parecer descontinuado. Sem o parâmetro, embeddings ficam de fora.
            f"{base}/models?output_modalities=all",
            settings.openrouter_api_key,
            timeout,
        )
    except Exception:
        return catalog

    live: List[CatalogModel] = []
    for raw in models_payload.get("data") or []:
        if not isinstance(raw, dict):
            continue
        parsed = _from_openrouter_model(raw)
        if parsed is not None:
            live.append(parsed)
    if live:
        by_id = {item.id: item for item in catalog.models}
        for item in live:
            previous = by_id.get(item.id)
            if previous is None:
                by_id[item.id] = item
                continue
            # A listagem ao vivo frequentemente omite o índice. Não apague
            # a nota que o snapshot já tinha.
            by_id[item.id] = replace(
                item,
                intelligence=(
                    item.intelligence
                    if item.intelligence is not None
                    else previous.intelligence
                ),
                coding=item.coding if item.coding is not None else previous.coding,
                prompt_price=(
                    item.prompt_price
                    if item.prompt_price is not None
                    else previous.prompt_price
                ),
                context_length=item.context_length or previous.context_length,
                embedding=item.embedding or previous.embedding,
            )
        catalog = ModelCatalog(
            models=list(by_id.values()),
            source="openrouter",
            fetched=True,
            fetched_at=datetime.now(timezone.utc).isoformat(),
            benchmarks_meta={"attribution": ATTRIBUTION},
        )

    if not settings.openrouter_api_key:
        return catalog
    try:
        bench_payload = _http_get_json(
            f"{base}/benchmarks?source=artificial-analysis",
            settings.openrouter_api_key,
            timeout,
        )
        for row in bench_payload.get("data") or bench_payload.get("items") or []:
            if isinstance(row, dict):
                _merge_benchmark_row(catalog, row)
        meta = bench_payload.get("meta")
        if isinstance(meta, dict):
            catalog.benchmarks_meta.update(
                {key: meta[key] for key in ("as_of", "version", "citation", "source_url") if meta.get(key)}
            )
    except Exception:
        return catalog
    return catalog


def load_catalog() -> ModelCatalog:
    """Catálogo vigente: memória, banco, consulta ao vivo e, por fim, snapshot."""
    from app.core.config import get_settings

    if not get_settings().openrouter_enabled:
        return snapshot_catalog()
    from app.llm.store import current_catalog

    return current_catalog()
