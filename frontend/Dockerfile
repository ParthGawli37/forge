# syntax=docker/dockerfile:1
# Production image for the FORGE web app: the built PWA served by Caddy, which also proxies
# /api/ to the backend (ADR 0028). Build from frontend/:  docker build -t forge-web frontend

FROM node:22-slim AS build
WORKDIR /app
ENV COREPACK_ENABLE_DOWNLOAD_PROMPT=0
COPY package.json pnpm-lock.yaml ./
# Optional build secret "ca": a corporate proxy's CA certificate for the downloads.
RUN --mount=type=secret,id=ca \
    if [ -f /run/secrets/ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/ca; fi; \
    corepack enable && pnpm install --frozen-lockfile
COPY . .
RUN pnpm build

FROM caddy:2-alpine
COPY Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv
EXPOSE 80 443
