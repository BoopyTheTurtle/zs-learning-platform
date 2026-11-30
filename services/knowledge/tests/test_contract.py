"""INT-04 / PRN-02: the app and contracts/knowledge.openapi.yaml expose the same operations."""

import re
from pathlib import Path

import yaml

from app.main import app

CONTRACT = Path(__file__).resolve().parents[3] / "contracts" / "knowledge.openapi.yaml"
METHODS = {"get", "post", "put", "patch", "delete"}
TICKET = re.compile(r"^#\d+$")


def _planned(operation: dict) -> bool:
    # Contract first (docs/WORKFLOW.md): an operation enters the contract before the service
    # serves it. Until then the contract marks it `x-status: planned` and names the ticket that
    # implements it in `x-planned-by`. That ticket removes both lines; if it forgets, the
    # comparison below fails, because the app then has an operation the contract still hides.
    return operation.get("x-status") == "planned"


def operations(spec: dict) -> set[tuple[str, str]]:
    return {
        (method, re.sub(r"\{[^}]+\}", "{}", path))
        for path, item in spec["paths"].items()
        for method in item
        if method in METHODS and not _planned(item[method])
    }


def test_app_matches_contract():
    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    assert operations(app.openapi()) == operations(contract)


def test_planned_operations_name_their_ticket():
    """PRN-02: `x-status` holds `planned` only, and a planned operation names its ticket."""
    contract = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    for path, item in contract["paths"].items():
        for method in METHODS & item.keys():
            operation = item[method]
            if "x-status" not in operation and "x-planned-by" not in operation:
                continue
            assert operation.get("x-status") == "planned", f"{method} {path}"
            assert TICKET.match(str(operation.get("x-planned-by"))), f"{method} {path}"
