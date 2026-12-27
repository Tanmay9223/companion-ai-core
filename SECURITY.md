# Security Policy

## Scope & Guardrail Boundaries

`companion-ai-core` persists structured conversational memories in SQLite and enforces persona and prompt-injection boundaries:

- **Credential Protection:** Never commit `.env` files, LLM API keys (`GOOGLE_API_KEY`, `OPENAI_API_KEY`), personal SQLite databases (`*.sqlite`), or `companion.log`.
- **Prompt-Injection Boundaries:** `MemoryExtractor` (`app/extractor.py`) isolates untrusted input inside `<user_message>` tags, and `build_system_prompt()` (`app/cli.py`) injects retrieved memories inside read-only `<memories_json>` delimiters.
- **Write-Gates:** `ExtractedMemory` (`app/schema.py`) validates non-blank bounded inputs and allowed `memory_type` values; `MemoryStore` (`app/memory_store.py`) blocks writes targeting canonical `companion`/`syra` invariants (`blocked_persona_invariant`) and low-confidence extractions (`blocked_low_confidence`).
- **Persona Drift Check:** `LLMAdapter.generate_response()` detects generic AI boilerplate and performs a constrained retry/fallback.

## Reporting a Vulnerability

Please **do not** disclose security vulnerabilities, leaked credentials, or exploit payloads in public issues or pull requests. Report security issues privately via GitHub Security Advisories for this repository with reproduction steps on `main`.
