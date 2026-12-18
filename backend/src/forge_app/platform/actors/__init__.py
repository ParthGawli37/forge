"""AI actors and their access tokens (ADR 0040).

An actor is a non-human collaborator in a workspace: an LLM client (Claude, GPT, Gemini), an
agent (Sentinel, custom agents) or a service. Each has its own name, provider and tokens, so
every action it takes through the external API is attributed to it and to the person
responsible for it. Humans stay users with memberships.
"""
