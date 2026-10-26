"""Egress policy: which data classifications may reach which kind of provider (SEC-08)."""

CLASSIFICATIONS = ("public", "internal", "restricted")

# Locality of the provider -> classifications allowed to reach it.
ALLOWED: dict[str, frozenset[str]] = {
    "local": frozenset({"public", "internal", "restricted"}),
    "private_cloud": frozenset({"public", "internal"}),
    "public_cloud": frozenset({"public"}),
}


def normalize_classification(raw: str | None) -> str:
    """Unknown or missing classification fails safe to the most restrictive level."""
    value = (raw or "restricted").strip().lower()
    return value if value in CLASSIFICATIONS else "restricted"


def is_allowed(locality: str, classification: str) -> bool:
    return classification in ALLOWED.get(locality, frozenset())
