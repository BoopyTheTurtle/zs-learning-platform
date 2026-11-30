import hashlib
import json
import logging
import sys
import time
import uuid
from contextlib import asynccontextmanager
from typing import Annotated, Any

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.exception_handlers import (
    http_exception_handler,
    request_validation_exception_handler,
)
from fastapi.exceptions import RequestValidationError

from app.answer import NoAnswerText, normalize_chat, reasoning_tokens
from app.config import Settings, get_settings
from app.identity import Principal, get_principal
from app.policy import is_allowed, normalize_classification
from app.providers import build_provider
from app.providers.base import Provider, rejection_reason
from app.schemas import ChatRequest, EmbeddingRequest

audit = logging.getLogger("audit")
if not audit.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    audit.addHandler(handler)
    audit.setLevel(logging.INFO)


@asynccontextmanager
async def lifespan(_: FastAPI):
    get_settings()  # refuse to start with unsafe settings outside dev
    yield


app = FastAPI(title="ai-gateway", version="0.1.0", lifespan=lifespan)

_provider: Provider | None = None


def get_provider(settings: Annotated[Settings, Depends(get_settings)]) -> Provider:
    global _provider
    if _provider is None:
        _provider = build_provider(settings)
    return _provider


def _refuse_caller(request: Request, principal: Principal, reason: str) -> HTTPException:
    """Log who was refused and why (SEC-09). The record holds the subject, never the token."""
    audit.info(
        json.dumps(
            {
                "event": "ai_refusal",
                "caller": principal.sub,
                "reason": reason,
                "path": request.url.path,
            },
            ensure_ascii=False,
        )
    )
    return HTTPException(status_code=403, detail=reason)


def get_caller(request: Request, settings: Annotated[Settings, Depends(get_settings)]) -> Principal:
    """The gateway serves listed services only (SEC-08): the token, then the role, then the list."""
    principal = get_principal(request, settings)
    if "service" not in principal.roles:
        raise _refuse_caller(request, principal, "caller lacks the service role")
    if principal.sub not in settings.caller_list:
        raise _refuse_caller(request, principal, "caller is not in GATEWAY_ALLOWED_CALLERS")
    return principal


@app.exception_handler(RequestValidationError)
async def check_the_caller_before_the_body(request: Request, exc: RequestValidationError):
    """A body that is not JSON fails before the route's dependencies run. The contract's order
    still holds: a bad token or a refused caller answers first, then the body's shape (422)."""
    settings = app.dependency_overrides.get(get_settings, get_settings)()
    try:
        get_caller(request, settings)
    except HTTPException as refusal:
        return await http_exception_handler(request, refusal)
    return await request_validation_exception_handler(request, exc)


def _enforce_policy(settings: Settings, classification: str) -> None:
    if not is_allowed(settings.provider_locality, classification):
        raise HTTPException(
            status_code=403,
            detail=f"classification '{classification}' may not reach a "
            f"'{settings.provider_locality}' provider",
        )


def _label(response: Response, settings: Settings) -> None:
    """Tell every caller where the answer came from, so the UI can label a hosted showcase."""
    response.headers["X-AI-Locality"] = settings.provider_locality
    response.headers["X-AI-Showcase"] = "true" if _is_showcase(settings) else "false"


def _label_model(
    response: Response, settings: Settings, result: dict[str, Any], requested: str
) -> None:
    """Name the model and setup that answered, so a caller can audit them (SEC-10)."""
    response.headers["X-AI-Model"] = str(result.get("model") or requested)
    response.headers["X-AI-Model-Version"] = settings.config_version


def _is_showcase(settings: Settings) -> bool:
    return settings.provider != "mock" and settings.provider_locality != "local"


def _fingerprint(prompt_text: str, classification: str) -> str | None:
    """A hash of the prompt for public payloads only. A learner's free text rides in a prompt whose
    other parts are known, so the hash of a short answer could be guessed back (SEC-23)."""
    if classification != "public":
        return None
    return hashlib.sha256(prompt_text.encode()).hexdigest()


def _audit(**fields: Any) -> None:
    audit.info(json.dumps({"event": "ai_request", **fields}, ensure_ascii=False))


