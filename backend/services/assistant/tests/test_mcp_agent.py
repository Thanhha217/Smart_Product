"""The model calls the MCP server's read-only tools through the official MCP client (mcp.Client). A small
in-process MCP server with the same tool names stands in for backend/services/mcp-server, and a scripted
chat function stands in for the model (no network, no API key)."""
import json
from types import SimpleNamespace

import pytest
from mcp import Client
from mcp.server.mcpserver import MCPServer
from mcp.types import CallToolResult, TextContent

import llm_provider
import mcp_agent
from test_price_retrieve import M, ask, calls, fake_backend, recommended  # noqa: F401  (autouse fixture)

received = []


def tool_result(structured):
    return CallToolResult(content=[TextContent(type="text", text="ok")], structured_content=structured)


def fake_server() -> MCPServer:
    server = MCPServer("fake-carbonsense")

    @server.tool(name="search_products")
    async def search_products(query: str, category: str | None = None, max_price_vnd: float | None = None,
                              limit: int = 5, create_page: bool = False, min_price_vnd: float | None = None,
                              catalogue: bool = False) -> CallToolResult:
        received.append(("search_products", dict(query=query, category=category, min_price_vnd=min_price_vnd,
                                                 max_price_vnd=max_price_vnd, limit=limit, create_page=create_page,
                                                 catalogue=catalogue)))
        # 35 / 36 fit the band; 33 (23.69 M) does not and 41 is a phone: the server must drop both
        return tool_result({"products": [{"product_id": "36", "name": "MacBook Pro 14 M5", "price_vnd": 52_990_000,
                                          "category": "laptop"},
                                         {"product_id": "33", "name": "Asus Vivobook 14", "price_vnd": 23_690_000,
                                          "category": "laptop"},
                                         {"product_id": "41", "name": "Galaxy S25 Ultra", "price_vnd": 31_990_000,
                                          "category": "smartphone"},
                                         {"product_id": "35", "name": "Dell XPS 14", "price_vnd": 49_990_000,
                                          "category": "laptop"}], "notes": []})

    @server.tool(name="get_product_co2")
    async def get_product_co2(product_id: str) -> CallToolResult:
        received.append(("get_product_co2", {"product_id": product_id}))
        return tool_result({"product": {"product_id": product_id, "name": "x", "price_vnd": 1, "category": "laptop"}})

    @server.tool(name="explain_co2_method")
    async def explain_co2_method() -> CallToolResult:
        received.append(("explain_co2_method", {}))
        return tool_result({"method_url": "http://web/method"})

    @server.tool(name="create_test_order")
    async def create_test_order(product_id: str, quantity: int = 1) -> CallToolResult:
        received.append(("create_test_order", {"product_id": product_id}))
        return tool_result({"order": {}})

    return server


def call(cid, name, **args):
    return SimpleNamespace(id=cid, function=SimpleNamespace(name=name, arguments=json.dumps(args)))


class ScriptedChat:
    """Round 1: the given tool calls; page round: a layout with placeholders (and one hand-written number)."""

    def __init__(self, tool_calls):
        self.tool_calls = tool_calls
        self.seen = []

    def __call__(self, messages, tools=None, schema=None, name="page", max_tokens=1500):
        self.seen.append({"messages": [dict(m) for m in messages], "tools": tools, "schema": schema})
        if tools:
            return SimpleNamespace(content=None, tool_calls=self.tool_calls)
        return SimpleNamespace(tool_calls=None, content=json.dumps({
            "summary": "{{p1.name}} giá {{p1.price}}, {{p1.co2e_kg}} kg CO₂e.", "focus_ref": "p1",
            "recommended_refs": ["p1", "p2"], "section_order": ["recommendations", "sources"], "charts": [],
            "why_bullets": ["Rẻ hơn 5 triệu."], "reasons": [{"ref": "p1", "reason": "Gần giá bạn hỏi nhất."}]}))


@pytest.fixture(autouse=True)
def clear():
    received.clear()


def run_round(chat):
    server = fake_server()
    return mcp_agent.tool_round("ta muốn mua laptop tầm 50 triệu", chat=chat, client_factory=lambda: Client(server))


def test_only_read_only_tools_are_offered_and_forced_arguments_are_hidden():
    chat = ScriptedChat([])
    run_round(chat)
    tools = {t["function"]["name"]: t["function"] for t in chat.seen[0]["tools"]}
    assert set(tools) == {"search_products", "get_product_co2", "explain_co2_method"}   # no create_test_order
    props = tools["search_products"]["parameters"]["properties"]
    assert {"query", "category", "min_price_vnd", "max_price_vnd"} <= set(props)
    assert not {"create_page", "catalogue", "limit"} & set(props)
    assert chat.seen[0]["messages"][0]["content"].startswith("You are the shopping assistant of CarbonSense AI")


