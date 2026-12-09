"""Provider connection use cases: add, edit, remove, check, and call a model with usage logged.

The host supplies ``ProviderSettings``: the secret box (encryption key from the environment),
whether private network addresses are allowed, and how HTTP clients are made (tests pass a
fake transport). Writes commit; ``call_model`` only flushes its usage row, so the caller's
transaction decides (an assistant reply and its usage are saved together).
"""

import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from forge_core.errors import InvalidError, NotFoundError
from forge_core.providers import catalog
from forge_core.providers.anthropic import AnthropicProvider
from forge_core.providers.contract import (
    CompletionRequest,
    CompletionResult,
    ModelInfo,
    ModelProvider,
    ProviderAuthError,
    ProviderError,
    ProviderRateLimitError,
    ProviderUnavailableError,
)
from forge_core.providers.http import DEFAULT_TIMEOUT
from forge_core.providers.models import ModelUsage, ProviderConnection
from forge_core.providers.network import Resolver, check_destination, resolve
from forge_core.providers.openai_compat import OpenAICompatibleProvider
from forge_core.secrets import SecretBox, SecretsError, hint

MAX_KEY = 500
MAX_LABEL = 80
MAX_MODEL = 200


def _default_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=DEFAULT_TIMEOUT, follow_redirects=False)


@dataclass(frozen=True)
class ProviderSettings:
    box: SecretBox | None
    allow_private: bool = False
    client_factory: Callable[[], httpx.AsyncClient] = field(default=_default_client)
    resolver: Resolver = field(default=resolve)

    async def destination(self, url: str) -> str:
        return await check_destination(
            url, allow_private=self.allow_private, resolver=self.resolver
        )


def _context(workspace_id: uuid.UUID) -> str:
    return f"provider-key:{workspace_id}"


async def list_connections(
    db: AsyncSession, workspace_id: uuid.UUID
) -> Sequence[ProviderConnection]:
    rows = await db.scalars(
        select(ProviderConnection)
        .where(ProviderConnection.workspace_id == workspace_id)
        .order_by(ProviderConnection.is_default.desc(), ProviderConnection.label)
    )
    return list(rows)


async def get_connection(
    db: AsyncSession, workspace_id: uuid.UUID, connection_id: uuid.UUID
) -> ProviderConnection:
    conn = await db.scalar(
        select(ProviderConnection).where(
            ProviderConnection.workspace_id == workspace_id,
            ProviderConnection.id == connection_id,
        )
    )
    if conn is None:
        raise NotFoundError("Provider connection not found.")
    return conn


async def default_connection(
    db: AsyncSession, workspace_id: uuid.UUID
) -> ProviderConnection | None:
    conn: ProviderConnection | None = await db.scalar(
        select(ProviderConnection).where(
            ProviderConnection.workspace_id == workspace_id,
            ProviderConnection.is_default.is_(True),
            ProviderConnection.enabled.is_(True),
        )
    )
    return conn


def _seal_key(settings: ProviderSettings, workspace_id: uuid.UUID, key: str) -> tuple[str, str]:
    key = key.strip()
    if len(key) > MAX_KEY or any(c.isspace() for c in key):
        raise InvalidError("That doesn't look like an API key.")
    if settings.box is None:
        raise InvalidError(
            "API keys can't be saved until the server has an encryption key "
            "(PROVIDER_KEYS_ENCRYPTION_KEY). See the deployment guide."
        )
    return settings.box.encrypt(key, context=_context(workspace_id)), hint(key)


