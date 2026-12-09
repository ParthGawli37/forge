# ADR 0039: The model form fills itself and lists the provider's models live

- Status: Accepted
- Date: 2026-12-09
- Builds on: ADR 0021 (BYOK providers)

## Context

Connecting a model meant typing a name, an address and an exact model id. Parth asked that
choosing a provider fill everything but the key and model, and that entering the key turn the
model field into a list of the models that key can use, for every provider.

## Decision

1. **Server-side listing.** `POST /w/{id}/providers/models` takes `kind`, an optional
   `base_url` and the key, calls the provider's list-models endpoint from the server and returns
   sorted, de-duplicated ids. The key reaches only FORGE's own API (as when saving), is not
   stored, not logged, and is replaced by `[key]` if a provider echoes it in an error. The browser
   never calls a provider.
2. **Same guards as saving.** Owners only, the per-user model-call rate limit, the SSRF
   destination check, and a `base_url` is ignored for fixed-address providers, so a key can't be
   aimed at another host.
3. **Refusals are data.** A provider refusal returns `ok: false` with the reason; the form shows
   it and keeps a typed model field, so a provider without a usable list still works.
4. **Provider quirks:** Anthropic is asked for `limit=1000` (its default page is 20); Gemini's
   `models/` prefix is dropped because its chat endpoint takes the bare id.
5. **Form:** name and address follow the provider until edited (the address is read-only where
   fixed); the list is fetched 600 ms after typing stops, once the key has 8+ characters (Ollama
   and custom servers list without a key). Long lists get a filter box. "Type a model id" stays
   available.

## Consequences

Fewer typos and no hunting for model ids. Each listing counts toward the model-call limit.
