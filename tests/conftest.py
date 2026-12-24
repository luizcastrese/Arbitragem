"""Ambiente compartilhado dos testes.

O `conftest` roda antes de qualquer módulo de teste, então é aqui que o
ambiente precisa ser fixado: `app.main` lê as configurações uma vez, no
import, e quem importasse primeiro definiria o comportamento de toda a
sessão de testes.
"""

import os

import pytest


# Armazenamento de documentos em memória, sem tocar o disco.
os.environ["DOCUMENT_STORAGE_BACKEND"] = "memory"
# Sem chave OpenRouter: os agentes seguem pelo caminho de contingência.
os.environ.setdefault("OPENROUTER_API_KEY", "")
os.environ.setdefault("OPENAI_API_KEY", "")
os.environ.setdefault("PLATFORM_SIGNING_SECRET", "test-signing-secret")
# Modo local: os testes usam tokens por papel além das contas.
os.environ.setdefault("AUTH_REQUIRED", "false")
# A varredura de recuperação do gestor roda numa thread a cada minuto; nos
# testes ela é chamada diretamente, sem relógio de fundo.
os.environ.setdefault("STEWARD_RECOVERY_INTERVAL_SECONDS", "0")
# O despachante de e-mails também não roda sozinho nos testes: eles chamam
# `dispatch_pending` e `scan_reminders` diretamente.
os.environ.setdefault("NOTIFICATION_DISPATCH_INTERVAL_SECONDS", "0")
os.environ.setdefault("LLM_CATALOG_CHECK_INTERVAL_SECONDS", "0")
# Conta da operação usada pelos testes do painel de operação.
os.environ.setdefault("ADMIN_EMAILS", "ops@valinor.test")

from app.core.config import get_settings  # noqa: E402

get_settings.cache_clear()


@pytest.fixture(autouse=True)
def reset_rate_limiters():
    """Os limitadores são objetos de módulo e sobreviveriam de um teste para o
    outro: sem zerar, o limite estreito das rotas de credencial acabaria
    barrando testes que apenas criam contas."""
    from app import main

    main.rate_limiter.reset()
    main.auth_rate_limiter.reset()
    yield


@pytest.fixture(autouse=True)
def reset_model_selection():
    """Catálogo e recomendações do seletor ficam em memória do processo."""
    from app.agents import selector
    from app.llm import store

    store.reset_cache()
    selector._cache.clear()
    yield


@pytest.fixture(autouse=True)
def reset_stage_runner():
    """O registro de etapas em segundo plano também é objeto de módulo: sem
    zerar, um job de um teste apareceria como 'em processamento' no seguinte."""
    from app import main

    yield
    main.stage_runner.reset()
