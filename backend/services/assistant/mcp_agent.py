"""The chatbot's tool calls: the LLM (OpenAI function calling) uses the read-only tools of the existing
CarbonSense MCP server (backend/services/mcp-server) through the official MCP Python SDK client
(`mcp.Client`, streamable HTTP). No tool is reimplemented here.

Flow of one question (pages.build_page):
1. tool round: the model receives the question and the MCP tools, and calls the ones it needs (parallel
   calls allowed). Every call goes to the MCP server; the result returned to the model is a compact list
   (product_id, price, category) built from the tool's structured content.
2. the product ids the tools returned join the server's structured retrieval (pages.retrieve), which checks
   each against the database (category, price band, needs) and orders them; nothing the model says is a
   product fact.
3. page round: in the same conversation the model receives the server's candidates and placeholders and
   returns the page layout + texts with placeholders only (assistant_llm.PAGE_SCHEMA, checked by
   page_spec.fill_text: a hand-written digit deletes the sentence).

Tools offered: search_products, compare_products, get_product_co2, explain_co2_method (read-only).
create_test_order is never offered (orders are created by the shopper on the web). search_products is
always called with create_page = false (no page inside a page), catalogue = true (price / category filtered
in the database when the semantic results do not fill the list) and limit = 10; those three arguments are
hidden from the model.
Bounds: ASSISTANT_MCP_MAX_ROUNDS tool rounds (default 1), ASSISTANT_MCP_MAX_CALLS tool calls per question
(default 4), ASSISTANT_MCP_TIMEOUT_S per MCP request (default 10 s), ASSISTANT_MCP_DEADLINE_S for the whole
tool phase (default 40 s). The agent runs only when ASSISTANT_MCP_URL is set and the provider is OpenAI;
otherwise (or on any error) the page uses the plan + structured retrieval path as before.
"""
from __future__ import annotations

import asyncio
import copy
import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Callable

import llm_provider

MCP_URL = os.environ.get("ASSISTANT_MCP_URL", "").strip()
MAX_ROUNDS = int(os.environ.get("ASSISTANT_MCP_MAX_ROUNDS", "1"))
MAX_CALLS = int(os.environ.get("ASSISTANT_MCP_MAX_CALLS", "4"))
TIMEOUT_S = float(os.environ.get("ASSISTANT_MCP_TIMEOUT_S", "10"))
DEADLINE_S = float(os.environ.get("ASSISTANT_MCP_DEADLINE_S", "40"))

ALLOWED = ("search_products", "compare_products", "get_product_co2", "explain_co2_method")
FORCED = {"search_products": {"create_page": False, "catalogue": True, "limit": 10}}

# tool `category` (product.co2e_category words) -> page plan category slug
TOOL_CATEGORY = {"laptop": "laptops", "computer_monitor": "monitors", "monitor": "monitors", "smartphone": "smartphones",
                 "phone": "smartphones", "tablet": "tablets", "smartwatch": "smartwatches", "watch": "smartwatches",
                 "headphone": "headphones", "headphones": "headphones"}

AGENT_SYSTEM = """You are the shopping assistant of CarbonSense AI, a Vietnamese electronics comparison site that shows each
product's lifecycle carbon footprint. The catalogue holds six categories: laptop, computer_monitor, smartphone, tablet,
smartwatch, headphone (no home appliances, TVs or PCs).

Step 1 (tools). Call the CarbonSense tools to find the products that answer the question:
- search_products: query = short Vietnamese product query (type + needs, no price words); category = one of the six
  when the question names it; price bounds from the question's words ("10 triệu" / "10tr" / "10 million" = 10000000):
  "tầm / khoảng / cỡ / around / about X" or a bare amount = a price point: min_price_vnd = 0.8 × X, max_price_vnd =
  1.2 × X (never treat it as a maximum); "dưới / không quá / under / below X" -> max_price_vnd = X; "trên / từ / over /
  at least X" -> min_price_vnd = X; "từ X đến Y" / "X-Y triệu" / "between X and Y" -> both. "rẻ nhất / cao cấp nhất"
  need no bound.
- "so sánh A và B" / "compare A and B": one search_products call per named product (query = the name).
- get_product_co2 / explain_co2_method: only when the question asks how a CO2 figure is obtained.
Call every tool you need in one reply (parallel calls allowed), at most four calls. Do not call a tool the question
does not need; a question outside the six categories needs no tool.

Step 2 (page). The server then checks the tool results against its database and sends you the candidates it kept and
the placeholders; design the result page as described below and answer with the JSON only.

"""


@dataclass
class ToolRun:
    messages: list[dict]
    calls: list[dict] = field(default_factory=list)
    product_ids: list[str] = field(default_factory=list)
    search_args: list[dict] = field(default_factory=list)


def enabled() -> bool:
    return bool(MCP_URL) and llm_provider.provider() == "openai"


def openai_tools(listed: list[Any]) -> list[dict]:
    """MCP tool listing -> OpenAI function tools (allowed tools only, forced arguments hidden)."""
    out = []
    for tool in listed:
        if tool.name not in ALLOWED:
            continue
        schema = copy.deepcopy(getattr(tool, "input_schema", None) or {"type": "object", "properties": {}})
        schema.pop("title", None)
        hidden = FORCED.get(tool.name, {})
        props = schema.setdefault("properties", {})
        for key in hidden:
            props.pop(key, None)
        if "required" in schema:
            schema["required"] = [k for k in schema["required"] if k not in hidden]
        out.append({"type": "function", "function": {"name": tool.name, "description": (tool.description or "")[:600],
                                                     "parameters": schema}})
    return out


