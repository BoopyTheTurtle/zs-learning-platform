"""Who reaches a document's content: clearance and audience (DOC-06, SEC-03, spec #215, #252).

A caller reaches a document when both hold:

- Clearance: the classification is at or below the caller's `clearance`.
- Audience: the document's audience is empty, or it holds one of the caller's `groups`, or the
  caller created the document, or the caller is a content owner or an administrator (a human,
  never a service principal), who manage documents. A service principal has no groups and
  reaches only documents with an empty audience.

`reach` builds that predicate, and every statement in this service that returns document content
carries it: search (both rankers, the unit pass, the detail fetch, and the list of titles a
question may name), neighbours, chunks read again by ID, the document and version reads behind
every document, version, page, PDF, chunk, and original route, page text, the chunk list, and the
documents a refusal count names. Outside the predicate a document is missing: the same 404, no
entry in a list, no passage in a search or an answer.

The audience half reads the view `document_reach`, which the read-only AI role may read, so the
same predicate works on the chunk view and on the base tables. It reads the audience at the time
of the statement: a change applies at the next request, with nothing to re-index.
"""

from dataclasses import dataclass

from app.identity import CLEARANCES, Principal

# Content owners and administrators manage documents; the audience does not bind them.
UNBOUND_ROLES = frozenset({"content_owner", "admin"})


@dataclass(frozen=True)
class Reach:
    """A SQL condition and its bind parameters. The parameter names start with `reach_`, so they
    never clash with a statement's own."""

    sql: str
    params: dict


def visible_classifications(clearance: str) -> list[str]:
    """Classifications a caller with this clearance may see: the levels at or below it."""
    return list(CLEARANCES[: CLEARANCES.index(clearance) + 1])


def unbound(principal: Principal) -> bool:
    """Whether the audience leaves this caller unbound: a human content owner or administrator."""
    return not principal.is_service and bool(principal.roles & UNBOUND_ROLES)


def reach(
    principal: Principal,
    *,
    document: str = "document_id",
    classification: str = "classification",
) -> Reach:
    """The access predicate for a row that names a document (`document`, an SQL expression for its
    ID) and carries a classification (`classification`). Use it in every statement that returns
    document content; `tests/test_audience.py` fails for a route that leaves it out."""
    if principal.clearance not in CLEARANCES:
        return Reach("FALSE", {})
    clearance = f"{classification} = ANY(:reach_classes)"
    params: dict = {"reach_classes": visible_classifications(principal.clearance)}
    if unbound(principal):
        return Reach(clearance, params)
    who = ["cardinality(r.audience) = 0"]
    if principal.groups:
        who.append("r.audience && CAST(:reach_groups AS text[])")
        params["reach_groups"] = list(principal.groups)
    if not principal.is_service:
        who.append("r.created_by = :reach_sub")
        params["reach_sub"] = principal.sub
    audience = (
        f"{document} IN (SELECT r.document_id FROM document_reach r WHERE {' OR '.join(who)})"
    )
    return Reach(f"({clearance} AND {audience})", params)
