# syntax=docker/dockerfile:1
# Production image for the FORGE API (ADR 0028). Build from backend/:
#   docker build -t forge-api backend
# The same image runs migrations: `alembic upgrade head` (see compose.prod.yml).

ARG PYTHON_IMAGE=python:3.13-slim

FROM ${PYTHON_IMAGE} AS build
ARG UV_VERSION=0.11.32
RUN --mount=type=secret,id=ca \
    if [ -f /run/secrets/ca ]; then export PIP_CERT=/run/secrets/ca; fi; \
    pip install --no-cache-dir --disable-pip-version-check "uv==${UV_VERSION}"
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /src
# Dependencies first, so code changes don't reinstall them. An optional build secret "ca" adds a
# corporate proxy's CA certificate for the download (docker build --secret id=ca,src=ca.pem).
COPY pyproject.toml uv.lock ./
COPY packages/forge-core/pyproject.toml packages/forge-core/pyproject.toml
COPY packages/alie/pyproject.toml packages/alie/pyproject.toml
COPY packages/forge-agent/pyproject.toml packages/forge-agent/pyproject.toml
RUN --mount=type=cache,target=/root/.cache/uv --mount=type=secret,id=ca \
    if [ -f /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca; fi; \
    uv sync --locked --no-dev --no-install-workspace --all-packages
COPY packages packages
COPY src src
RUN --mount=type=cache,target=/root/.cache/uv --mount=type=secret,id=ca \
    if [ -f /run/secrets/ca ]; then export SSL_CERT_FILE=/run/secrets/ca; fi; \
    uv sync --locked --no-dev --no-editable --all-packages

FROM ${PYTHON_IMAGE}
RUN useradd --system --uid 10001 --no-create-home forge
WORKDIR /app
COPY --from=build /app/.venv /app/.venv
COPY alembic.ini ./
COPY migrations migrations
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ENVIRONMENT=production \
    FORWARDED_ALLOW_IPS=127.0.0.1
# Files from imported chats; compose mounts the user's FORGE folder here.
RUN mkdir /files && chown forge /files
USER forge
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=4).status == 200 else 1)"]
# --proxy-headers trusts X-Forwarded-For only from FORWARDED_ALLOW_IPS (uvicorn reads the
# variable), so login limits see the real client behind the reverse proxy.
CMD ["uvicorn", "forge_app.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-server-header"]
