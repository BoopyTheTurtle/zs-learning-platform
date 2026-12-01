"""Routes of the LTI 1.3 tool (#257): login initiation, launch, session exchange, our key set.

None of those four takes a bearer token: the platform's signed id token is the credential. With
no registration configured every `/v1/lti` route answers 404 `lti_disabled` and writes nothing.

Two routes take our own session: the deep-linking response (#259) and an instructor's view of
grade return (#260).
"""

from typing import Annotated, Literal
from urllib.parse import parse_qs
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection

from app import lti, lti_deep_link, lti_grades, lti_keys
from app.config import Settings, get_settings
from app.deps import get_conn
from app.errors import DomainError
from app.identity import Principal, require_roles
from app.visibility import instructed_group

router = APIRouter()

MAX_FORM_BYTES = 256 * 1024
FORM = "application/x-www-form-urlencoded"


def lti_settings(settings: Annotated[Settings, Depends(get_settings)]) -> Settings:
    if not settings.lti_registrations:
        raise DomainError(404, "lti_disabled", "LTI is not configured")
    return settings


async def form_fields(request: Request) -> dict[str, str]:
    """The fields of a form post. Read by hand: the platform's form is the only one core takes."""
    if not request.headers.get("content-type", "").lower().startswith(FORM):
        return {}
    body = await request.body()
    if len(body) > MAX_FORM_BYTES:
        return {}
    fields = parse_qs(body.decode("utf-8", errors="replace"))
    return {name: values[0] for name, values in fields.items()}


LtiSettings = Annotated[Settings, Depends(lti_settings)]
Conn = Annotated[Connection, Depends(get_conn)]
Form = Annotated[dict[str, str], Depends(form_fields)]


class SessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=20, max_length=200)


class DeepLinkItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The contract's `LtiTarget`, checked by `lti.parse_target` as a launch checks it.
    target: dict[str, str]
    title: str | None = Field(default=None, min_length=1, max_length=200)


class DeepLinkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    deep_link_id: UUID
    items: list[DeepLinkItem] = Field(min_length=1, max_length=20)


def _refused(conn: Connection, refusal: lti.Refusal) -> JSONResponse:
    """Audit the refusal and answer its code. The route returns, so the entry commits."""
    lti.record_refusal(conn, refusal)
    return JSONResponse(
        status_code=refusal.status_code,
        content={"detail": "the launch was refused", "code": refusal.code},
    )


def _login(conn: Connection, settings: Settings, params: dict[str, str]) -> Response:
    try:
        redirect = lti.start_login(conn, settings, params)
    except lti.Refusal as refusal:
        return _refused(conn, refusal)
    response = RedirectResponse(redirect.location, status_code=302)
    # The cookie binds the state to this browser. `Partitioned` lets it live inside the
    # platform's frame.
    response.headers.append(
        "set-cookie",
        f"{lti.state_cookie_name(redirect.state)}={redirect.state}; Max-Age={lti.STATE_TTL_S}; "
        "Path=/; Secure; HttpOnly; SameSite=None; Partitioned",
    )
    return response


@router.get("/v1/lti/login")
def login_by_query(request: Request, settings: LtiSettings, conn: Conn) -> Response:
    return _login(conn, settings, dict(request.query_params))


@router.post("/v1/lti/login")
def login_by_form(fields: Form, settings: LtiSettings, conn: Conn) -> Response:
    return _login(conn, settings, fields)


@router.post("/v1/lti/launch")
def launch(
    request: Request,
    fields: Form,
    settings: LtiSettings,
    conn: Conn,
    fetcher: Annotated[lti_keys.KeySetFetcher, Depends(lti_keys.get_key_set_fetcher)],
) -> Response:
    state = fields.get("state")
    try:
        location = lti.accept_launch(
            conn,
            settings,
            fetcher,
            id_token=fields.get("id_token"),
            state=state,
            cookies=request.cookies,
        )
    except lti.Refusal as refusal:
        return _refused(conn, refusal)
    response = RedirectResponse(location, status_code=303)
    response.headers.append(
        "set-cookie",
        f"{lti.state_cookie_name(state)}=; Max-Age=0; "
        "Path=/; Secure; HttpOnly; SameSite=None; Partitioned",
    )
    return response


@router.post("/v1/lti/session")
def session(body: SessionRequest, settings: LtiSettings, conn: Conn) -> Response:
    try:
        return JSONResponse(lti.open_session(conn, settings, body.code))
    except lti.Refusal as refusal:
        return _refused(conn, refusal)


@router.get("/v1/lti/jwks")
def jwks(settings: LtiSettings) -> Response:
    return JSONResponse(
        lti_keys.our_key_set(settings), headers={"Cache-Control": "public, max-age=300"}
    )


@router.post("/v1/lti/deep-link-response")
def deep_link_response(
    body: DeepLinkRequest,
    settings: LtiSettings,
    conn: Conn,
    principal: Annotated[Principal, Depends(require_roles("instructor", "content_owner"))],
) -> dict[str, str]:
    """The signed answer to the caller's deep-linking request (#259)."""
    items = [item.model_dump() for item in body.items]
    return lti_deep_link.respond(conn, settings, principal, str(body.deep_link_id), items)


@router.get("/v1/groups/{group_id}/lti/grade-posts")
def grade_posts(
    group_id: Annotated[str, Depends(instructed_group)],
    conn: Conn,
    state: Annotated[Literal["pending", "sent", "failed"] | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
) -> list[dict]:
    """What core posted, or still has to post, to the platform's gradebook for one group (#260).
    It reads the outbox and calls no platform."""
    return lti_grades.posts_of_group(conn, group_id, state, limit)