async def _call(
    kind: str,
    payload: dict[str, Any],
    prompt_text: str,
    principal: Principal,
    settings: Settings,
    provider: Provider,
    classification: str,
) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        result = await getattr(provider, kind)(payload)
    except httpx.TimeoutException as exc:
        raise HTTPException(
            status_code=504, detail=f"provider timed out ({type(exc).__name__})"
        ) from exc
    except httpx.HTTPStatusError as exc:
        detail = f"provider error: HTTP {exc.response.status_code}"
        if reason := rejection_reason(exc.response):
            detail += f": {reason}"
        raise HTTPException(status_code=502, detail=detail) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502, detail=f"provider error: {type(exc).__name__}"
        ) from exc
    finish_reason = None
    if kind == "chat":
        choices = result.get("choices") or [{}]
        finish_reason = choices[0].get("finish_reason")
        try:
            result = normalize_chat(result)
        except NoAnswerText as exc:
            detail = "provider returned no answer text"
            if exc.finish_reason == "length":
                detail += (
                    " (the token budget was used up, often by reasoning: "
                    "raise max_tokens or lower reasoning_effort)"
                )
            raise HTTPException(status_code=502, detail=detail) from exc
    usage = result.get("usage", {})
    _audit(
        request_id=str(uuid.uuid4()),
        caller=principal.sub,
        kind=kind,
        provider=provider.name,
        locality=settings.provider_locality,
        showcase=_is_showcase(settings),
        model=payload["model"],
        config_version=settings.config_version,
        classification=classification,
        prompt_tokens=usage.get("prompt_tokens"),
        completion_tokens=usage.get("completion_tokens"),
        reasoning_tokens=reasoning_tokens(result),
        finish_reason=finish_reason,
        latency_ms=round((time.perf_counter() - started) * 1000),
        prompt_sha256=_fingerprint(prompt_text, classification),
    )
    return result


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/v1/models")
def models(
    settings: Annotated[Settings, Depends(get_settings)],
    _: Annotated[Principal, Depends(get_caller)],
) -> dict[str, Any]:
    return {
        "provider": settings.provider,
        "locality": settings.provider_locality,
        "showcase": _is_showcase(settings),
        "chat_model": settings.chat_model,
        "embedding_model": settings.embedding_model,
        "config_version": settings.config_version,
    }


@app.post("/v1/chat/completions")
async def chat_completions(
    body: ChatRequest,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    provider: Annotated[Provider, Depends(get_provider)],
    principal: Annotated[Principal, Depends(get_caller)],
    x_data_classification: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    classification = normalize_classification(x_data_classification)
    _enforce_policy(settings, classification)
    # Only the configured, registered model runs (ADR-0013). The reason never echoes the name.
    if body.model is not None and body.model != settings.chat_model:
        raise HTTPException(
            status_code=400, detail="model is not the configured chat model (GATEWAY_CHAT_MODEL)"
        )
    if (body.max_tokens or 0) > settings.max_tokens_per_request:
        raise HTTPException(
            status_code=400,
            detail="max_tokens is above the limit (GATEWAY_MAX_TOKENS_PER_REQUEST)",
        )
    payload = body.model_dump(exclude_none=True)
    payload.setdefault("model", settings.chat_model)
    # No caller may ask for unbounded generation (NFR-10): the configured limit is the default.
    payload["max_tokens"] = body.max_tokens or settings.max_tokens_per_request
    if "reasoning_effort" not in payload and settings.reasoning_effort:
        payload["reasoning_effort"] = settings.reasoning_effort
    prompt = "\n".join(m.content for m in body.messages)
    _label(response, settings)
    result = await _call("chat", payload, prompt, principal, settings, provider, classification)
    _label_model(response, settings, result, payload["model"])
    return result


@app.post("/v1/embeddings")
async def embeddings(
    body: EmbeddingRequest,
    response: Response,
    settings: Annotated[Settings, Depends(get_settings)],
    provider: Annotated[Provider, Depends(get_provider)],
    principal: Annotated[Principal, Depends(get_caller)],
    x_data_classification: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    classification = normalize_classification(x_data_classification)
    _enforce_policy(settings, classification)
    if body.model is not None and body.model != settings.embedding_model:
        raise HTTPException(
            status_code=400,
            detail="model is not the configured embedding model (GATEWAY_EMBEDDING_MODEL)",
        )
    payload = body.model_dump(exclude_none=True)
    payload.setdefault("model", settings.embedding_model)
    text = body.input if isinstance(body.input, str) else "\n".join(body.input)
    _label(response, settings)
    result = await _call("embeddings", payload, text, principal, settings, provider, classification)
    _label_model(response, settings, result, payload["model"])
    return result