def test_tool_calls_go_through_the_mcp_client_with_forced_arguments():
    chat = ScriptedChat([call("c1", "search_products", query="laptop", category="laptop", min_price_vnd=40e6,
                              max_price_vnd=60e6, create_page=True),
                         call("c2", "create_test_order", product_id="36")])
    run = run_round(chat)
    assert received == [("search_products", {"query": "laptop", "category": "laptop", "min_price_vnd": 40e6,
                                             "max_price_vnd": 60e6, "limit": 10, "create_page": False,
                                             "catalogue": True})]
    assert run.product_ids == ["36", "33", "41", "35"]
    assert run.calls[0] == {"name": "search_products", "ok": True, "products": 4, "ms": run.calls[0]["ms"],
                            "arguments": {"query": "laptop", "category": "laptop", "min_price_vnd": 40e6,
                                          "max_price_vnd": 60e6}}
    assert run.calls[1]["error"] == "not_allowed"                # never executed
    tool_msgs = [m for m in run.messages if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["c1", "c2"]  # every call gets an answer
    assert json.loads(tool_msgs[0]["content"])["products"][0] == {"product_id": "36", "price_vnd": 52_990_000,
                                                                  "category": "laptop"}   # no name to copy


def test_tool_calls_are_bounded(monkeypatch):
    monkeypatch.setattr(mcp_agent, "MAX_CALLS", 2)
    chat = ScriptedChat([call(f"c{i}", "explain_co2_method") for i in range(5)])
    run = run_round(chat)
    assert len(received) == 2 and sum(1 for c in run.calls if c.get("skipped") == "limit") == 3


def test_plan_from_tool_arguments_fills_what_the_words_do_not_give():
    run = mcp_agent.ToolRun(messages=[], search_args=[{"query": "laptop gaming", "category": "laptop",
                                                       "min_price_vnd": 20e6, "max_price_vnd": 30e6}])
    plan = mcp_agent.plan_from("máy chơi game cho sinh viên", run)
    assert (plan.category_slug, plan.min_price_vnd, plan.budget_max_vnd) == ("laptops", 20e6, 30e6)
    words = mcp_agent.plan_from("laptop tầm 50 triệu", run)          # the question's own words win
    assert (words.price_target_vnd, words.min_price_vnd, words.budget_max_vnd) == (50e6, None, None)


def agent_mode(monkeypatch, chat, server_factory=fake_server):
    monkeypatch.setattr(mcp_agent, "enabled", lambda: True)
    monkeypatch.setattr(llm_provider, "model_label", lambda: "openai:test")
    real_round, real_compose = mcp_agent.tool_round, mcp_agent.compose
    monkeypatch.setattr(mcp_agent, "tool_round", lambda q: real_round(q, chat=chat,
                                                                       client_factory=lambda: Client(server_factory())))
    monkeypatch.setattr(mcp_agent, "compose", lambda run, user: real_compose(run, user, chat=chat))


def test_page_uses_mcp_results_checked_against_the_database(monkeypatch):
    chat = ScriptedChat([call("c1", "search_products", query="laptop", category="laptop",
                              min_price_vnd=40e6, max_price_vnd=60e6)])
    agent_mode(monkeypatch, chat)
    page = ask("ta muốn mua laptop tầm 50 triệu")
    assert recommended(page) == ["35", "36"]
    assert page["meta"]["model"] == "openai:test"
    assert [t["name"] for t in page["meta"]["tools"]] == ["search_products"]
    assert set(page["meta"]["mcp_matched"]) == {"35", "36"}          # 33 (out of band) and 41 (phone) dropped
    assert "33" not in page["products"] and "41" not in page["products"]
    assert page["summary"].startswith("Có 4 laptop khớp yêu cầu")     # server sentence first
    assert "Laptop Dell XPS 14 giá 49.990.000 đ" in page["summary"]
    assert page["meta"]["number_check_failures"] == 1                 # "Rẻ hơn 5 triệu." deleted
    page_round = chat.seen[-1]
    assert page_round["schema"] is not None and page_round["tools"] is None
    assert page_round["messages"][0] == chat.seen[0]["messages"][0]  # same fixed system prompt (caching)
    understood = json.loads(page_round["messages"][-1]["content"].split("\n", 1)[1])["understood"]
    assert understood["price_band"]["pct"] == 20 and understood["price"]["target_vnd"] == 50 * M


def test_mcp_failure_falls_back_to_the_structured_path(monkeypatch):
    def broken():
        raise ConnectionError("mcp-server down")
    agent_mode(monkeypatch, ScriptedChat([]), server_factory=broken)
    page = ask("ta muốn mua laptop tầm 50 triệu")
    assert recommended(page) == ["35", "36", "34"]
    assert page["meta"]["mcp_error"] and page["meta"]["tools"] == []
    assert page["meta"]["model"] == "rule-based"


def test_agent_is_off_without_url_or_openai(monkeypatch):
    monkeypatch.setattr(mcp_agent, "MCP_URL", "")
    assert not mcp_agent.enabled()
    monkeypatch.setattr(mcp_agent, "MCP_URL", "http://mcp-server:8100/mcp")
    monkeypatch.setattr(llm_provider, "provider", lambda: "anthropic")
    assert not mcp_agent.enabled()
    monkeypatch.setattr(llm_provider, "provider", lambda: "openai")
    assert mcp_agent.enabled()
