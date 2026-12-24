from datetime import datetime, timezone

from sqlalchemy import BigInteger, Boolean, Column, DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import relationship

from app.db.session import Base


def utc_now():
    return datetime.now(timezone.utc)


class Case(Base):
    __tablename__ = "cases"

    id = Column(String, primary_key=True, index=True)
    title = Column(String, nullable=False)
    claimant = Column(String, nullable=False)
    respondent = Column(String, nullable=False)
    status = Column(String, nullable=False, default="draft")
    claimant_consent = Column(Boolean, nullable=False, default=False)
    respondent_consent = Column(Boolean, nullable=False, default=False)
    claimant_consent_at = Column(String, nullable=True)
    respondent_consent_at = Column(String, nullable=True)
    # Versão e hash do texto de termos efetivamente exibido e aceito por cada
    # parte. O hash é o que permite provar, depois, o que foi aceito.
    claimant_terms_version = Column(String, nullable=True)
    claimant_terms_sha256 = Column(String, nullable=True)
    respondent_terms_version = Column(String, nullable=True)
    respondent_terms_sha256 = Column(String, nullable=True)
    # CPF ou CNPJ informado pela própria parte na adesão; qualifica a parte
    # no auto da decisão.
    claimant_tax_id = Column(String, nullable=True)
    respondent_tax_id = Column(String, nullable=True)
    # Cada parte declara que encerrou a própria apresentação. O gestor só
    # trava o conjunto depois das duas declarações.
    claimant_submission_ready = Column(Boolean, nullable=False, default=False)
    respondent_submission_ready = Column(Boolean, nullable=False, default=False)
    claimant_submission_ready_at = Column(String, nullable=True)
    respondent_submission_ready_at = Column(String, nullable=True)
    steward_json = Column(Text, nullable=True)
    # Momento em que o gestor abriu uma etapa de modelo e pediu para seguir
    # sozinho quando ela concluir. Fica no banco (e não na memória do
    # processo) para sobreviver a um reinício e valer entre réplicas: quem
    # zera a marca com um UPDATE condicional é quem continua a condução.
    steward_chain_armed_at = Column(DateTime(timezone=True), nullable=True)
    # Via do caso (antes do processo ou com processo ajuizado), matéria e a
    # escolha individual de cada parte pela arbitragem. Ver app.domain.pathway.
    pathway_json = Column(Text, nullable=True)
    claimant_token_hash = Column(String, nullable=True)
    respondent_token_hash = Column(String, nullable=True)
    manager_token_hash = Column(String, nullable=True)
    manifest_locked = Column(Boolean, nullable=False, default=False)
    locked_manifest_json = Column(Text, nullable=True)
    conciliation_json = Column(Text, nullable=True)
    organized_json = Column(Text, nullable=True)
    decision_json = Column(Text, nullable=True)
    review_json = Column(Text, nullable=True)
    attestation_json = Column(Text, nullable=True)
    nostr_anchor_json = Column(Text, nullable=True)
    # Versões emitidas do auto da decisão, da mais antiga para a vigente.
    decision_records_json = Column(Text, nullable=True)
    # Legado: a execução automática por escrow foi retirada. A coluna fica
    # para não reescrever casos antigos; nada novo a preenche.
    escrow_id = Column(String, nullable=True)
    contested_at = Column(String, nullable=True)
    contested_by = Column(String, nullable=True)
    procedure_conclusion = Column(String, nullable=True)
    row_version = Column(Integer, nullable=False, default=1)
    processing_started_at = Column(DateTime(timezone=True), nullable=True)
    current_decision_run_id = Column(String, nullable=True)
    current_review_run_id = Column(String, nullable=True)
    verification_json = Column(Text, nullable=True)
    # Extração por IA, avaliação das cobranças e memória de cálculo auditável
    # (app.domain.calculation). Os números só nascem do módulo de cálculo.
    calculation_json = Column(Text, nullable=True)
    stability_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(
        DateTime(timezone=True),
        nullable=False,
        default=utc_now,
        onupdate=utc_now,
    )

    documents = relationship(
        "Document",
        back_populates="case",
        cascade="all, delete-orphan",
        order_by="Document.created_at",
    )
    chunks = relationship(
        "Chunk",
        back_populates="case",
        cascade="all, delete-orphan",
        order_by="Chunk.created_at",
    )
    audit_events = relationship(
        "AuditEvent",
        back_populates="case",
        cascade="all, delete-orphan",
        order_by="AuditEvent.id",
    )
    members = relationship("CaseMember", back_populates="case", cascade="all, delete-orphan")
    invitations = relationship("Invitation", back_populates="case", cascade="all, delete-orphan")
    deadlines = relationship("Deadline", back_populates="case", cascade="all, delete-orphan")
    notifications = relationship("Notification", back_populates="case", cascade="all, delete-orphan")
    llm_executions = relationship(
        "LLMExecution", back_populates="case", cascade="all, delete-orphan"
    )
    decision_runs = relationship(
        "DecisionRun", back_populates="case", cascade="all, delete-orphan"
    )
    review_runs = relationship(
        "AutomaticReviewRun", back_populates="case", cascade="all, delete-orphan"
    )
    verifications = relationship(
        "DecisionVerification", back_populates="case", cascade="all, delete-orphan"
    )
    appeals = relationship(
        "AutomaticAppeal", back_populates="case", cascade="all, delete-orphan"
    )
    attestation_records = relationship(
        "AttestationRecord", back_populates="case", cascade="all, delete-orphan"
    )
    rental_statements = relationship(
        "RentalStatement",
        back_populates="case",
        cascade="all, delete-orphan",
        order_by="RentalStatement.sequence",
    )


