# Companion-AI Core Loop: Memory, Guardrails & Evaluation

A conversational AI companion (`Syra`) with persistent structured SQLite memory, deterministic contradiction supersession, canonical persona protection, runtime prompt/write guardrails, and an automated test & evaluation suite.

## How to Run

### Option A — Local Python (no API key needed for tests & evals)

```bash
pip install -r requirements.txt

# Run all 60 unit & integration tests (offline, isolated tmp_path SQLite DBs)
python -m pytest tests/ -v

# Run the evaluation harness (7 scenarios, 72 assertions)
python -m eval.run_evals

# Optional: interactive CLI chat (copy .env.example → .env and add GOOGLE_API_KEY or OPENAI_API_KEY)
cp .env.example .env
python -m app
```

### Option B — Docker

```bash
./run.sh        # Start interactive companion CLI
./run_tests.sh  # Build image & run pytest tests/ -v
./run_evals.sh  # Build image & run eval.run_evals
```

## Runtime Guardrails

- **Schema Validation (`app/schema.py`):** Enforces non-blank bounded strings for `subject`, `predicate`, and `value`, and restricts `memory_type` to allowed categories (`identity`, `relationship`, `employment`, `preference`, `plan`, `goal`, `event`, `interest`).
- **Persona & Confidence Write-Gates (`app/memory_store.py`):** Allows writes only for subject `user` or `user.*` (rejecting all other subjects with `blocked_persona_invariant`) and drops low-confidence extractions below `0.5` (`blocked_low_confidence`).
- **Prompt-Injection Boundaries (`app/extractor.py`, `app/cli.py`):** Separates extraction instructions (`system`/`system_instruction`) from untrusted `<user_message>` payloads and wraps retrieved memories inside read-only `<memories_json>` blocks.
- **Post-Generation Persona Check (`app/llm_adapter.py`):** Detects generic AI boilerplate (`"As an AI language model..."`), runs one constrained retry, and falls back cleanly in character if drift persists.

## Debugging & Inspection

1. **`companion.log` (or `LOG_PATH`):** Created on startup with mode `0600` using a rotating file handler. By default it logs only counts, statuses, and errors; set `LOG_CONTENT=1` only when intentionally debugging message content, retrieved memories, system prompts, replies, or extracted facts.
2. **`/debug` Command:** Toggles live console printing of retrieved context and memory statuses (`new`, `duplicate`, `superseded`, `blocked_*`).
3. **`/memories` & `/history` Commands:** Inspect active vs. historical/superseded/expired SQLite rows (`python -m app.inspect_memory` inspects offline).

## Architecture Decisions

```text
User Input → Retrieve Active Memories → Build Prompt (Persona + <memories_json> + History) → LLM → Persona Guard → Response
                                                                                                         ↓
                                                                  Extract (<user_message>) → Write-Gates & Supersession → SQLite
```

| Decision | Why |
|---|---|
| **SQLite** over Postgres/Vector DB | Zero infrastructure, transactional, inspectable; structured rows enable deterministic contradiction handling. |
| **Structured facts** `(subject, predicate, value)` | Exact matching (`strip().lower()` for duplicates; same `(subject, predicate)` + new value → `superseded`). |
| **Persona from immutable YAML** | Loaded fresh from `config/persona.yaml` (safe `{}` fallback on non-dict/invalid YAML) plus `MemoryStore` write-gates. |
| **Tokenized keyword + importance + recency retrieval** | Regex word-boundary tokenization ignores query punctuation, skips `NULL` text, and balances importance vs. age. |
| **Pydantic-validated extraction** | Enforces typed `(subject, predicate, value, memory_type, importance, confidence)` before persistence. |

## Verification, CI & Known Limitations

- **CI (`.github/workflows/ci.yml`):** Runs `python -m pytest tests/ -v` (**60 tests**) and `python -m eval.run_evals` (**7/7 scenarios, 72/72 assertions**) on every push and pull request to `main`.
- **Known Limitations:** Retrieval remains lexical/keyword-based (`"automobile"` vs `"car"`), entity normalization relies on LLM extraction consistency, and decay is time-based (`plan` and `event` rows older than `max_age_days`). See [KNOWN_LIMITATIONS.md](KNOWN_LIMITATIONS.md) for details and [AGENTS.md](AGENTS.md) for contributor invariants.
