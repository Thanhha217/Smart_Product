// @vitest-environment jsdom
// Find page, T18b: a typed query asks db-search to widen too few exact matches (relax=true); when it
// did (understood.relaxed), the page says what it shows instead and which words were not found, in
// English and Vietnamese, and the "Remove …" buttons of the exact search still work.
// The API replies below are minimal stand-ins for GET /api/search (shape only, no real figures).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import SearchResults from "../../../SearchResults";
import { relaxedNoticeLines } from "../RelaxedNotice";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const ITEM = { product_id: "1", name: "Watch Test Series 1", display_name: "Watch Test Series 1", category: "smartwatches",
               price_vnd: null, co2e_kg: null, platform: "Shop", product_url: "https://example.invalid/1" };
const SOME_WORDS = { rule: "some_words", exact_total: 0, min_exact: 10, matched: ["series"], matched_in_name: ["series"],
                     spec_row: false, unmatched: ["10"] };

let calls;
let searchReply;
const reply = (body) => Promise.resolve(new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } }));

beforeEach(() => {
  calls = [];
  searchReply = () => ({
    query: "apple watch series 10", total: 1, page: 1, page_size: 24, items: [ITEM], facets: {},
    understood: { category: "smartwatches", brand: "Apple", min_price: null, max_price: null, eco: false,
                  terms: ["series", "10"], ignored: [], accessory: false, relaxed: SOME_WORDS },
    relaxations: [{ drop: "term", value: "10", count: 1 }],
  });
  vi.stubGlobal("matchMedia", (q) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("fetch", vi.fn((url) => {
    const u = new URL(url, "http://x");
    calls.push(u);
    if (u.pathname === "/api/categories") return reply({ categories: [] });
    if (u.pathname === "/api/search") return reply(searchReply(u));
    return reply({});
  }));
});

let container;
let root;
const settle = () => act(async () => { for (let i = 0; i < 6; i += 1) await new Promise((r) => setTimeout(r, 0)); });
const mount = async (url) => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => root.render(
    <MemoryRouter initialEntries={[url]}>
      <LanguageProvider><Routes><Route path="*" element={<SearchResults />} /></Routes></LanguageProvider>
    </MemoryRouter>));
  await settle();
};
const notice = () => container.querySelector('[data-testid="relaxed-notice"]');

afterEach(() => {
  if (root) act(() => root.unmount());
  container?.remove();
  root = null; container = null;
  localStorage.clear();
  vi.unstubAllGlobals();
});

describe("relaxedNoticeLines", () => {
  it("is empty when nothing was widened", () => {
    expect(relaxedNoticeLines(null)).toEqual([]);
    expect(relaxedNoticeLines({})).toEqual([]);
  });
  it("says how many exact matches there were, what is shown and what was not found", () => {
    const keys = relaxedNoticeLines(SOME_WORDS, { q: "x", scope: "Watches" }).map(([k]) => k);
    expect(keys).toEqual(["search.relaxed.noExact", "search.relaxed.someWords", "search.relaxed.found", "search.relaxed.notFound"]);
    const few = relaxedNoticeLines({ ...SOME_WORDS, exact_total: 3 }, { q: "x" });
    expect(few[0]).toEqual(["search.relaxed.fewExact", { n: 3, q: "x" }]);
    expect(relaxedNoticeLines({ ...SOME_WORDS, exact_total: 1 }, { q: "x" })[0]).toEqual(["search.relaxed.fewExactOne", { q: "x" }]);
  });
  it("names the spec-table rule and the whole-category fallback", () => {
    const spec = relaxedNoticeLines({ rule: "some_words", exact_total: 0, matched: ["huyet", "ap"], matched_in_name: [], spec_row: true, unmatched: [] }, { q: "x", scope: "Watches" });
    expect(spec[1]).toEqual(["search.relaxed.specRow", { scope: "Watches", words: "“huyet”, “ap”" }]);
    const none = relaxedNoticeLines({ rule: "no_words", exact_total: 0, matched: [], unmatched: ["dung", "luong"] }, { q: "x", scope: "Phones", ignored: ["chinh hang"] });
    expect(none.map(([k]) => k)).toEqual(["search.relaxed.noExact", "search.relaxed.noWords", "search.relaxed.notFound", "search.relaxed.ignored"]);
  });
});

describe("Find page with a widened search", () => {
  it("asks db-search to widen typed words, and only typed words", async () => {
    await mount("/search?lang=en&q=apple+watch+series+10");
    const s = calls.find((u) => u.pathname === "/api/search");
    expect(s.searchParams.get("relax")).toBe("true");
    act(() => root.unmount()); container.remove(); root = null;
    calls = [];
    await mount("/search?lang=en&category=laptops");
    expect(calls.find((u) => u.pathname === "/api/search").searchParams.get("relax")).toBe(null);
  });

  it("shows the notice in English with the words not found, and keeps the Remove buttons working", async () => {
    await mount("/search?lang=en&q=apple+watch+series+10");
    const text = notice().textContent;
    expect(text).toContain("No product name contains every word of “apple watch series 10”.");
    expect(text).toContain("Showing results for");
    expect(text).toContain("Apple");
    expect(text).toContain("No exact match for “10”.");
    const btn = [...notice().querySelectorAll("button")].find((b) => b.textContent.includes("“10”"));
    expect(btn).toBeTruthy();
    calls = [];
    await act(async () => { btn.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
    await settle();
    const next = calls.find((u) => u.pathname === "/api/search");
    expect(next.searchParams.get("q")).toBe("apple watch series");
  });

  it("shows the notice in Vietnamese", async () => {
    localStorage.setItem("spf.lang.v3", "vi");   // the language the visitor chose (LanguageContext)
    await mount("/search?lang=vi&q=apple+watch+series+10");
    const text = notice().textContent;
    expect(text).toContain("Không có tên sản phẩm nào chứa đủ mọi từ");
    expect(text).toContain("Không có kết quả khớp cho “10”.");
  });

  it("shows no notice when every word matched", async () => {
    searchReply = () => ({ total: 1, page: 1, page_size: 24, items: [ITEM], facets: {}, relaxations: [],
                           understood: { category: "smartwatches", terms: ["series"], relaxed: null } });
    await mount("/search?lang=en&q=watch+series");
    expect(notice()).toBe(null);
  });
});
