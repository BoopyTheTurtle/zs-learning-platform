"""SEC-25, PRN-11, NFR-09: every audit event type a service emits is on core's allow-list, and the
contract names the same list. A new emitter without an entry fails here, not in production."""

import ast
import uuid
from pathlib import Path

import pytest
import yaml

from app.audit_ingest import ACTIONS
from tests.test_audit_events import event, post

ROOT = Path(__file__).resolve().parents[3]
KNOWLEDGE_APP = ROOT / "services" / "knowledge" / "app"
CORE_APP = ROOT / "services" / "core" / "app"
CONTRACT = ROOT / "contracts" / "core.openapi.yaml"
OUTCOME = str(uuid.uuid4())


def _strings(node: ast.AST, names: dict[str, ast.AST]) -> set[str]:
    """The string values an expression can take: a literal, either branch of a conditional, or a
    local name assigned from one."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return {node.value}
    if isinstance(node, ast.IfExp):
        return _strings(node.body, names) | _strings(node.orelse, names)
    if isinstance(node, ast.Name) and node.id in names:
        return _strings(names[node.id], names)
    return set()


def _first_arg_codes(tree: ast.Module, callee: str) -> tuple[set[str], int]:
    """Action codes passed to `callee(...)` as the first argument or `action=`, and the number of
    calls found."""
    codes: set[str] = set()
    calls = 0
    for scope in ast.walk(tree):
        if not isinstance(scope, ast.Module | ast.FunctionDef | ast.AsyncFunctionDef):
            continue
        names = {
            target.id: node.value
            for node in ast.walk(scope)
            if isinstance(node, ast.Assign)
            for target in node.targets
            if isinstance(target, ast.Name)
        }
        for node in ast.walk(scope):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if name != callee:
                continue
            arg = node.args[0] if node.args else None
            for keyword in node.keywords:
                if keyword.arg == "action":
                    arg = keyword.value
            if arg is not None:
                calls += 1
                codes |= _strings(arg, names)
    return codes, calls


def _knowledge_emitted() -> tuple[set[str], int]:
    codes: set[str] = set()
    calls = 0
    for path in KNOWLEDGE_APP.rglob("*.py"):
        found, count = _first_arg_codes(ast.parse(path.read_text(encoding="utf-8")), "AuditEvent")
        codes |= found
        calls += count
    return codes, calls


def _core_written() -> set[str]:
    codes: set[str] = set()
    for path in CORE_APP.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "append"
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "audit"
                and len(node.args) >= 3
            ):
                codes |= _strings(node.args[2], {})
    return codes


def test_sec25_the_scan_finds_the_known_emitters():
    emitted, calls = _knowledge_emitted()

    assert calls >= 8
    assert {"version.upload", "ai.answer", "eval_case.mark", "eval.export"} <= emitted


def test_sec25_every_event_type_knowledge_emits_is_on_the_allow_list():
    emitted, _ = _knowledge_emitted()

    assert emitted - set(ACTIONS) == set()


def test_prn11_core_writes_its_own_decisions_and_the_sink_refuses_to_claim_them():
    own = _core_written()

    assert {"ai.switch", "user.access"} <= own
    assert own & set(ACTIONS) == set()


def test_nfr09_the_contract_enumerates_the_allow_list_exactly():
    spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    enum = spec["components"]["schemas"]["ServiceAuditEvent"]["properties"]["action"]["enum"]

    assert set(enum) == set(ACTIONS)


@pytest.mark.parametrize(
    ("action", "detail"),
    [
        ("eval_case.mark", {"eval_case": True}),
        ("eval_case.unmark", {"eval_case": False}),
        ("eval.export", {"cases": 12, "clearance": "internal"}),
        ("document.audience", {"added": ["grp-a", "grp-b"], "removed": []}),
        ("search.query", {"results": 0, "mode": "keyword"}),
    ],
)
def test_prn11_the_knowledge_token_records_the_new_event_types(db_app, action, detail):
    target = "eval-export" if action == "eval.export" else OUTCOME
    response = post(db_app, event(action, detail, target=target))

    assert response.status_code == 201


@pytest.mark.parametrize(
    ("action", "detail"),
    [
        ("eval_case.mark", {"eval_case": "yes"}),
        ("eval_case.mark", {"eval_case": True, "question": "a learner's free text"}),
        ("eval.export", {"cases": -1, "clearance": "internal"}),
        ("eval.export", {"cases": 3, "clearance": "secret"}),
        ("document.audience", {"added": ["a b"], "removed": []}),
        ("document.audience", {"added": ["g"] * 51, "removed": []}),
        ("search.query", {"results": 1, "mode": "fuzzy"}),
        ("search.query", {"results": 1, "mode": "hybrid", "query": "what is a rifle"}),
    ],
)
def test_sec25_the_new_event_types_take_codes_and_counts_only(db_app, action, detail):
    assert post(db_app, event(action, detail)).status_code == 422
