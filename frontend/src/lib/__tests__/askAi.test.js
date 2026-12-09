// @vitest-environment jsdom
// The chat bubble's session storage and its "open from anywhere" request.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  ASK_AI_EVENT, assistantShareUrl, CHAT_KEY, clearChat, lastAnswered, loadChat, MAX_TURNS, openAskAi, saveChat, takePendingAskAi,
} from "../askAi";

beforeEach(() => { sessionStorage.clear(); takePendingAskAi(); });
afterEach(() => vi.restoreAllMocks());

describe("askAi", () => {
  it("openAskAi sends an event and keeps the request for a bubble that is not listening yet", () => {
    const seen = [];
    const on = (e) => seen.push(e.detail);
    window.addEventListener(ASK_AI_EVENT, on);
    openAskAi("laptop", { send: true });
    window.removeEventListener(ASK_AI_EVENT, on);
    expect(seen).toEqual([{ text: "laptop", send: true, answer: null }]);
    expect(takePendingAskAi()).toEqual({ text: "laptop", send: true, answer: null });
    expect(takePendingAskAi()).toBeNull();
    openAskAi("", { send: true });                       // nothing to send
    expect(takePendingAskAi().send).toBe(false);
  });

  it("saves and loads the conversation; an unfinished question becomes an interrupted one", () => {
    saveChat({ open: true, draft: "x", turns: [{ key: "a", q: "one", status: "ok", id: "1", page: { id: "1" } }, { key: "b", q: "two", status: "loading" }] });
    const c = loadChat();
    expect(c.open).toBe(true);
    expect(c.draft).toBe("x");
    expect(c.turns[1]).toMatchObject({ status: "error", error: "interrupted" });
    saveChat({ turns: [{ key: "h", q: "old", status: "loading", id: "9" }] });
    expect(loadChat().turns[0]).toMatchObject({ status: "ok", id: "9", page: null });
    expect(lastAnswered(c.turns).id).toBe("1");
    clearChat();
    expect(loadChat()).toEqual({ open: false, turns: [], draft: "", followUp: true });
  });

  it("keeps only the last turns, and drops older pages (kept by id) when storage is full", () => {
    const turns = Array.from({ length: MAX_TURNS + 3 }, (_, i) => ({ key: `k${i}`, q: `q${i}`, status: "ok", id: `${i}`, page: { id: `${i}` } }));
    saveChat({ turns });
    expect(JSON.parse(sessionStorage.getItem(CHAT_KEY)).turns).toHaveLength(MAX_TURNS);
    const real = Storage.prototype.setItem;
    let first = true;
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(function (k, v) {
      if (first) { first = false; throw new DOMException("full", "QuotaExceededError"); }
      return real.call(this, k, v);
    });
    expect(saveChat({ turns: turns.slice(0, 4) })).toBe(true);
    const saved = JSON.parse(sessionStorage.getItem(CHAT_KEY)).turns;
    expect(saved.map((t) => t.page)).toEqual([null, null, { id: "2" }, { id: "3" }]);
    expect(saved[0].id).toBe("0");
  });

  it("reads garbage as an empty conversation and builds the share link", () => {
    sessionStorage.setItem(CHAT_KEY, "{not json");
    expect(loadChat().turns).toEqual([]);
    expect(assistantShareUrl("ab c", "https://x.test")).toBe("https://x.test/assistant/ab%20c");
  });
});
