# Contributing to Companion-AI Core

Please read [AGENTS.md](AGENTS.md) before modifying code or opening a Pull Request.

## Guidelines

1. **Preserve core invariants:** Keep SQLite as the durable source of truth, store structured `(subject, predicate, value)` rows with `source_text` provenance, and never delete superseded facts.
2. **Protect boundaries:** Keep user messages isolated in `<user_message>`, retrieved memories serialized in `<memories_json>`, and `MemoryStore` write-gates intact.
3. **Test requirements:**
   - Contradiction changes require deterministic unit tests.
   - Persistence changes require restart tests across fresh `MemoryStore` / `ConversationHistory` instances.
   - Always use `tmp_path` in tests so no `.sqlite` artifacts remain in the repository.
4. **Run checks locally before pushing:**
   ```bash
   python -m pytest tests/ -v
   python -m eval.run_evals
   ```
5. **Commit & PR style:** Use [Conventional Commits](https://www.conventionalcommits.org/) (`fix(scope):`, `feat(scope):`, `test:`, `docs:`) and complete `.github/PULL_REQUEST_TEMPLATE.md`.
