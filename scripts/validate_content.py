"""Check the files under content/ (CNT-01, CNT-03, LRN-10).

Fails on a missing source, a bad ID, a term missing from glossary.yaml, an approved item that
still holds a placeholder, and every other rule in services/core/app/content_format.py.
That module is the one definition of the format; core's loader uses it too.

Needs PyYAML and Pydantic. Run without installing anything:

    uv run --with pyyaml --with pydantic python scripts/validate_content.py [content-dir]
"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "services" / "core"))

from app.content_format import errors, validate_directory  # noqa: E402


def main(argv: list[str]) -> int:
    root = Path(argv[1]) if len(argv) > 1 else ROOT / "content"
    cs, issues = validate_directory(root)
    for issue in issues:
        print(issue)
    failed = errors(issues)
    print(
        f"content check: {len(cs.lessons)} lessons, {len(cs.questions)} questions, "
        f"{len(cs.glossary)} terms; {len(failed)} errors, {len(issues) - len(failed)} warnings"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
