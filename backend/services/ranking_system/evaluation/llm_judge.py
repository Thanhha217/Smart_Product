"""Paid-LLM relevance judge (advisor requirement #3, T2 step 2).

Every (query, product) pair gets a label 0..3 plus a short rationale.

Provider (JUDGE_PROVIDER):
    openai     (default) Responses API, structured output; model JUDGE_MODEL, default gpt-5-2025-08-07
    anthropic  Messages API; model JUDGE_MODEL, default claude-opus-5-5

Judgements are cached in a JSONL file keyed by (prompt version, model, query, normalised
product name, price). Duplicate listings of the same product therefore cost one call, and the
labels survive the database de-duplication (T4), which changes product ids but not names.
Every row stores the token usage of its call so the real cost can be reported.
"""

from __future__ import annotations

import hashlib
import json
import os
import threading
from pathlib import Path

from pydantic import BaseModel, Field

JUDGE_PROVIDER = os.environ.get("JUDGE_PROVIDER", "openai")
_DEFAULT_MODEL = {"openai": "gpt-5-2025-08-07", "anthropic": "claude-opus-5-5"}
JUDGE_MODEL = os.environ.get("JUDGE_MODEL", _DEFAULT_MODEL.get(JUDGE_PROVIDER, ""))
JUDGE_EFFORT = os.environ.get("JUDGE_EFFORT", "medium")
PROMPT_VERSION = "v2"

SYSTEM_PROMPT = """You are an expert relevance assessor for a Vietnamese e-commerce product search engine.
Given a user query (usually Vietnamese) and ONE candidate product, grade how well the product satisfies the query.

Scale:
3 = perfect: the product is exactly what the user asked for (right type, and brand/model/price/feature constraints satisfied)
2 = relevant: right product type, but misses a secondary constraint (e.g. brand, budget, size, feature)
1 = marginal: related product (accessory, different but adjacent type) that a user would rarely want
0 = irrelevant: wrong product type or unusable listing (price 0, broken/used when user asked new...)

Judge only from the information given. Do not reward the product for being cheap or eco-friendly unless the query asks for it.
Answer in JSON with fields: label (0-3 integer) and rationale (one short sentence in English)."""


class Judgement(BaseModel):
    label: int = Field(ge=0, le=3)
    rationale: str


_SCHEMA = {
    "type": "object",
    "properties": {
        "label": {"type": "integer", "enum": [0, 1, 2, 3]},
        "rationale": {"type": "string"},
    },
    "required": ["label", "rationale"],
    "additionalProperties": False,
}


class NotCached(Exception):
    """A pair has no cached judgement and paid calls are not allowed."""


def _norm(name: str | None) -> str:
    return " ".join((name or "").lower().split())


def _product_text(product: dict) -> str:
    fields = [
        ("Name", product.get("name")),
        ("Category", product.get("category")),
        ("Platform", product.get("platform")),
        ("Price (VND)", product.get("final_price")),
        ("Rating (0-1)", product.get("product_rating")),
        ("Reviews", product.get("review_count")),
        ("Description", (product.get("description") or "")[:600]),
    ]
    return "\n".join(f"{k}: {v}" for k, v in fields if v not in (None, ""))


def _user_text(query: str, product: dict) -> str:
    return f"Query: {query}\n\nCandidate product:\n{_product_text(product)}"


def _cache_key(query: str, product: dict, model: str = JUDGE_MODEL) -> str:
    raw = f"{PROMPT_VERSION}|{model}|{query}|{_norm(product.get('name'))}|{product.get('final_price')}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _call_openai(client, query: str, product: dict) -> tuple[Judgement, str, dict]:
    response = client.responses.create(
        model=JUDGE_MODEL,
        instructions=SYSTEM_PROMPT,
        input=_user_text(query, product),
        reasoning={"effort": JUDGE_EFFORT},
        text={"format": {"type": "json_schema", "name": "relevance_judgement", "schema": _SCHEMA, "strict": True}},
    )
    if not response.output_text:
        raise RuntimeError(f"Judge returned no text for {query!r} / {product.get('product_id')}")
    usage = response.usage
    in_details = getattr(usage, "input_tokens_details", None)
    out_details = getattr(usage, "output_tokens_details", None)
    tokens = {
        "input_tokens": usage.input_tokens,
        "cached_input_tokens": getattr(in_details, "cached_tokens", 0) or 0,
        "output_tokens": usage.output_tokens,
        "reasoning_tokens": getattr(out_details, "reasoning_tokens", 0) or 0,
    }
    return Judgement.model_validate_json(response.output_text), response.model, tokens


def _call_anthropic(client, query: str, product: dict) -> tuple[Judgement, str, dict]:
    response = client.beta.messages.create(
        model=JUDGE_MODEL,
        max_tokens=2048,
        # Stable system prompt first so it is cached across thousands of calls.
        system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": _user_text(query, product)}],
        output_config={"effort": JUDGE_EFFORT, "format": {"type": "json_schema", "schema": _SCHEMA}},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
    )
    if response.stop_reason == "refusal":
        raise RuntimeError(f"Judge refused for query {query!r} / product {product.get('product_id')}")
    text = next(b.text for b in response.content if b.type == "text")
    usage = response.usage
    tokens = {k: getattr(usage, k, 0) or 0 for k in
              ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")}
    return Judgement.model_validate_json(text), response.model, tokens


class LLMJudge:
    def __init__(self, cache_path: Path, client=None, paid: bool = True):
        self.paid = paid
        self._client = client
        self.cache_path = cache_path
        self.cache: dict[str, dict] = {}
        self._lock = threading.Lock()
        if cache_path.exists():
            for line in cache_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    row = json.loads(line)
                    self.cache[row["key"]] = row

    @property
    def client(self):
        if self._client is None:
            if JUDGE_PROVIDER == "anthropic":
                import anthropic
                self._client = anthropic.Anthropic()
            else:
                import openai
                self._client = openai.OpenAI()
        return self._client

    def key(self, query: str, product: dict) -> str:
        return _cache_key(query, product)

    def is_cached(self, query: str, product: dict) -> bool:
        return self.key(query, product) in self.cache

    def judge(self, query: str, product: dict) -> Judgement:
        key = self.key(query, product)
        if key in self.cache:
            return Judgement(label=self.cache[key]["label"], rationale=self.cache[key]["rationale"])
        if not self.paid:
            raise NotCached(f"{query!r} / {product.get('product_id')}")

        call = _call_anthropic if JUDGE_PROVIDER == "anthropic" else _call_openai
        judgement, model, tokens = call(self.client, query, product)
        row = {"key": key, "query": query, "product_id": product.get("product_id"),
               "name": product.get("name"), "final_price": product.get("final_price"),
               "label": judgement.label, "rationale": judgement.rationale,
               "provider": JUDGE_PROVIDER, "model": model, "effort": JUDGE_EFFORT, "usage": tokens}
        with self._lock:
            self.cache[key] = row
            with self.cache_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
        return judgement
