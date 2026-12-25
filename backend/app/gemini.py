"""Single provider boundary. Only sanitized errors and accounting leave this module."""

from contextvars import ContextVar
from contextlib import contextmanager
import math
import logging
import time
from .config import settings as cfg


class ServiceError(Exception):
    def __init__(self, detail, status=503):
        super().__init__(detail)
        self.status = status


meter = ContextVar("meter", default=None)


@contextmanager
def accounting():
    calls = []
    reset = meter.set(calls)
    try:
        yield calls
    finally:
        meter.reset(reset)


def record(kind, model, usage):
    incoming = getattr(usage, "prompt_token_count", None)
    total = getattr(usage, "total_token_count", None)
    if kind == "embedding" and incoming is None:
        incoming = total
    outgoing = (
        0
        if kind == "embedding"
        else (
            max(0, total - incoming)
            if incoming is not None and total is not None
            else getattr(usage, "candidates_token_count", None)
        )
    )
    a, b = (
        (cfg.embedding_usd_per_million, 0)
        if kind == "embedding"
        else (cfg.input_usd_per_million, cfg.output_usd_per_million)
    )
    cost = (
        None
        if None in (incoming, outgoing, a, b)
        else round((incoming * a + outgoing * b) / 1e6, 10)
    )
    calls = meter.get()
    if calls is not None:
        calls.append(
            dict(
                operation=kind,
                model=model,
                input_tokens=incoming,
                output_tokens=outgoing,
                total_tokens=total,
                estimated_usd=cost,
            )
        )


def safe_error(exc):
    import httpx
    import httpx2

    code = getattr(exc, "code", None)
    if code == 429:
        return ServiceError(
            "Gemini rate limit or quota exceeded. Check the quota before retrying.", 429
        )
    if code in (408, 504) or isinstance(exc, (TimeoutError, httpx.TimeoutException, httpx2.TimeoutException)):
        return ServiceError("Gemini timed out. Try again.", 504)
    if code in (400, 401, 403, 404):
        return ServiceError(
            "Gemini rejected the request. Check model access and credentials.", 502
        )
    return ServiceError("Gemini is unavailable. Try again later.", 502)


def call(kind, model, fn):
    if not cfg.gemini_api_key or not model:
        raise ServiceError("Gemini credentials or model missing.")
    from google import genai
    from google.genai import types

    for attempt in range(2):
        try:
            with genai.Client(
                api_key=cfg.gemini_api_key,
                http_options=types.HttpOptions(
                    timeout=90000, retry_options=types.HttpRetryOptions(attempts=1)
                ),
            ) as client:
                result = fn(client, types)
            break
        except Exception as exc:
            code = getattr(exc, "code", None)
            logging.warning(
                "Gemini %s failed (%s, code %s, attempt %s)",
                kind,
                type(exc).__name__,
                code,
                attempt + 1,
            )
            if attempt == 0 and (code in (502, 503) or safe_error(exc).status == 504):
                time.sleep(2)
                continue
            raise safe_error(exc) from None
    record(kind, model, getattr(result, "usage_metadata", None))
    return result


def embed(texts):
    result = call(
        "embedding",
        cfg.embedding_model,
        lambda client, t: client.models.embed_content(
            model=cfg.embedding_model,
            contents=[t.Content(parts=[t.Part.from_text(text=text)]) for text in texts],
        ),
    )
    vectors = [e.values for e in result.embeddings or []]
    if len(vectors) != len(texts) or any(
        not v or not all(map(math.isfinite, v)) or not any(v) for v in vectors
    ):
        raise ServiceError("Gemini returned incomplete embeddings.", 502)
    return vectors


def generate(system, data, schema, kind="generation"):
    result = call(
        kind,
        cfg.generation_model,
        lambda client, t: client.models.generate_content(
            model=cfg.generation_model,
            contents=data,
            config=t.GenerateContentConfig(
                system_instruction=system,
                response_mime_type="application/json",
                response_json_schema=schema.model_json_schema(),
                max_output_tokens=4096,
            ),
        ),
    )
    try:
        return schema.model_validate_json(result.text)
    except (ValueError, TypeError):
        raise ServiceError("Gemini response could not be validated.", 502) from None