def _product_ids(structured: dict | None) -> list[str]:
    s = structured or {}
    products = s.get("products") if isinstance(s.get("products"), list) else []
    if isinstance(s.get("product"), dict):
        products = products + [s["product"]]
    return [str(p["product_id"]) for p in products if isinstance(p, dict) and p.get("product_id")]


def compact(name: str, result: Any) -> str:
    """What the model sees of a tool result: ids, prices, categories (no names, no long texts)."""
    if getattr(result, "is_error", False):
        text = " ".join(getattr(c, "text", "") for c in (result.content or []))[:300]
        return json.dumps({"error": text}, ensure_ascii=False)
    s = getattr(result, "structured_content", None) or {}
    products = (s.get("products") if isinstance(s.get("products"), list) else []) + \
        ([s["product"]] if isinstance(s.get("product"), dict) else [])
    # no names: the page round gets the checked candidates with placeholders; a name copied from here (model
    # numbers are digits) would only get the sentence deleted
    rows = [{"product_id": p.get("product_id"), "price_vnd": p.get("price_vnd"), "category": p.get("category")}
            for p in products if isinstance(p, dict)]
    out: dict[str, Any] = {"tool": name, "products": rows}
    if s.get("notes"):
        out["notes"] = s["notes"]
    if name == "explain_co2_method":
        out["method_page"] = s.get("method_url")
    return json.dumps(out, ensure_ascii=False)


async def _tool_round(question: str, chat: Callable, client_factory: Callable) -> ToolRun:
    async with client_factory() as client:
        listed = (await client.list_tools()).tools
        tools = openai_tools(listed)
        names = {t["function"]["name"] for t in tools}
        run = ToolRun(messages=[{"role": "system", "content": system_prompt()}, {"role": "user", "content": question}])
        for _ in range(max(0, MAX_ROUNDS)):
            message = chat(run.messages, tools)
            calls = list(getattr(message, "tool_calls", None) or [])
            if not calls:
                break
            run.messages.append({"role": "assistant", "content": getattr(message, "content", None), "tool_calls": [
                {"id": c.id, "type": "function", "function": {"name": c.function.name, "arguments": c.function.arguments}}
                for c in calls]})
            for call in calls:
                name = call.function.name
                record: dict[str, Any] = {"name": name}
                try:
                    args = json.loads(call.function.arguments or "{}")
                    if not isinstance(args, dict):
                        args = {}
                except ValueError:
                    args = {}
                record["arguments"] = {k: v for k, v in args.items() if k in ("query", "category", "min_price_vnd",
                                                                             "max_price_vnd", "product_ids", "product_id")}
                if name not in names:
                    content, record["error"] = json.dumps({"error": "tool not available"}), "not_allowed"
                elif len([c for c in run.calls if "skipped" not in c]) >= MAX_CALLS:
                    content, record["skipped"] = json.dumps({"error": "tool call limit reached"}), "limit"
                else:
                    args.update(FORCED.get(name, {}))
                    started = time.monotonic()
                    try:
                        result = await client.call_tool(name, args, read_timeout_seconds=TIMEOUT_S)
                        ids = [] if result.is_error else _product_ids(result.structured_content)
                        record.update(ok=not result.is_error, products=len(ids))
                        run.product_ids += [i for i in ids if i not in run.product_ids]
                        if name == "search_products":
                            run.search_args.append(args)
                        content = compact(name, result)
                    except Exception as error:  # timeout, server gone: the model is told, the page goes on
                        record.update(ok=False, error=error.__class__.__name__)
                        content = json.dumps({"error": "tool unavailable"})
                    record["ms"] = int((time.monotonic() - started) * 1000)
                run.calls.append(record)
                run.messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
        return run


def system_prompt() -> str:
    import assistant_llm
    return AGENT_SYSTEM + assistant_llm.PAGE_SYSTEM   # one fixed prefix for both rounds (prompt caching)


def default_client():
    from mcp import Client
    return Client(MCP_URL, read_timeout_seconds=TIMEOUT_S)


def tool_round(question: str, chat: Callable | None = None, client_factory: Callable | None = None) -> ToolRun:
    """Run the tool round synchronously (build_page runs in a worker thread without an event loop)."""
    chat = chat or llm_provider.chat
    client_factory = client_factory or default_client

    async def bounded():
        return await asyncio.wait_for(_tool_round(question, chat, client_factory), DEADLINE_S)

    return asyncio.run(bounded())


def compose(run: ToolRun, compose_user: str, chat: Callable | None = None) -> dict:
    """Page round: same conversation, the server's candidates and placeholders, JSON layout back (no tools)."""
    import assistant_llm
    chat = chat or llm_provider.chat
    messages = run.messages + [{"role": "user", "content": "Server-checked candidates and placeholders (step 2). "
                                                           "Return the page JSON.\n" + compose_user}]
    message = chat(messages, None, assistant_llm.PAGE_SCHEMA)
    return json.loads(message.content)


def plan_from(question: str, run: ToolRun):
    """Page plan: keywords and price words of the question first (assistant_llm.heuristic_plan), the model's
    search_products arguments fill what the words did not give (category, price bounds)."""
    import assistant_llm
    plan = assistant_llm.heuristic_plan(question)
    for args in run.search_args:
        cat = TOOL_CATEGORY.get(str(args.get("category") or "").strip().lower())
        if plan.category_slug == "other" and cat:
            plan.category_slug = cat
        if plan.budget_max_vnd is None and plan.min_price_vnd is None and plan.price_target_vnd is None:
            lo, hi = args.get("min_price_vnd"), args.get("max_price_vnd")
            plan.min_price_vnd = float(lo) if isinstance(lo, (int, float)) and lo > 0 else None
            plan.budget_max_vnd = float(hi) if isinstance(hi, (int, float)) and hi > 0 else None
        if args.get("query") and plan.search_query == question:
            plan.search_query = str(args["query"])
        break
    return plan