class Document(Base):
    __tablename__ = "documents"

    id = Column(String, primary_key=True, index=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)

    name = Column(String, nullable=False)
    # Os bytes ficam no object store; o banco guarda apenas as referências.
    content_key = Column(String, nullable=False)
    original_key = Column(String, nullable=True)
    original_media_type = Column(String, nullable=True)
    # De onde veio o texto lido: "texto" (PDF com texto), "ocr", "legenda"
    # (foto descrita só pela legenda) ou "sem_texto". Nulo em texto colado e
    # em documentos anteriores a esta coluna.
    text_source = Column(String, nullable=True)
    # Legenda curta que quem enviou escreveu para a foto ou o PDF.
    caption = Column(Text, nullable=True)
    byte_size = Column(Integer, nullable=False, default=0)
    sha256 = Column(String, nullable=False)
    submitted_by = Column(String, nullable=False, default="claimant")
    material_type = Column(String, nullable=False, default="evidence")
    purpose = Column(Text, nullable=False, default="")
    disclosed_at = Column(String, nullable=True)
    acknowledged_at = Column(String, nullable=True)
    acknowledged_by = Column(String, nullable=True)
    response_status = Column(String, nullable=False, default="pending")
    response_text = Column(Text, nullable=False, default="")
    responded_at = Column(String, nullable=True)
    admitted = Column(Boolean, nullable=False, default=False)
    admitted_at = Column(String, nullable=True)
    chunks_count = Column(Integer, nullable=False, default=0)
    # Expurgo por retenção: os bytes saem do object store, os hashes ficam.
    content_purged_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    case = relationship("Case", back_populates="documents")
    chunks = relationship(
        "Chunk",
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="Chunk.created_at",
    )