async def _clear_default(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    await db.execute(
        update(ProviderConnection)
        .where(ProviderConnection.workspace_id == workspace_id, ProviderConnection.is_default)
        .values(is_default=False)
    )


async def _check_label(
    db: AsyncSession, workspace_id: uuid.UUID, label: str, exclude: uuid.UUID | None = None
) -> str:
    label = label.strip()
    if not 0 < len(label) <= MAX_LABEL:
        raise InvalidError(f"Give the connection a name of 1 to {MAX_LABEL} characters.")
    query = select(func.count()).where(
        ProviderConnection.workspace_id == workspace_id,
        func.lower(ProviderConnection.label) == label.lower(),
    )
    if exclude:
        query = query.where(ProviderConnection.id != exclude)
    if await db.scalar(query):
        raise InvalidError("Another connection already has that name.")
    return label


def _check_model(model: str) -> str:
    model = model.strip()
    if not 0 < len(model) <= MAX_MODEL:
        raise InvalidError("Choose a model.")
    return model


async def create_connection(
    db: AsyncSession,
    settings: ProviderSettings,
    workspace_id: uuid.UUID,
    user_id: uuid.UUID,
    *,
    kind: str,
    label: str,
    model: str,
    base_url: str | None = None,
    api_key: str | None = None,
    is_default: bool = False,
) -> ProviderConnection:
    spec = catalog.kind(kind)
    url = spec.base_url
    if spec.base_url_editable and base_url:
        url = base_url
    if not url:
        raise InvalidError("Enter the server address, e.g. http://localhost:1234/v1.")
    url = await settings.destination(url)
    if spec.needs_key and not (api_key and api_key.strip()):
        raise InvalidError(f"{spec.label} needs an API key.")
    conn = ProviderConnection(
        workspace_id=workspace_id,
        created_by=user_id,
        kind=spec.id,
        label=await _check_label(db, workspace_id, label),
        base_url=url,
        model=_check_model(_model_id(spec, model.strip())),
    )
    if api_key and api_key.strip():
        conn.encrypted_key, conn.key_hint = _seal_key(settings, workspace_id, api_key)
    if is_default:
        await _clear_default(db, workspace_id)
    conn.is_default = is_default
    db.add(conn)
    await db.commit()
    await db.refresh(conn)
    return conn


async def update_connection(
    db: AsyncSession,
    settings: ProviderSettings,
    workspace_id: uuid.UUID,
    connection_id: uuid.UUID,
    *,
    label: str | None = None,
    model: str | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    enabled: bool | None = None,
    is_default: bool | None = None,
) -> ProviderConnection:
    """``api_key`` None keeps the key, "" removes it, anything else replaces it."""
    conn = await get_connection(db, workspace_id, connection_id)
    spec = catalog.kind(conn.kind)
    if label is not None:
        conn.label = await _check_label(db, workspace_id, label, exclude=conn.id)
    if model is not None:
        conn.model = _check_model(_model_id(spec, model.strip()))
    if base_url is not None:
        if not spec.base_url_editable:
            raise InvalidError(f"The address of {spec.label} can't be changed.")
        conn.base_url = await settings.destination(base_url)
    if api_key is not None:
        if api_key.strip():
            conn.encrypted_key, conn.key_hint = _seal_key(settings, workspace_id, api_key)
        elif spec.needs_key:
            raise InvalidError(f"{spec.label} needs an API key.")
        else:
            conn.encrypted_key, conn.key_hint = None, ""
    if enabled is not None:
        conn.enabled = enabled
    if is_default is not None:
        if is_default and not conn.is_default:
            await _clear_default(db, workspace_id)
        conn.is_default = is_default
    await db.commit()
    await db.refresh(conn)
    return conn


async def delete_connection(
    db: AsyncSession, workspace_id: uuid.UUID, connection_id: uuid.UUID
) -> None:
    conn = await get_connection(db, workspace_id, connection_id)
    await db.delete(conn)
    await db.commit()


_LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def _adapter(
    spec: catalog.ProviderKind, url: str, key: str | None, settings: ProviderSettings
) -> ModelProvider:
    if key and urlsplit(url).scheme == "http" and urlsplit(url).hostname not in _LOOPBACK:
        raise InvalidError(
            "A key is only sent over https (or plain http to this same machine). "
            "Use an https address, or remove the key for a keyless local server."
        )
    client = settings.client_factory()
    if spec.protocol == "anthropic":
        return AnthropicProvider(key or "", base_url=url, client=client)
    return OpenAICompatibleProvider(
        spec.id, url, key, client=client, new_token_param=spec.id == "openai"
    )


async def build_provider(conn: ProviderConnection, settings: ProviderSettings) -> ModelProvider:
    """A live adapter for this connection. The destination is checked again on every use (the
    host's DNS answer may have changed since it was saved)."""
    spec = catalog.kind(conn.kind)
    url = await settings.destination(conn.base_url)
    key = None
    if conn.encrypted_key:
        if settings.box is None:
            raise InvalidError("The server's encryption key is missing, so the key can't be used.")
        try:
            key = settings.box.decrypt(conn.encrypted_key, context=_context(conn.workspace_id))
        except SecretsError as exc:
            raise InvalidError(f"The saved key can't be used: {exc}") from None
    return _adapter(spec, url, key, settings)


def _model_id(spec: catalog.ProviderKind, model_id: str) -> str:
    """Gemini lists ``models/gemini-2.5-flash``; its chat endpoint takes the bare name."""
    if spec.id == "gemini" and model_id.startswith("models/"):
        return model_id.removeprefix("models/")
    return model_id


async def preview_models(
    settings: ProviderSettings,
    *,
    kind: str,
    base_url: str | None = None,
    api_key: str | None = None,
) -> list[ModelInfo]:
    """List a provider's models before a connection is saved (ADR 0039), so the form can offer a
    dropdown. The key is used for this one request and never stored or logged. A base URL is
    honoured only for providers whose address is editable. Raises ``ProviderError`` when the
    provider refuses, ``InvalidError`` for a bad address or a missing key."""
    spec = catalog.kind(kind)
    url = base_url if spec.base_url_editable and base_url else spec.base_url
    if not url:
        raise InvalidError("Enter the server address, e.g. http://localhost:1234/v1.")
    url = await settings.destination(url)
    key = api_key.strip() if api_key and api_key.strip() else None
    if spec.needs_key and key is None:
        raise InvalidError(f"{spec.label} needs an API key.")
    models = await _listed(spec, _adapter(spec, url, key, settings))
    # a provider could echo the key as a "model"; never offer it as something to save
    return [m for m in models if not (key and key in m.id)]


async def _listed(spec: catalog.ProviderKind, provider: ModelProvider) -> list[ModelInfo]:
    try:
        models = await provider.list_models()
    finally:
        await _close(provider)
    seen: dict[str, ModelInfo] = {}
    for m in models:
        model_id = _model_id(spec, m.id)
        if model_id and len(model_id) <= MAX_MODEL and model_id not in seen:
            seen[model_id] = ModelInfo(id=model_id, display_name=m.display_name)
    return sorted(seen.values(), key=lambda m: m.id.lower())


def _error_kind(exc: ProviderError) -> str:
    if isinstance(exc, ProviderAuthError):
        return "auth"
    if isinstance(exc, ProviderRateLimitError):
        return "rate_limit"
    if isinstance(exc, ProviderUnavailableError):
        return "unavailable"
    return "refused"


async def _close(provider: ModelProvider) -> None:
    closer = getattr(provider, "aclose", None)
    if closer is not None:
        await closer()


async def check_connection(
    db: AsyncSession, settings: ProviderSettings, workspace_id: uuid.UUID, connection_id: uuid.UUID
) -> tuple[ProviderConnection, Sequence[ModelInfo]]:
    """Reach the provider and list its models; the result is saved on the connection."""
    conn = await get_connection(db, workspace_id, connection_id)
    models: Sequence[ModelInfo] = []
    provider = await build_provider(conn, settings)
    try:
        models = await _listed(catalog.kind(conn.kind), provider)
        conn.last_status, conn.last_error = "ok", None
    except ProviderError as exc:
        conn.last_status, conn.last_error = "failed", str(exc)[:300]
    conn.last_checked_at = datetime.now(UTC)
    await db.commit()
    await db.refresh(conn)
    return conn, models


async def call_model(
    db: AsyncSession,
    settings: ProviderSettings,
    conn: ProviderConnection,
    request: CompletionRequest,
    *,
    user_id: uuid.UUID,
    purpose: str,
) -> CompletionResult:
    """Run one completion and log usage (flush only). Raises ``ProviderError`` on failure,
    after logging it."""
    provider = await build_provider(conn, settings)
    started = time.monotonic()
    usage = ModelUsage(
        workspace_id=conn.workspace_id,
        connection_id=conn.id,
        user_id=user_id,
        provider=conn.kind,
        model=request.model,
        purpose=purpose,
    )
    try:
        result = await provider.complete(request)
    except ProviderError as exc:
        usage.ok, usage.error_kind = False, _error_kind(exc)
        raise
    else:
        usage.ok = True
        usage.model = result.model[:200]
        usage.input_tokens = result.usage.input_tokens
        usage.output_tokens = result.usage.output_tokens
        return result
    finally:
        usage.latency_ms = int((time.monotonic() - started) * 1000)
        db.add(usage)
        await db.flush()
        await _close(provider)


@dataclass(frozen=True)
class UsageLine:
    provider: str
    model: str
    calls: int
    failures: int
    input_tokens: int
    output_tokens: int


async def usage_summary(
    db: AsyncSession, workspace_id: uuid.UUID, *, days: int = 30
) -> list[UsageLine]:
    since = datetime.now(UTC) - timedelta(days=days)
    rows = await db.execute(
        select(
            ModelUsage.provider,
            ModelUsage.model,
            func.count(),
            func.count().filter(ModelUsage.ok.is_(False)),
            func.coalesce(func.sum(ModelUsage.input_tokens), 0),
            func.coalesce(func.sum(ModelUsage.output_tokens), 0),
        )
        .where(ModelUsage.workspace_id == workspace_id, ModelUsage.created_at >= since)
        .group_by(ModelUsage.provider, ModelUsage.model)
        .order_by(func.count().desc())
    )
    return [UsageLine(p, m, int(c), int(f), int(i), int(o)) for p, m, c, f, i, o in rows]
