import fnmatch
from pathlib import Path


def _is_dockerignored(rel_path: str, patterns: list[str]) -> bool:
    """Evaluate .dockerignore glob rules against a POSIX relative path."""
    parts = rel_path.split("/")
    ignored = False
    for raw in patterns:
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        negated = line.startswith("!")
        pat = line[1:] if negated else line
        pat = pat.lstrip("/")
        matched = False
        if pat.startswith("**/"):
            sub = pat[3:]
            matched = any(
                fnmatch.fnmatch("/".join(parts[i:j]), sub)
                for i in range(len(parts))
                for j in range(i + 1, len(parts) + 1)
            )
        else:
            matched = fnmatch.fnmatch(rel_path, pat) or fnmatch.fnmatch(parts[0], pat)
        if matched:
            ignored = not negated
    return ignored


def test_dockerignore_excludes_nested_secrets_logs_and_databases():
    patterns = Path(".dockerignore").read_text().splitlines()
    for sensitive in (
        "data/memory.sqlite",
        "data/eval.sqlite3",
        "nested/app.sqlite",
        "companion.log",
        "logs/companion.log",
        ".env",
        ".env.local",
        "config/.env.production",
        "app/__pycache__/cli.cpython-312.pyc",
        ".pytest_cache/README.md",
    ):
        assert _is_dockerignored(sensitive, patterns), f"{sensitive} is NOT ignored by .dockerignore"

    for needed in ("app/cli.py", "config/persona.yaml", "requirements.txt", "README.md"):
        assert not _is_dockerignored(needed, patterns), f"{needed} was wrongly ignored"