class Chunk(Base):
    __tablename__ = "chunks"

    id = Column(String, primary_key=True, index=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    document_id = Column(String, ForeignKey("documents.id"), nullable=False, index=True)

    text = Column(Text, nullable=False)
    sha256 = Column(String, nullable=False)
    embedding_json = Column(Text, nullable=True)
    embedding_error = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    case = relationship("Case", back_populates="chunks")
    document = relationship("Document", back_populates="chunks")


class AuditEvent(Base):
    __tablename__ = "audit_events"

    id = Column(Integer, primary_key=True, index=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    event_type = Column(String, nullable=False)
    timestamp_utc = Column(String, nullable=False)
    payload_json = Column(Text, nullable=False)
    previous_hash = Column(String, nullable=False, default="")
    event_hash = Column(String, nullable=False, index=True)

    case = relationship("Case", back_populates="audit_events")


class User(Base):
    __tablename__ = "users"

    id = Column(String, primary_key=True)
    email = Column(String, nullable=False, unique=True, index=True)
    display_name = Column(String, nullable=False)
    password_hash = Column(Text, nullable=False)
    active = Column(Boolean, nullable=False, default=True)
    email_verified_at = Column(DateTime(timezone=True), nullable=True)
    failed_login_attempts = Column(Integer, nullable=False, default=0)
    locked_until = Column(DateTime(timezone=True), nullable=True)
    # Conta Stripe Connect (Express) para receber o pagamento opcional de uma
    # decisão. Só existe depois que a própria pessoa inicia o cadastro.
    stripe_account_id = Column(String, nullable=True, unique=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    sessions = relationship("AuthSession", back_populates="user", cascade="all, delete-orphan")
    memberships = relationship("CaseMember", back_populates="user", cascade="all, delete-orphan")
    notifications = relationship("Notification", back_populates="user")
    auth_tokens = relationship(
        "AuthToken",
        back_populates="user",
        cascade="all, delete-orphan",
    )


class AuthToken(Base):
    """Token de uso único para verificação de e-mail e redefinição de senha.

    Só o hash é persistido: quem tem acesso ao banco não consegue reconstruir
    o link enviado por e-mail.
    """

    __tablename__ = "auth_tokens"

    id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    purpose = Column(String, nullable=False, index=True)
    token_hash = Column(String, nullable=False, unique=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    used_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    user = relationship("User", back_populates="auth_tokens")


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id = Column(String, primary_key=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    token_hash = Column(String, nullable=False, unique=True, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    user = relationship("User", back_populates="sessions")


class CaseMember(Base):
    __tablename__ = "case_members"
    __table_args__ = (UniqueConstraint("case_id", "user_id", "role"),)

    id = Column(String, primary_key=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=False, index=True)
    role = Column(String, nullable=False)
    joined_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    case = relationship("Case", back_populates="members")
    user = relationship("User", back_populates="memberships")


class Invitation(Base):
    __tablename__ = "invitations"

    id = Column(String, primary_key=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    email = Column(String, nullable=False, index=True)
    role = Column(String, nullable=False)
    token_hash = Column(String, nullable=False, unique=True, index=True)
    status = Column(String, nullable=False, default="pending")
    expires_at = Column(DateTime(timezone=True), nullable=False)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    invited_by_user_id = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    case = relationship("Case", back_populates="invitations")


class Deadline(Base):
    __tablename__ = "deadlines"

    id = Column(String, primary_key=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    label = Column(String, nullable=False)
    kind = Column(String, nullable=False)
    assigned_to = Column(String, nullable=False)
    due_at = Column(DateTime(timezone=True), nullable=False)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    case = relationship("Case", back_populates="deadlines")


class Notification(Base):
    __tablename__ = "notifications"

    id = Column(String, primary_key=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    user_id = Column(String, ForeignKey("users.id"), nullable=True, index=True)
    party = Column(String, nullable=False)
    event_type = Column(String, nullable=False)
    title = Column(String, nullable=False)
    message = Column(Text, nullable=False)
    read_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    case = relationship("Case", back_populates="notifications")
    user = relationship("User", back_populates="notifications")


class LLMExecution(Base):
    __tablename__ = "llm_executions"

    id = Column(String, primary_key=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    agent = Column(String, nullable=False, index=True)
    task = Column(String, nullable=False, default="")
    requested_provider = Column(String, nullable=False, default="")
    requested_model = Column(String, nullable=False, default="")
    effective_provider = Column(String, nullable=False, default="")
    effective_model = Column(String, nullable=True)
    provider_response_id = Column(String, nullable=True)
    prompt_tokens = Column(Integer, nullable=True)
    completion_tokens = Column(Integer, nullable=True)
    total_tokens = Column(Integer, nullable=True)
    latency_ms = Column(Float, nullable=True)
    attempts = Column(Integer, nullable=False, default=1)
    fallback_used = Column(Boolean, nullable=False, default=False)
    fallback_reason = Column(String, nullable=True)
    status = Column(String, nullable=False, default="completed")
    # Custo em micro-dólares. O realizado vem da OpenRouter ou, na falta dele,
    # dos tokens × preço travado; o previsto vem da alocação no manifesto.
    cost_microusd = Column(BigInteger, nullable=True)
    expected_cost_microusd = Column(BigInteger, nullable=True)
    escalated = Column(Boolean, nullable=False, default=False)
    input_hash = Column(String, nullable=True)
    output_hash = Column(String, nullable=True)
    started_at = Column(DateTime(timezone=True), nullable=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    case = relationship("Case", back_populates="llm_executions")


class DecisionRun(Base):
    __tablename__ = "decision_runs"
    __table_args__ = (
        UniqueConstraint("case_id", "version", name="uq_decision_runs_case_version"),
        UniqueConstraint("case_id", "idempotency_key", name="uq_decision_runs_idempotency"),
    )

    id = Column(String, primary_key=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    supersedes_id = Column(String, ForeignKey("decision_runs.id"), nullable=True)
    status = Column(String, nullable=False, default="processing", index=True)
    role = Column(String, nullable=False, default="judge")
    execution_id = Column(String, nullable=True, index=True)
    idempotency_key = Column(String, nullable=True)
    input_hash = Column(String, nullable=True)
    output_hash = Column(String, nullable=True)
    payload_json = Column(Text, nullable=True)
    provenance_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    case = relationship("Case", back_populates="decision_runs")


class AutomaticReviewRun(Base):
    __tablename__ = "automatic_review_runs"
    __table_args__ = (
        UniqueConstraint("case_id", "version", name="uq_review_runs_case_version"),
    )

    id = Column(String, primary_key=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    decision_run_id = Column(String, ForeignKey("decision_runs.id"), nullable=True)
    version = Column(Integer, nullable=False, default=1)
    supersedes_id = Column(String, ForeignKey("automatic_review_runs.id"), nullable=True)
    status = Column(String, nullable=False, default="processing", index=True)
    outcome = Column(String, nullable=True)
    execution_id = Column(String, nullable=True)
    input_hash = Column(String, nullable=True)
    output_hash = Column(String, nullable=True)
    payload_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    case = relationship("Case", back_populates="review_runs")


class DecisionVerification(Base):
    __tablename__ = "decision_verifications"

    id = Column(String, primary_key=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    decision_run_id = Column(String, ForeignKey("decision_runs.id"), nullable=True)
    valid = Column(Boolean, nullable=False, default=False)
    result_json = Column(Text, nullable=False, default="{}")
    result_hash = Column(String, nullable=False, default="")
    execution_id = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    case = relationship("Case", back_populates="verifications")


class AutomaticAppeal(Base):
    __tablename__ = "automatic_appeals"
    __table_args__ = (
        UniqueConstraint("case_id", "idempotency_key", name="uq_appeals_idempotency"),
    )

    id = Column(String, primary_key=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    filed_by = Column(String, nullable=False)
    grounds_json = Column(Text, nullable=False, default="[]")
    original_decision_hash = Column(String, nullable=False, default="")
    status = Column(String, nullable=False, default="filed", index=True)
    appeal_provider = Column(String, nullable=True)
    appeal_model = Column(String, nullable=True)
    result_json = Column(Text, nullable=True)
    result_hash = Column(String, nullable=True)
    idempotency_key = Column(String, nullable=True)
    execution_id = Column(String, nullable=True)
    version = Column(Integer, nullable=False, default=1)
    supersedes_id = Column(String, ForeignKey("automatic_appeals.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    completed_at = Column(DateTime(timezone=True), nullable=True)

    case = relationship("Case", back_populates="appeals")


class AttestationRecord(Base):
    __tablename__ = "attestation_records"
    __table_args__ = (
        UniqueConstraint("case_id", "version", name="uq_attestation_records_version"),
    )

    id = Column(String, primary_key=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    supersedes_id = Column(String, ForeignKey("attestation_records.id"), nullable=True)
    status = Column(String, nullable=False, default="issued")
    payload_json = Column(Text, nullable=False)
    attestation_hash = Column(String, nullable=False, index=True)
    decision_run_id = Column(String, ForeignKey("decision_runs.id"), nullable=True)
    review_run_id = Column(String, ForeignKey("automatic_review_runs.id"), nullable=True)
    verification_id = Column(String, ForeignKey("decision_verifications.id"), nullable=True)
    appeal_id = Column(String, ForeignKey("automatic_appeals.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    case = relationship("Case", back_populates="attestation_records")


class SettlementPayment(Base):
    """Pagamento opcional da decisão, feito pela parte devedora à credora.

    Nada aqui é execução forçada: a parte devedora escolhe pagar para encerrar
    o litígio. Fica vinculado ao hash da attestation vigente, de modo que uma
    decisão corrigida em recurso nunca reaproveita um pagamento anterior.
    """

    __tablename__ = "settlement_payments"
    __table_args__ = (
        UniqueConstraint(
            "case_id", "attestation_hash", name="uq_settlement_payments_attestation"
        ),
    )

    id = Column(String, primary_key=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    attestation_hash = Column(String, nullable=False)
    payer_role = Column(String, nullable=False)
    payee_role = Column(String, nullable=False)
    payer_user_id = Column(String, ForeignKey("users.id"), nullable=True)
    payee_user_id = Column(String, ForeignKey("users.id"), nullable=True)
    amount_minor_units = Column(Integer, nullable=False)
    fee_minor_units = Column(Integer, nullable=False)
    currency = Column(String, nullable=False)
    status = Column(String, nullable=False, default="pending", index=True)
    checkout_session_id = Column(String, nullable=True, unique=True)
    payment_intent_id = Column(String, nullable=True)
    paid_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )


class PilotLead(Base):
    """Interesse de banco ou escritório no piloto, vindo da landing."""

    __tablename__ = "pilot_leads"

    id = Column(String, primary_key=True)
    name = Column(String, nullable=False)
    company = Column(String, nullable=False)
    email = Column(String, nullable=False, index=True)
    monthly_volume = Column(Integer, nullable=False, default=0)
    source = Column(String, nullable=False, default="landing")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    # Resultado do aviso por e-mail ao time (delivered, logged, failed).
    notification_status = Column(String, nullable=True)
    notified_at = Column(DateTime(timezone=True), nullable=True)
    # Acompanhamento comercial feito no painel de operação.
    status = Column(String, nullable=False, default="new", index=True)
    notes = Column(Text, nullable=False, default="")
    handled_by_user_id = Column(String, ForeignKey("users.id"), nullable=True)
    updated_at = Column(DateTime(timezone=True), nullable=True)


class EmailOutbox(Base):
    """Fila de e-mails transacionais do procedimento.

    O ato que gera o aviso e a linha da fila são gravados na mesma transação:
    ou o caso avançou e o aviso existe, ou nenhum dos dois aconteceu. O envio
    SMTP roda fora do request (app.notifications.worker), com nova tentativa e
    registro do erro, de modo que o painel de operação enxerga o que não saiu.
    """

    __tablename__ = "email_outbox"

    id = Column(String, primary_key=True)
    case_id = Column(String, nullable=True, index=True)
    user_id = Column(String, nullable=True, index=True)
    to_email = Column(String, nullable=False)
    # Evento que originou o aviso (ex.: evidence_disclosed, reminder_contest_closing).
    kind = Column(String, nullable=False, index=True)
    audience = Column(String, nullable=False, default="party")  # party | ops
    subject = Column(String, nullable=False)
    body = Column(Text, nullable=False)
    # Impede aviso duplicado para o mesmo fato (lembretes e reprocessamentos).
    dedupe_key = Column(String, nullable=True, unique=True)
    # pending | sending | sent | logged | failed
    status = Column(String, nullable=False, default="pending", index=True)
    attempts = Column(Integer, nullable=False, default=0)
    last_error = Column(String, nullable=True)
    next_attempt_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    claimed_at = Column(DateTime(timezone=True), nullable=True)
    sent_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)


class AdminAction(Base):
    """Registro de tudo o que o time de operação consultou ou alterou.

    Casos são confidenciais: quem opera pode ver metadados, e cada acesso ou
    intervenção fica aqui, com autor e momento.
    """

    __tablename__ = "admin_actions"

    id = Column(String, primary_key=True)
    admin_user_id = Column(String, ForeignKey("users.id"), nullable=True, index=True)
    admin_email = Column(String, nullable=False)
    action = Column(String, nullable=False, index=True)
    target_type = Column(String, nullable=False, default="")
    target_id = Column(String, nullable=True, index=True)
    detail = Column(Text, nullable=False, default="")
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)


class RentalStatement(Base):
    """Manifestação de uma parte sobre um lançamento da memória locatícia ou
    sobre um item do checklist documental.

    Só se acrescenta: uma nova manifestação substitui a anterior da mesma parte
    sem apagá-la. Manifestações sobre lançamentos guardam o hash da memória e
    do cenário a que se referem; a memória travada nunca muda por causa delas.
    """

    __tablename__ = "rental_statements"

    id = Column(String, primary_key=True)
    case_id = Column(String, ForeignKey("cases.id"), nullable=False, index=True)
    sequence = Column(Integer, nullable=False)
    party = Column(String, nullable=False)
    user_id = Column(String, ForeignKey("users.id"), nullable=True)
    # "line" (lançamento da memória) ou "checklist" (item documental).
    target = Column(String, nullable=False)
    item = Column(String, nullable=False)
    scenario_index = Column(Integer, nullable=True)
    scenario_sha256 = Column(String, nullable=True)
    memory_sha256 = Column(String, nullable=True)
    stance = Column(String, nullable=False)
    scope = Column(String, nullable=True)
    text = Column(Text, nullable=False, default="")
    document_id = Column(String, nullable=True)
    reply_to = Column(String, nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (UniqueConstraint("case_id", "sequence"),)

    case = relationship("Case", back_populates="rental_statements")


class AiPolicyVersion(Base):
    """Política de seleção de modelos. Só se acrescenta; a maior versão vale."""

    __tablename__ = "ai_policy_versions"

    version = Column(Integer, primary_key=True, autoincrement=False)
    sha256 = Column(String, nullable=False)
    payload_json = Column(Text, nullable=False)
    reason = Column(Text, nullable=False, default="")
    created_by_user_id = Column(String, ForeignKey("users.id"), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)


class AiCatalogSnapshot(Base):
    """Catálogo de modelos como a OpenRouter o devolveu numa consulta."""

    __tablename__ = "ai_catalog_snapshots"

    sha256 = Column(String, primary_key=True)
    source = Column(String, nullable=False)
    models_count = Column(Integer, nullable=False, default=0)
    payload_json = Column(Text, nullable=False)
    fetched_at = Column(DateTime(timezone=True), nullable=False, index=True)


class AiBenchmarkResult(Base):
    """Resultado de um modelo real na bateria própria, em uma etapa."""

    __tablename__ = "ai_benchmark_results"

    id = Column(String, primary_key=True)
    stage = Column(String, nullable=False, index=True)
    model = Column(String, nullable=False, index=True)
    dataset = Column(String, nullable=False)
    dataset_sha256 = Column(String, nullable=False)
    split = Column(String, nullable=False)
    prompt_sha256 = Column(String, nullable=False)
    n = Column(Integer, nullable=False)
    correct = Column(Integer, nullable=False)
    minor = Column(Integer, nullable=False)
    critical = Column(Integer, nullable=False)
    metrics_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now, index=True)
