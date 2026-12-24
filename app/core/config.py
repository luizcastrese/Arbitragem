import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import ClassVar, Dict, List, Optional, Tuple
from urllib.parse import urlparse

from dotenv import load_dotenv

from app.core.client_ip import parse_trusted_proxies
from app.core.encryption import load_key as load_document_encryption_key
from app.llm.models import (
    DEFAULT_OPENROUTER_MODELS,
    families_are_independent,
    normalize_openrouter_model,
)


load_dotenv()


def _split_csv(value: str) -> List[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _env_flag(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_or(name: str, fallback: str) -> str:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return fallback
    return raw.strip()


def normalize_database_url(url: str) -> str:
    """Aceita URLs de PaaS (`postgres://`) e força o dialect psycopg3.

    ``fly mpg attach`` grava ``DATABASE_URL`` no formato libpq
    (``postgres://...``). O SQLAlchemy 2 recusa o scheme ``postgres``, e esta
    aplicação instala só ``psycopg`` (não psycopg2), então o URL precisa ser
    ``postgresql+psycopg://``. URLs já no dialect correto não mudam.
    """
    value = (url or "").strip()
    if not value:
        return value
    if value.startswith("postgres://"):
        value = "postgresql://" + value[len("postgres://") :]
    if value.startswith("postgresql://"):
        value = "postgresql+psycopg://" + value[len("postgresql://") :]
    return value


def database_connect_args(url: str) -> dict:
    """Argumentos de conexão compatíveis com o backend.

    Fly Managed Postgres anexa a URL *pooled* (PgBouncer). O psycopg3 usa
    prepared statements por padrão, o que quebra pooling em modo transação.
    ``prepare_threshold=None`` desliga isso sem afetar uma conexão direta.
    """
    if url.startswith("sqlite"):
        return {"check_same_thread": False}
    if url.startswith("postgresql"):
        return {"prepare_threshold": None}
    return {}


@dataclass(frozen=True)
class Settings:
    database_url: str
    openai_api_key: str
    openai_model: str
    default_llm_model: str
    embedding_model: str
    platform_signing_secret: str
    platform_ed25519_private_key: str
    platform_ed25519_retired_public_keys: List[str]
    contest_window_days: int
    acceptance_reflection_hours: int
    app_env: str
    cors_origins: List[str]
    max_upload_bytes: int
    auth_required: bool
    email_verification_required: bool
    email_verification_ttl_hours: int
    password_reset_ttl_minutes: int
    login_max_attempts: int
    login_lockout_seconds: int
    rate_limit_enabled: bool
    rate_limit_max_requests: int
    rate_limit_window_seconds: int
    auth_rate_limit_max_requests: int
    auth_rate_limit_window_seconds: int
    rate_limit_max_keys: int
    # "memory" (padrão, uma réplica) ou "redis" (limite compartilhado entre
    # réplicas, exige REDIS_URL e o pacote `redis`).
    rate_limit_backend: str
    redis_url: str
    trusted_proxy_ips: List[str]
    document_retention_days: int
    privacy_contact_email: str
    data_controller_name: str
    public_base_url: str
    smtp_host: str
    smtp_port: int
    smtp_username: str
    smtp_password: str
    smtp_from: str
    smtp_use_tls: bool
    download_url_ttl_seconds: int
    nostr_private_key_hex: str
    nostr_relays: List[str]
    llm_default_provider: str
    openrouter_api_key: str
    openrouter_base_url: str
    llm_request_timeout_seconds: float
    llm_max_retries: int
    llm_allowed_providers: List[str]
    llm_allowed_models: List[str]
    conciliator_provider: str
    conciliator_model: str
    organizer_provider: str
    organizer_model: str
    judge_provider: str
    judge_model: str
    reviewer_provider: str
    reviewer_model: str
    appeal_provider: str
    appeal_model: str
    embedding_provider: str
    extractor_provider: str
    extractor_model: str
    selector_provider: str
    selector_model: str
    steward_provider: str
    steward_model: str
    model_selector_enabled: bool
    llm_data_collection: str
    llm_zdr_only: bool
    decision_stability_enabled: bool
    decision_stability_runs: int
    decision_stability_threshold: float
    framework_id: str
    approach_framework_id: str
    max_appeals_per_attestation: int
    case_value_limit_minor_units: int
    llm_fallback_provider: str
    llm_fallback_model: str
    expose_api_docs: bool
    stripe_secret_key: str = ""
    stripe_webhook_secret: str = ""
    platform_fee_bps: int = 1000
    public_app_url: str = "http://localhost:5173"
    # Quem recebe o aviso de novo lead do piloto. Vazio, vale o e-mail de
    # privacidade; sem nenhum dos dois o lead só é gravado.
    lead_notification_email: str = ""
    # Contas com acesso ao painel de operação (/ui/admin). Lista de e-mails; a
    # conta precisa existir e, em produção, ter o e-mail confirmado.
    admin_emails: List[str] = field(default_factory=list)
    # Destino dos alertas operacionais (etapa que falhou, verificação reprovada).
    # Vazio: valem os e-mails de admin.
    ops_alert_email: str = ""
    # Avisos por e-mail dos atos e prazos do procedimento. Desligar só faz
    # sentido em desenvolvimento: sem eles a parte não sabe que é a sua vez.
    notifications_enabled: bool = True
    # Intervalo (s) do despacho da fila de e-mails; 0 desliga o despachante.
    notification_dispatch_interval_seconds: int = 30
    # Intervalo (s) da varredura de lembretes por prazo; 0 desliga.
    reminder_scan_interval_seconds: int = 900
    # Intervalo (s) em que o processo confere se o catálogo venceu; 0 desliga.
    llm_catalog_check_interval_seconds: int = 3600
    # Horas sem resposta ao material apresentado antes do lembrete à parte.
    reminder_stalled_hours: int = 72
    # Dias que a fila guarda e-mails já enviados antes do expurgo.
    outbox_retention_days: int = 90

    @property
    def lead_recipient(self) -> str:
        return self.lead_notification_email or self.privacy_contact_email

    @property
    def ops_recipients(self) -> List[str]:
        if self.ops_alert_email:
            return [self.ops_alert_email]
        return list(self.admin_emails)

    def is_admin_email(self, email: str) -> bool:
        return (email or "").strip().lower() in {
            item.lower() for item in self.admin_emails
        }

    @property
    def payments_enabled(self) -> bool:
        """Pagamento opcional da decisão: só liga com chave e segredo de webhook.
        Sem eles a plataforma funciona como antes, sem qualquer fluxo de valores."""
        return bool(self.stripe_secret_key and self.stripe_webhook_secret)

    @property
    def openai_enabled(self) -> bool:
        return bool(
            self.openai_api_key
            and self.openai_api_key != "your_key_here"
        )

    @property
    def openrouter_enabled(self) -> bool:
        return bool(self.openrouter_api_key)

    def provider_configured(self, name: str) -> bool:
        if name == "fake":
            return True
        if name == "openai":
            return self.openai_enabled
        if name == "openrouter":
            return self.openrouter_enabled
        return False

    @property
    def llm_enabled(self) -> bool:
        return any(
            self.provider_configured(provider)
            for provider in {
                self.llm_default_provider,
                self.conciliator_provider,
                self.organizer_provider,
                self.judge_provider,
                self.reviewer_provider,
                self.appeal_provider,
                self.extractor_provider,
                self.selector_provider,
                self.steward_provider,
            }
        )

    @property
    def embeddings_enabled(self) -> bool:
        return self.provider_configured(self.embedding_provider)

    @property
    def allow_role_tokens(self) -> bool:
        """Tokens por papel são um atalho de operação local. Em produção o
        acesso deve depender exclusivamente de conta autenticada."""
        return not self.is_production

    @property
    def trusted_proxy_networks(self):
        """Redes cujo `X-Forwarded-For` é considerado confiável."""
        return parse_trusted_proxies(self.trusted_proxy_ips)

    @property
    def proxy_awareness_missing(self) -> bool:
        """Rate limit ligado sem proxies declarados: se houver um balanceador
        na frente, todas as requisições compartilham a mesma chave."""
        return self.rate_limit_enabled and not self.trusted_proxy_ips

    @property
    def privacy_contacts_declared(self) -> bool:
        """Sem controlador e canal de contato declarados, a política publicada
        não atende ao art. 9º da LGPD: o titular não sabe a quem recorrer."""
        return bool(self.privacy_contact_email and self.data_controller_name)

    @property
    def email_enabled(self) -> bool:
        return bool(self.smtp_host and self.smtp_from)

    @property
    def using_development_signing_secret(self) -> bool:
        return self.platform_signing_secret == "development-only-secret-change-me"

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def attestation_enabled(self) -> bool:
        return bool(self.platform_ed25519_private_key)

    @property
    def nostr_anchor_enabled(self) -> bool:
        return bool(self.nostr_private_key_hex and self.nostr_relays)

    @property
    def model_independence_satisfied(self) -> bool:
        if (self.judge_provider, self.judge_model) == (
            self.reviewer_provider,
            self.reviewer_model,
        ):
            return False
        if self.judge_provider == "openrouter" and self.reviewer_provider == "openrouter":
            return families_are_independent(self.judge_model, self.reviewer_model)
        return True

    @property
    def demo_non_decisional(self) -> bool:
        """Sem independência julgador/revisor a instância não emite attestation
        de mérito. Em produção com LLM ligado isso nem chega a subir."""
        return not self.model_independence_satisfied

    @property
    def llm_explicit_fallback(self) -> Optional[Dict[str, str]]:
        if not self.llm_fallback_provider or not self.llm_fallback_model:
            return None
        return {
            "provider": self.llm_fallback_provider,
            "model": self.llm_fallback_model,
            "reason": "configured_fallback",
        }

    AGENTS: ClassVar[Tuple[str, ...]] = (
        "extractor", "conciliator", "organizer", "judge", "reviewer",
        "appeal", "embedding", "steward", "selector",
    )

    def agent_pair(self, agent: str) -> Tuple[str, str]:
        """Provedor e modelo configurados. Fonte única para execução, registro
        e manifesto: um agente fora daqui usa o padrão geral."""
        if agent not in self.AGENTS:
            return self.llm_default_provider, self.default_llm_model
        return getattr(self, f"{agent}_provider"), getattr(self, f"{agent}_model")

    @property
    def llm_privacy(self) -> Dict[str, object]:
        """Preferências de privacidade enviadas em toda chamada à OpenRouter."""
        return {"data_collection": self.llm_data_collection, "zdr": self.llm_zdr_only}

    def agent_model_policy(self) -> Dict[str, object]:
        return {
            "extractor": {
                "provider": self.extractor_provider,
                "model": self.extractor_model,
            },
            "privacy": self.llm_privacy,
            "default_provider": self.llm_default_provider,
            "conciliator": {
                "provider": self.conciliator_provider,
                "model": self.conciliator_model,
            },
            "organizer": {
                "provider": self.organizer_provider,
                "model": self.organizer_model,
            },
            "judge": {
                "provider": self.judge_provider,
                "model": self.judge_model,
            },
            "reviewer": {
                "provider": self.reviewer_provider,
                "model": self.reviewer_model,
            },
            "appeal": {
                "provider": self.appeal_provider,
                "model": self.appeal_model,
            },
            "embedding": {
                "provider": self.embedding_provider,
                "model": self.embedding_model,
            },
            "steward": {
                "provider": self.steward_provider,
                "model": self.steward_model,
            },
            "selector": {
                "provider": self.selector_provider,
                "model": self.selector_model,
                "enabled": self.model_selector_enabled,
            },
            "fallback": self.llm_explicit_fallback,
            "openai_enabled_at_lock": self.llm_enabled,
            "openrouter_enabled_at_lock": self.openrouter_enabled,
            "model_independence_satisfied": self.model_independence_satisfied,
            "demo_non_decisional": self.demo_non_decisional,
            "user_configurable_private_instructions": False,
            "stability": {
                "enabled": self.decision_stability_enabled,
                "runs": self.decision_stability_runs,
                "threshold": self.decision_stability_threshold,
            },
            "appeal_policy": {
                "max_appeals_per_attestation": self.max_appeals_per_attestation,
                "automatic": True,
            },
        }


def _validate_frameworks(settings: Settings) -> None:
    """FRAMEWORK_ID é a matéria e APPROACH_FRAMEWORK_ID a abordagem; trocados,
    toda trava de manifesto falharia, então o boot recusa antes."""
    from app.domain.frameworks import APPROACH, MATTER, framework_kind

    for env, value, expected in (
        ("FRAMEWORK_ID", settings.framework_id, MATTER),
        ("APPROACH_FRAMEWORK_ID", settings.approach_framework_id, APPROACH),
    ):
        try:
            kind = framework_kind(value)
        except LookupError as exc:
            raise RuntimeError(f"{env}={value} não é um framework conhecido.") from exc
        if kind != expected:
            label = "de matéria" if expected == MATTER else "de abordagem"
            raise RuntimeError(f"{env}={value} precisa ser um framework {label}.")


def validate_runtime_policy(settings: Settings) -> None:
    """Em produção, julgador e revisor iguais com LLM ligado derrubam o boot."""
    try:
        settings.trusted_proxy_networks
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc

    _validate_frameworks(settings)

    if settings.is_production and (
        settings.using_development_signing_secret
        or len(settings.platform_signing_secret) < 32
    ):
        raise RuntimeError(
            "PLATFORM_SIGNING_SECRET em produção precisa ser um valor exclusivo "
            "com pelo menos 32 caracteres. O segredo de desenvolvimento e "
            "valores curtos são recusados."
        )

    if settings.is_production and not settings.privacy_contacts_declared:
        raise RuntimeError(
            "DATA_CONTROLLER_NAME e PRIVACY_CONTACT_EMAIL são obrigatórios em "
            "produção: a política de privacidade publicada precisa dizer quem "
            "é o controlador dos dados e por qual canal o titular exerce seus "
            "direitos (art. 9º e 18 da LGPD)."
        )

    if settings.rate_limit_backend not in {"memory", "redis"}:
        raise RuntimeError(
            "RATE_LIMIT_BACKEND deve ser 'memory' ou 'redis', não "
            f"{settings.rate_limit_backend!r}."
        )
    if settings.rate_limit_backend == "redis" and not settings.redis_url:
        raise RuntimeError(
            "RATE_LIMIT_BACKEND=redis exige REDIS_URL (por exemplo "
            "redis://usuario:senha@host:6379/0)."
        )

    if settings.is_production and not settings.email_enabled:
        raise RuntimeError(
            "SMTP_HOST e SMTP_FROM são obrigatórios em produção: a confirmação "
            "de e-mail é obrigatória e o token não é exposto pela API."
        )

    if settings.is_production:
        public_url = urlparse(settings.public_base_url)
        if (
            public_url.scheme != "https"
            or not public_url.netloc
            or public_url.hostname in {"localhost", "127.0.0.1", "::1"}
        ):
            raise RuntimeError(
                "PUBLIC_BASE_URL deve ser uma URL pública HTTPS válida em produção."
            )
        invalid_origins = [
            origin
            for origin in settings.cors_origins
            if origin == "*"
            or urlparse(origin).scheme != "https"
            or not urlparse(origin).netloc
        ]
        if invalid_origins:
            raise RuntimeError(
                "CORS_ORIGINS deve conter somente origens HTTPS explícitas em "
                f"produção; inválidas: {', '.join(invalid_origins)}"
            )
        if not settings.database_url.startswith(("postgresql://", "postgresql+")):
            raise RuntimeError(
                "DATABASE_URL deve apontar para PostgreSQL em produção; SQLite "
                "é reservado ao desenvolvimento local."
            )
        if "change-this-password" in settings.database_url:
            raise RuntimeError(
                "DATABASE_URL ainda contém a senha padrão change-this-password."
            )

    if (
        settings.is_production
        and settings.llm_enabled
        and not settings.model_independence_satisfied
    ):
        raise RuntimeError(
            "Em produção o julgador e o revisor devem usar modelos de "
            "famílias distintas via OpenRouter (por exemplo Anthropic no "
            "julgador e OpenAI no revisor). Configure JUDGE_MODEL e "
            "REVIEWER_MODEL com slugs `fornecedor/modelo` de laboratórios "
            "diferentes, ou a instância entra em modo de demonstração "
            "não decisório apenas fora de produção."
        )


@lru_cache
def get_settings() -> Settings:
    app_env = os.getenv("APP_ENV", "development").strip().lower()

    signing_secret = os.getenv("PLATFORM_SIGNING_SECRET", "").strip()
    if not signing_secret or signing_secret == "replace-with-a-long-random-secret":
        if app_env == "production":
            raise RuntimeError(
                "PLATFORM_SIGNING_SECRET é obrigatório em produção: toda a "
                "garantia de assinatura do manifesto depende desse segredo. "
                "Gere um valor longo e aleatório antes de subir o serviço."
            )
        signing_secret = "development-only-secret-change-me"

    is_production = app_env == "production"

    if is_production:
        try:
            document_key = load_document_encryption_key()
        except ValueError as exc:
            raise RuntimeError(str(exc)) from exc
        if document_key is None:
            raise RuntimeError(
                "DOCUMENT_ENCRYPTION_KEY é obrigatório em produção: sem ele os "
                "documentos são gravados sem criptografia. Gere uma chave com "
                "`python -m app.core.encryption` antes de subir o serviço."
            )

    auth_required = True if is_production else _env_flag("AUTH_REQUIRED", True)
    rate_limit_enabled = _env_flag("RATE_LIMIT_ENABLED", is_production)
    email_verification_required = (
        True if is_production else _env_flag("EMAIL_VERIFICATION_REQUIRED", False)
    )

    default_provider = _env_or("LLM_DEFAULT_PROVIDER", "openrouter")
    shared_model = os.getenv("OPENROUTER_MODEL") or os.getenv("OPENAI_MODEL") or ""
    shared_model = shared_model.strip()
    if default_provider == "openrouter":
        default_model = normalize_openrouter_model(
            shared_model or DEFAULT_OPENROUTER_MODELS["default"]
        )
    else:
        default_model = shared_model or "gpt-4.1-mini"
    allowed_providers = _split_csv(
        os.getenv("LLM_ALLOWED_PROVIDERS", "openrouter,openai,fake")
    )
    allowed_models = _split_csv(os.getenv("LLM_ALLOWED_MODELS", ""))

    def _agent_provider(name: str) -> str:
        return _env_or(name, default_provider)

    def _agent_model(name: str, agent: str) -> str:
        explicit = os.getenv(name)
        if explicit and explicit.strip():
            model = explicit.strip()
        elif default_provider == "openrouter":
            model = DEFAULT_OPENROUTER_MODELS[agent]
        else:
            model = default_model
        provider = _agent_provider(name.replace("_MODEL", "_PROVIDER"))
        if provider == "openrouter":
            return normalize_openrouter_model(model)
        return model

    def _embedding_model() -> str:
        explicit = (
            os.getenv("EMBEDDING_MODEL") or os.getenv("OPENAI_EMBEDDING_MODEL") or ""
        ).strip()
        provider = _agent_provider("EMBEDDING_PROVIDER")
        if explicit:
            if provider == "openrouter":
                return normalize_openrouter_model(explicit)
            return explicit
        if provider == "openrouter":
            return DEFAULT_OPENROUTER_MODELS["embedding"]
        return "text-embedding-3-small"

    settings = Settings(
        database_url=normalize_database_url(
            os.getenv("DATABASE_URL", "sqlite:///./data/arbitragem.db")
        ),
        openai_api_key=os.getenv("OPENAI_API_KEY", ""),
        openai_model=default_model,
        default_llm_model=default_model,
        embedding_model=_embedding_model(),
        platform_signing_secret=signing_secret,
        platform_ed25519_private_key=os.getenv(
            "PLATFORM_ED25519_PRIVATE_KEY", ""
        ).strip(),
        platform_ed25519_retired_public_keys=_split_csv(
            os.getenv("PLATFORM_ED25519_RETIRED_PUBLIC_KEYS", "")
        ),
        contest_window_days=int(os.getenv("CONTEST_WINDOW_DAYS", "7")),
        acceptance_reflection_hours=int(os.getenv("ACCEPTANCE_REFLECTION_HOURS", "24")),
        app_env=app_env,
        cors_origins=_split_csv(
            os.getenv(
                "CORS_ORIGINS",
                "http://localhost:5173,http://127.0.0.1:5173",
            )
        ),
        max_upload_bytes=int(os.getenv("MAX_UPLOAD_BYTES", str(10 * 1024 * 1024))),
        auth_required=auth_required,
        email_verification_required=email_verification_required,
        email_verification_ttl_hours=int(
            os.getenv("EMAIL_VERIFICATION_TTL_HOURS", "48")
        ),
        password_reset_ttl_minutes=int(
            os.getenv("PASSWORD_RESET_TTL_MINUTES", "60")
        ),
        login_max_attempts=int(os.getenv("LOGIN_MAX_ATTEMPTS", "5")),
        login_lockout_seconds=int(os.getenv("LOGIN_LOCKOUT_SECONDS", "900")),
        rate_limit_enabled=rate_limit_enabled,
        rate_limit_max_requests=int(os.getenv("RATE_LIMIT_MAX_REQUESTS", "120")),
        rate_limit_window_seconds=int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60")),
        auth_rate_limit_max_requests=int(
            os.getenv("AUTH_RATE_LIMIT_MAX_REQUESTS", "12")
        ),
        auth_rate_limit_window_seconds=int(
            os.getenv("AUTH_RATE_LIMIT_WINDOW_SECONDS", "300")
        ),
        rate_limit_max_keys=int(os.getenv("RATE_LIMIT_MAX_KEYS", "100000")),
        rate_limit_backend=os.getenv("RATE_LIMIT_BACKEND", "memory").strip().lower()
        or "memory",
        redis_url=os.getenv("REDIS_URL", "").strip(),
        trusted_proxy_ips=_split_csv(os.getenv("TRUSTED_PROXY_IPS", "")),
        document_retention_days=int(os.getenv("DOCUMENT_RETENTION_DAYS", "365")),
        privacy_contact_email=os.getenv("PRIVACY_CONTACT_EMAIL", "").strip(),
        data_controller_name=os.getenv("DATA_CONTROLLER_NAME", "").strip(),
        public_base_url=os.getenv("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/"),
        smtp_host=os.getenv("SMTP_HOST", "").strip(),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_username=os.getenv("SMTP_USERNAME", "").strip(),
        smtp_password=os.getenv("SMTP_PASSWORD", ""),
        smtp_from=os.getenv("SMTP_FROM", "").strip(),
        smtp_use_tls=_env_flag("SMTP_USE_TLS", True),
        download_url_ttl_seconds=int(os.getenv("DOWNLOAD_URL_TTL_SECONDS", "300")),
        nostr_private_key_hex=os.getenv("NOSTR_PRIVATE_KEY_HEX", "").strip(),
        nostr_relays=_split_csv(os.getenv("NOSTR_RELAYS", "")),
        llm_default_provider=default_provider,
        openrouter_api_key=os.getenv("OPENROUTER_API_KEY", "").strip(),
        openrouter_base_url=_env_or(
            "OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1"
        ),
        llm_request_timeout_seconds=float(
            os.getenv("LLM_REQUEST_TIMEOUT_SECONDS", "60")
        ),
        llm_max_retries=int(os.getenv("LLM_MAX_RETRIES", "2")),
        llm_allowed_providers=allowed_providers,
        llm_allowed_models=allowed_models,
        conciliator_provider=_agent_provider("CONCILIATOR_PROVIDER"),
        conciliator_model=_agent_model("CONCILIATOR_MODEL", "conciliator"),
        organizer_provider=_agent_provider("ORGANIZER_PROVIDER"),
        organizer_model=_agent_model("ORGANIZER_MODEL", "organizer"),
        judge_provider=_agent_provider("JUDGE_PROVIDER"),
        judge_model=_agent_model("JUDGE_MODEL", "judge"),
        reviewer_provider=_agent_provider("REVIEWER_PROVIDER"),
        reviewer_model=_agent_model("REVIEWER_MODEL", "reviewer"),
        appeal_provider=_agent_provider("APPEAL_PROVIDER"),
        appeal_model=_agent_model("APPEAL_MODEL", "appeal"),
        embedding_provider=_agent_provider("EMBEDDING_PROVIDER"),
        extractor_provider=_agent_provider("EXTRACTOR_PROVIDER"),
        extractor_model=_agent_model("EXTRACTOR_MODEL", "extractor"),
        selector_provider=_agent_provider("SELECTOR_PROVIDER"),
        selector_model=_agent_model("SELECTOR_MODEL", "selector"),
        steward_provider=_agent_provider("STEWARD_PROVIDER"),
        steward_model=_agent_model("STEWARD_MODEL", "steward"),
        model_selector_enabled=_env_flag("MODEL_SELECTOR_ENABLED", True),
        # Só um "allow" escrito por extenso libera provedor que guarda dados.
        llm_data_collection=(
            "allow" if _env_or("LLM_DATA_COLLECTION", "deny").lower() == "allow" else "deny"
        ),
        llm_zdr_only=_env_flag("LLM_ZDR_ONLY", False),
        decision_stability_enabled=_env_flag("DECISION_STABILITY_ENABLED", False),
        decision_stability_runs=max(2, int(os.getenv("DECISION_STABILITY_RUNS", "2"))),
        decision_stability_threshold=float(
            os.getenv("DECISION_STABILITY_THRESHOLD", "1.0")
        ),
        framework_id=_env_or("FRAMEWORK_ID", "consumer_banking_v1"),
        approach_framework_id=_env_or(
            "APPROACH_FRAMEWORK_ID", "commercial_balanced_v1"
        ),
        max_appeals_per_attestation=int(os.getenv("MAX_APPEALS_PER_ATTESTATION", "1")),
        case_value_limit_minor_units=int(
            os.getenv("CASE_VALUE_LIMIT_MINOR_UNITS", "500000000")
        ),
        llm_fallback_provider=os.getenv("LLM_FALLBACK_PROVIDER", "").strip(),
        llm_fallback_model=(
            normalize_openrouter_model(os.getenv("LLM_FALLBACK_MODEL", "").strip())
            if os.getenv("LLM_FALLBACK_PROVIDER", "").strip() == "openrouter"
            else os.getenv("LLM_FALLBACK_MODEL", "").strip()
        ),
        expose_api_docs=_env_flag("EXPOSE_API_DOCS", not is_production),
        lead_notification_email=os.getenv("LEAD_NOTIFICATION_EMAIL", "").strip(),
        admin_emails=[
            item.lower() for item in _split_csv(os.getenv("ADMIN_EMAILS", ""))
        ],
        ops_alert_email=os.getenv("OPS_ALERT_EMAIL", "").strip(),
        notifications_enabled=_env_flag("NOTIFICATIONS_ENABLED", True),
        notification_dispatch_interval_seconds=int(
            os.getenv("NOTIFICATION_DISPATCH_INTERVAL_SECONDS", "30")
        ),
        reminder_scan_interval_seconds=int(
            os.getenv("REMINDER_SCAN_INTERVAL_SECONDS", "900")
        ),
        llm_catalog_check_interval_seconds=int(os.getenv("LLM_CATALOG_CHECK_INTERVAL_SECONDS", "3600")),
        reminder_stalled_hours=int(os.getenv("REMINDER_STALLED_HOURS", "72")),
        outbox_retention_days=int(os.getenv("OUTBOX_RETENTION_DAYS", "90")),
        stripe_secret_key=os.getenv("STRIPE_SECRET_KEY", "").strip(),
        stripe_webhook_secret=os.getenv("STRIPE_WEBHOOK_SECRET", "").strip(),
        platform_fee_bps=min(
            10000, max(0, int(os.getenv("PLATFORM_FEE_BPS", "1000")))
        ),
        public_app_url=os.getenv("PUBLIC_APP_URL", "http://localhost:5173")
        .strip()
        .rstrip("/"),
    )
    validate_runtime_policy(settings)
    return settings
