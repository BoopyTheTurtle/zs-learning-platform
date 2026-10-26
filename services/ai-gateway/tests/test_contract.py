"""INT-04 / PRN-02: the app and contracts/ai-gateway.openapi.yaml expose the same operations."""

import re
from pathlib import Path

import yaml

from app.main import app

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "ai-gateway.openapi.yaml"
METHODS = {"get", "post", "put", "patch", "delete"}


def operations(spec: dict) -> set[tuple[str, str]]:
    return {
        (method, re.sub(r"\{[^}]+\}", "{}", path))
        for path, item in spec["paths"].items()
        for method in item
        if method in METHODS
    }


def test_app_matches_contract():
    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    assert operations(app.openapi()) == operations(contract)
