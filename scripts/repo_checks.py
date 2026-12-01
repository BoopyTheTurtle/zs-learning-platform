"""Repo-wide rules that no single service test can see. Stdlib only.

- no .env file is tracked by git
- requirements.csv is well-formed with unique IDs
- no vendor AI SDK is imported outside ai-gateway providers (PRN-01)
- every service has a matching contract file (PRN-02)
- core and knowledge each have exactly one alembic migration head
- every setting of a service appears in .env.example and in a compose file, or is allow-listed
"""

import ast
import csv
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VENDOR_IMPORT = re.compile(
    r"^\s*(import|from)\s+(openai|anthropic|google\.generativeai|cohere|mistralai|ollama)\b", re.M
)
VENDOR_JS = re.compile(r"from\s+['\"](openai|@anthropic-ai/[^'\"]+|ollama|cohere-ai)['\"]")
PROVIDERS = ROOT / "services" / "ai-gateway" / "app" / "providers"

# Model provenance (ADR-0013): names of excluded families may appear only where we record exclusions.
EXCLUDED_MODEL_NAMES = re.compile(
    r"\b(?:qwen|deepseek|chatglm|internlm|baichuan|gigachat|yandexgpt|baai)\w*"
    r"|\bbge-(?:m3|large|base|small|reranker)\w*"
    r"|\bminimax-\w+|\bmoonshot ai\b|\bkimi[- ]?k\d",
    re.I,
)
PROVENANCE_EXEMPT = {
    "docs/models/register.md",
    "docs/adr/0013-model-provenance.md",
    "scripts/repo_checks.py",
}
SKIPPED_SUFFIXES = {".lock", ".json", ".pptx", ".png", ".svg"}


def tracked_files() -> list[Path]:
    out = subprocess.run(
        ["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout
    return [ROOT / line for line in out.splitlines() if line]


def migration_heads(versions: Path) -> list[str]:
    """Revisions that no other revision names as its parent. Stdlib stand-in for `alembic heads`."""
    revisions: set[str] = set()
    parents: set[str] = set()
    for path in sorted(versions.glob("*.py")):
        values: dict[str, object] = {}
        for node in ast.parse(path.read_text(encoding="utf-8")).body:
            target, value = None, None
            if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
                target, value = node.targets[0].id, node.value
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value:
                target, value = node.target.id, node.value
            if target in ("revision", "down_revision"):
                values[target] = ast.literal_eval(value)
        if "revision" not in values:
            continue
        revisions.add(str(values["revision"]))
        down = values.get("down_revision")
        parents.update([down] if isinstance(down, str) else down or [])
    return sorted(revisions - parents)


# Settings that an operator never sets: compose fixes them, an overlay owns them, or a test does.
INTERNAL_SETTINGS = {
    "CORE_DATABASE_URL",  # compose builds the connection strings from the DB passwords
    "CORE_MIGRATION_DATABASE_URL",
    "CORE_KNOWLEDGE_URL",  # service addresses are compose's
    "CORE_GATEWAY_URL",
    "CORE_LTI_DEV_PLATFORM_INTERNAL_URL",  # the stand-in platform's own loopback address
    "KNOWLEDGE_ENV",  # all three services take CORE_ENV
    "GATEWAY_ENV",
    "KNOWLEDGE_DATABASE_URL_RW",
    "KNOWLEDGE_DATABASE_URL_AI_RO",
    "KNOWLEDGE_GATEWAY_URL",
    "KNOWLEDGE_CORE_URL",
    "KNOWLEDGE_AUDIT_SINK",
    "KNOWLEDGE_BLOB_DIR",  # the volume's mount point
    "KNOWLEDGE_QUERY_CLASSIFICATION",  # only the showcase overlay sets it (ADR-0014)
    "KNOWLEDGE_ANSWER_REASONING_EFFORT",  # the showcase overlay's
}
CONFIGS = {"core": "CORE_", "knowledge": "KNOWLEDGE_", "ai-gateway": "GATEWAY_"}


def setting_names(config: Path, prefix: str) -> list[str]:
    """Environment names of the fields of `Settings`, read from the source (stdlib only)."""
    names = []
    for node in ast.parse(config.read_text(encoding="utf-8")).body:
        if not (isinstance(node, ast.ClassDef) and node.name == "Settings"):
            continue
        for item in node.body:
            if isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                alias = None
                if isinstance(item.value, ast.Call):
                    for kw in item.value.keywords:
                        if kw.arg == "validation_alias" and isinstance(kw.value, ast.Constant):
                            alias = kw.value.value
                names.append(alias or prefix + item.target.id.upper())
    return names


def unpassed_settings() -> list[str]:
    """Settings that a service reads but .env.example or compose leaves out."""
    example = (ROOT / ".env.example").read_text(encoding="utf-8")
    compose = "".join(p.read_text(encoding="utf-8") for p in ROOT.glob("docker-compose*.yml"))
    errors = []
    for service, prefix in CONFIGS.items():
        for name in setting_names(ROOT / "services" / service / "app" / "config.py", prefix):
            if name in INTERNAL_SETTINGS:
                continue
            if not re.search(rf"^#?\s*{name}=", example, re.M):
                errors.append(f"{service}: setting {name} is missing from .env.example")
            if name not in compose:
                errors.append(f"{service}: setting {name} is not passed in any compose file")
    return errors


def main() -> int:
    errors: list[str] = []
    files = tracked_files()

    for path in files:
        name = path.name
        if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
            errors.append(f"tracked secret file: {path.relative_to(ROOT)}")

    with open(ROOT / "docs" / "spec" / "requirements.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.reader(f))
    width = len(rows[0])
    ids = [r[0] for r in rows[1:]]
    errors += [f"requirements.csv: bad column count in {r[0]}" for r in rows[1:] if len(r) != width]
    errors += [f"requirements.csv: duplicate id {i}" for i in sorted(set(ids)) if ids.count(i) > 1]

    for path in files:
        if path.suffix in {".py", ".ts", ".tsx"} and PROVIDERS not in path.parents:
            text = path.read_text(encoding="utf-8", errors="ignore")
            pattern = VENDOR_IMPORT if path.suffix == ".py" else VENDOR_JS
            if pattern.search(text):
                errors.append(f"vendor SDK import outside providers: {path.relative_to(ROOT)}")

    for path in files:
        rel = path.relative_to(ROOT).as_posix()
        if rel in PROVENANCE_EXEMPT or path.suffix in SKIPPED_SUFFIXES or not path.is_file():
            continue
        if EXCLUDED_MODEL_NAMES.search(path.read_text(encoding="utf-8", errors="ignore")):
            errors.append(f"excluded-origin model name outside the register: {rel}")

    for service in ("core", "knowledge", "ai-gateway"):
        if not (ROOT / "contracts" / f"{service}.openapi.yaml").exists():
            errors.append(f"missing contract for {service}")

    for service in ("core", "knowledge"):
        heads = migration_heads(ROOT / "services" / service / "migrations" / "versions")
        if len(heads) != 1:
            errors.append(
                f"{service}: {len(heads)} alembic heads ({', '.join(heads) or 'none'}); "
                "update from main and add a merge revision (alembic merge)"
            )

    errors += unpassed_settings()

    for e in errors:
        print("FAIL:", e)
    print("repo checks:", "FAILED" if errors else "ok")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
