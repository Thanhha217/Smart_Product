// @vitest-environment jsdom
// The Ask AI chat bubble: the answer is shown inside the window (no move to /assistant/:id),
// follow-ups append below with the previous answer as parent_id, the conversation survives page
// changes, and every entry point opens the window instead of the old page.
//
// The assistant answers are REAL staging answers (rule-based mode, no LLM key on staging),
// captured 09/12/2026 00:20 (UTC+7) and served through a stubbed fetch so the real api client runs:
//   curl -s -X POST http://100.76.168.97:18000/api/assistant -H 'Content-Type: application/json' \
//        -d '{"message":"A laptop under 20 million VND for studying, with low CO2","lang":"en"}'
//        > fixtures/assistant_laptop_en.json
//   curl -s -X POST http://100.76.168.97:18000/api/assistant -H 'Content-Type: application/json' \
//        -d '{"message":"cheaper, under 15 million","lang":"en","parent_id":"130986c5-6cba-464c-b769-319345d18237"}'
//        > fixtures/assistant_followup_en.json
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { Link, MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import { GlobalAskAi } from "../AskAiDock";
import { CHAT_KEY, openAskAi } from "../../../../lib/askAi";
import Assistant from "../../../Assistant";
import Co2BookModal from "../../story/Co2BookModal";
import ASK from "./fixtures/assistant_laptop_en.json";
import FOLLOW from "./fixtures/assistant_followup_en.json";
import CO2 from "../../story/__tests__/fixtures/co2_fpt_laptop_75.json";
import RELATED from "../../story/__tests__/fixtures/related_fpt_laptop_75.json";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const recName = (res, i = 0) => {
  const rec = res.page.sections.find((s) => s.type === "recommendations");
  return res.page.products[rec.product_ids[i]];
};

let posts;
let failNext;
const reply = (body, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
let phone = false;
beforeEach(() => {
  posts = [];
  failNext = false;
  phone = false;
  sessionStorage.clear();
  localStorage.clear();
  // desktop unless a test says otherwise; the Flipbook asks for a wide screen (min-width)
  vi.stubGlobal("matchMedia", (query) => ({ matches: query.includes("max-width") ? phone : true, media: query, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("fetch", vi.fn((url, init = {}) => {
    const path = new URL(url, "http://x").pathname;
    if (path === "/api/assistant" && init.method === "POST") {
      const body = JSON.parse(init.body);
      posts.push(body);
      if (failNext) { failNext = false; return reply({ detail: "down" }, 502); }
      return reply(body.parent_id ? FOLLOW : ASK);
    }
    if (path === `/api/assistant/${ASK.id}`) return reply({ id: ASK.id, page: ASK.page });
    if (path === "/api/products/75/co2") return reply(CO2);
    if (path === "/api/products/75/related") return reply(RELATED);
    return reply({ detail: "not in this test" }, 404);
  }));
});

let container;
let root;
let where;
function Where() { const l = useLocation(); where = l.pathname + l.search; return null; }
function Pages() {
  return (
    <Routes>
      <Route path="/assistant" element={<Assistant />} />
      <Route path="*" element={<div><Link to="/product/790" id="go-product">product</Link><Link to="/method" id="go-method">method</Link></div>} />
    </Routes>
  );
}
const mount = async (at = "/search", extra = null) => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => root.render(
    <MemoryRouter initialEntries={[at]}>
      <LanguageProvider><Where /><Pages />{extra}<GlobalAskAi /></LanguageProvider>
    </MemoryRouter>));
};
const unmount = () => { if (root) { act(() => root.unmount()); container.remove(); root = null; } };
const settle = async (n = 3) => { for (let i = 0; i < n; i += 1) await act(async () => { await new Promise((r) => setTimeout(r, 0)); }); };
const dialog = () => document.querySelector('[role="dialog"][aria-labelledby="ask-ai-title"]');
const bubble = () => container.querySelector('button[aria-haspopup="dialog"][aria-label="Ask AI"]');
const box = () => document.getElementById("ask-ai-text");
const type = async (text) => {
  const el = box();
  const setter = Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set;
  await act(async () => { setter.call(el, text); el.dispatchEvent(new Event("input", { bubbles: true })); });
};
const sendBtn = () => dialog().querySelector('button[type="submit"]');
const click = async (el) => { await act(async () => { el.click(); }); };
const ask = async (text) => { await type(text); await click(sendBtn()); await settle(); };

afterEach(() => { unmount(); document.body.style.overflow = ""; vi.unstubAllGlobals(); });

describe("Ask AI chat window", () => {
  it("opens from the bubble with starter questions, and Escape closes it", async () => {
    await mount("/method");
    expect(dialog()).toBeNull();
    await click(bubble());
    expect(dialog()).not.toBeNull();
    expect(dialog().textContent).toContain("Try an example");
    expect(dialog().textContent).toContain("Or build the request in a few taps");
    await act(async () => { window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })); });
    expect(dialog()).toBeNull();
  });

  it("shows the answer inside the window and stays on the page", async () => {
    await mount("/method");
    await click(bubble());
    await ask(ASK.page.query);
    expect(where).toBe("/method");                             // no move to /assistant/:id
    expect(posts).toEqual([{ message: ASK.page.query, lang: "en", parent_id: null }]);
    const answer = dialog().querySelector('[data-testid="chat-answer"]');
    expect(answer.textContent).toContain(ASK.page.summary);
    const best = recName(ASK);
    expect(answer.textContent).toContain(best.name);
    // the kg shown is the product row's co2e_kg, formatted, never recomputed
    expect(answer.textContent).toContain(`${best.co2e_kg} kg CO₂e`);
    expect(answer.querySelector(`a[href="/product/${best.product_id}"]`)).not.toBeNull();
    // the full page's details (formula, lifecycle, charts, sources) open on demand
    const details = [...answer.querySelectorAll("button")].find((b) => b.textContent.startsWith("Details"));
    expect(details.getAttribute("aria-expanded")).toBe("false");
    await click(details);
    expect(answer.querySelector(".chat-details")).not.toBeNull();
    // the visit is in the history, like the old page
    expect(JSON.parse(localStorage.getItem("spf.assistant.history"))[0]).toMatchObject({ id: ASK.id, query: ASK.page.query });
  });

  it("appends follow-ups below, sent with the previous answer as parent_id", async () => {
    await mount("/search");
    await click(bubble());
    await ask(ASK.page.query);
    expect(dialog().textContent).toContain("Follow-up to:");
    await ask("cheaper, under 15 million");
    expect(posts[1]).toEqual({ message: "cheaper, under 15 million", lang: "en", parent_id: ASK.id });
    const questions = [...dialog().querySelectorAll('[data-testid="chat-question"]')].map((q) => q.textContent);
    expect(questions).toEqual([ASK.page.query, "Follow-upcheaper, under 15 million"]);
    const answers = dialog().querySelectorAll('[data-testid="chat-answer"]');
    expect(answers).toHaveLength(2);
    expect(answers[1].textContent).toContain(FOLLOW.page.summary);
  });

  it("asks a new question without the previous answer when told so", async () => {
    await mount("/search");
    await click(bubble());
    await ask(ASK.page.query);
    const fresh = [...dialog().querySelectorAll("button")].find((b) => b.textContent === "New question");
    await click(fresh);
    await ask("The greenest 27-inch monitor");
    expect(posts[1].parent_id).toBeNull();
  });

  it("keeps the conversation while moving between pages and after a reload", async () => {
    await mount("/search");
    await click(bubble());
    await ask(ASK.page.query);
    await click(dialog().querySelector(`a[href="/product/${recName(ASK).product_id}"]`));
    expect(where).toBe(`/product/${recName(ASK).product_id}`);
    expect(dialog()).not.toBeNull();                           // desktop: the window stays open
    await click(container.querySelector("#go-method"));
    expect(where).toBe("/method");
    expect(dialog().textContent).toContain(ASK.page.summary);
    // a reload (new mount) restores it from sessionStorage
    unmount();
    expect(JSON.parse(sessionStorage.getItem(CHAT_KEY)).turns).toHaveLength(1);
    await mount("/world");
    expect(dialog().textContent).toContain(ASK.page.summary);
    // "New conversation" empties it
    await click([...dialog().querySelectorAll("button")].find((b) => b.textContent === "New conversation"));
    expect(dialog().querySelector('[data-testid="chat-answer"]')).toBeNull();
    expect(JSON.parse(sessionStorage.getItem(CHAT_KEY)).turns).toEqual([]);
  });

  it("on a phone it is a full-screen sheet that steps aside when a product is opened", async () => {
    phone = true;
    await mount("/search");
    await click(bubble());
    expect(dialog().getAttribute("aria-modal")).toBe("true");
    expect(dialog().className).toContain("inset-0");
    expect(document.body.style.overflow).toBe("hidden");
    await ask(ASK.page.query);
    await click(dialog().querySelector(`a[href="/product/${recName(ASK).product_id}"]`));
    expect(where).toBe(`/product/${recName(ASK).product_id}`);
    expect(dialog()).toBeNull();
    await click(bubble());
    expect(dialog().textContent).toContain(ASK.page.summary);     // the conversation is still there
  });

  it("shows an error with the question kept, and Try again sends it again", async () => {
    await mount("/search");
    await click(bubble());
    failNext = true;
    await ask(ASK.page.query);
    expect(dialog().querySelector('[role="alert"]').textContent).toContain("did not answer");
    await click([...dialog().querySelectorAll("button")].find((b) => b.textContent === "Try again"));
    await settle();
    expect(posts).toHaveLength(2);
    expect(dialog().querySelector('[role="alert"]')).toBeNull();
    expect(dialog().textContent).toContain(ASK.page.summary);
  });

  it("keeps Tab inside the window", async () => {
    await mount("/search");
    await click(bubble());
    const focusable = [...dialog().querySelectorAll('a[href], button:not([disabled]), textarea:not([disabled])')];
    focusable[focusable.length - 1].focus();
    await act(async () => { window.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", cancelable: true })); });
    expect(document.activeElement).toBe(focusable[0]);
  });
});

describe("entry points open the chat window", () => {
  it("openAskAi(text) types the question in; { send: true } asks it at once, on its own", async () => {
    await mount("/product/790");
    await act(async () => openAskAi("Tell me about the CO₂ of Laptop Asus Vivobook Go 15"));
    expect(box().value).toBe("Tell me about the CO₂ of Laptop Asus Vivobook Go 15");
    expect(posts).toHaveLength(0);
    await act(async () => openAskAi(ASK.page.query, { send: true }));
    await settle();
    expect(posts).toEqual([{ message: ASK.page.query, lang: "en", parent_id: null }]);
    expect(where).toBe("/product/790");
  });

  it("the old /assistant?q=…&go=1 address forwards to Find products and asks in the window", async () => {
    await mount(`/assistant?q=${encodeURIComponent(ASK.page.query)}&go=1`);
    await settle();
    expect(where).toBe("/search");
    expect(posts).toEqual([{ message: ASK.page.query, lang: "en", parent_id: null }]);
    expect(dialog().textContent).toContain(ASK.page.summary);
  });

  it("/assistant?q= without go only types the question in", async () => {
    await mount("/assistant?q=monitor");
    await settle();
    expect(where).toBe("/search");
    expect(box().value).toBe("monitor");
    expect(posts).toHaveLength(0);
  });

  it("opening the chat while the CO₂ book is open closes the book, then the chat opens over the page", async () => {
    let closed = 0;
    await mount("/search", <Co2BookModal product={{ product_id: "75", name: CO2.product.name }} lang="en" onClose={() => { closed += 1; }} />);
    await settle();
    // the book itself has no Ask AI button any more; any other caller of openAskAi closes it
    await act(async () => openAskAi(CO2.product.name, { send: true }));
    await settle();
    expect(closed).toBe(1);
    expect(posts[0].message).toBe(CO2.product.name);
    expect(dialog()).not.toBeNull();
  });
});

describe("no page links or navigates to the old /assistant page any more", () => {
  const sources = import.meta.glob("../../../../**/*.{js,jsx}", { query: "?raw", import: "default", eager: true });
  // the route (App.jsx), the forwarding page (Assistant.jsx), the shareable full answer page
  // (AssistantPage.jsx), the share-link helper (lib/askAi.js), the API client and its mock, and the
  // menu (AppShell.jsx), which only lights up "Find products" on a shared /assistant/:id page
  const allowed = /((^|\/)App\.jsx|(^|\/)Assistant\.jsx|(^|\/)AssistantPage\.jsx|(^|\/)AppShell\.jsx|lib\/askAi\.js|api\/client\.js|api\/mock\.js|__tests__\/)/;

  it("has no '/assistant' address outside the allowed files", () => {
    const offenders = Object.entries(sources)
      .filter(([file]) => !allowed.test(file))
      .filter(([, code]) => /["'`]\/assistant\b/.test(code))
      .map(([file]) => file);
    expect(Object.keys(sources).length).toBeGreaterThan(50);
    expect(offenders).toEqual([]);
  });

  it("the product page, the home page and the overview call openAskAi; the book has no Ask AI button", () => {
    const find = (name) => Object.entries(sources).find(([f]) => f.endsWith(name))[1];
    expect(find("/Product.jsx")).toContain('openAskAi(t("product.askAiPrompt"');
    expect(find("/Story.jsx")).not.toContain("openAskAi");
    expect(find("/story/storyText.js")).not.toMatch(/actAsk|Ask the AI about it/);
    expect(find("/Home.jsx")).toContain("openAskAi(text, { send: true })");
    expect(find("/WorldStats.jsx")).toContain("openAskAi()");
    expect(find("/Header.jsx")).toContain("openAskAi()");
    expect(find("/webmcp.js")).toContain("openAskAi(\"\", { answer:");
  });
});
