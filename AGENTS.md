# AGENTS.md — Companion-AI Development Guide

Guidelines for contributors and AI coding agents working in `companion-ai-core`.

## Project Goal

Build a companion-style conversational AI (`Syra`) with a durable, inspectable SQLite memory subsystem, deterministic contradiction supersession, runtime safety/persona guardrails, and reproducible evaluation.

## Repository Map

| Path | Responsibility |
|---|---|
| `app/cli.py` | Interactive CLI loop, slash commands (`/memories`, `/history`, `/debug`, `/help`, `/exit`), `build_system_prompt()` |
| `app/persona_manager.py` | Loads immutable `config/persona.yaml` (safe non-dict fallback) into the system prompt header |
| `app/schema.py` | Pydantic `ExtractedMemory` and `ExtractionResult` contracts (length, non-blank, `MemoryType` constraints) |
| `app/extractor.py` | Structured fact extraction (`OpenAI` / `Gemini`) isolating user input in `<user_message>` |
| `app/memory_store.py` | SQLite persistence, duplicate/contradiction supersession, decay, write-gates (`blocked_persona_invariant`, `blocked_low_confidence`) |
| `app/retriever.py` | Regex-tokenized keyword + importance + recency retrieval over `active` memories |
| `app/conversation_history.py` | Sliding-window turn persistence in SQLite (`conversation_turns`) across restarts |
| `app/llm_adapter.py` | `OpenAI`/`Gemini` response generation + post-generation persona-break retry/fallback |
| `app/init_db.py` | Idempotent SQLite schema initialization (`memories`, `conversation_turns`) |
| `app/inspect_memory.py` | Read-only SQLite inspector CLI (`active`, `superseded`, `expired`, recent turns) |
| `config/persona.yaml` | Canonical, immutable persona traits, stable opinions, style guidelines, and invariants |
| `eval/` | Deterministic synthetic scenarios (`scenarios.py`), scoring (`scoring.py`), runner (`run_evals.py`) |
| `tests/` | Unit/integration test suite (`60` tests) using isolated `tmp_path` SQLite DBs |

## Source-of-Truth Docs

- System lifecycle & schema: [ARCHITECTURE.md](ARCHITECTURE.md)
- Memory semantics: [MEMORY_DESIGN.md](MEMORY_DESIGN.md)
- Persona definition: [config/persona.yaml](config/persona.yaml) and [PERSONA_DESIGN.md](PERSONA_DESIGN.md)
- Architecture decisions: [DECISIONS.md](DECISIONS.md)
- Known gaps: [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md)

## Architectural & Guardrail Invariants

1. **SQLite Is the Source of Truth:** Do not introduce external databases (Postgres, Pinecone) without explicit approval.
2. **Structured Memory & Historical Retention:** Store facts as `(subject, predicate, value, status)`; mark contradicted facts `superseded` with `supersedes_id` instead of deleting them, and preserve `source_text` provenance.
3. **Canonical Persona & Write-Gate Protection:**
   - `config/persona.yaml` always outranks conversation history.
   - `MemoryStore` allows writes only for subject `user` or `user.*` (returning `blocked_persona_invariant` for all other subjects) and drops speculative facts below `min_confidence` (`0.5`, `blocked_low_confidence`).
4. **Prompt-Injection Boundaries:**
   - `MemoryExtractor` keeps extraction rules in the `system` / `system_instruction` role and wraps untrusted user text inside `<user_message>...</user_message>`.
   - `app/cli.py::build_system_prompt()` serializes retrieved memories inside `<memories_json>...</memories_json>` as read-only data, never raw system instructions.
5. **Post-Generation Persona Guard:** `LLMAdapter.generate_response()` checks replies for generic AI disclaimers, runs one constrained retry, and falls back in-character if drift persists.
6. **Timezone-Aware Timestamps:** Always use `datetime.now(datetime.UTC)` — never deprecated `datetime.utcnow()`.

## Essential Commands

```bash
# Run unit + isolated eval tests locally (no API keys required)
python -m pytest tests/ -v

# Run standalone evaluation harness
python -m eval.run_evals

# Inspect stored SQLite memories and turns
python -m app.inspect_memory

# Run via Docker
./run_tests.sh
./run_evals.sh
./run.sh
```

## Coding & Testing Rules

- Prefer small, inspectable modules over heavy abstractions.
- Every contradiction-related change requires deterministic unit tests.
- Every persistence change requires restart testing across fresh `MemoryStore` / `ConversationHistory` instances.
- Always isolate DB tests with `tmp_path` — never leave `.sqlite` files in the repository root.
- Do not add UI layers or store raw full chat history as long-term memory.
- Never commit `.env` files, API keys, or local machine paths.
