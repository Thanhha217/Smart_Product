// @vitest-environment jsdom
// Every CO₂ book entry point opens the book as a pop-up over the current page. The product page's
// "Read as a book" used to move to the old full-page /story/:id; so did the trade-in, method,
// overview, assistant and bookshelf links. The API answers are the real staging answers for
// product 75 (see Co2BookModal.test.jsx), served through a stubbed fetch.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import Co2BookLink from "../Co2BookLink";
import CO2 from "./fixtures/co2_fpt_laptop_75.json";
import RELATED from "./fixtures/related_fpt_laptop_75.json";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const reply = (body, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
beforeEach(() => {
  vi.stubGlobal("matchMedia", (query) => ({ matches: true, media: query, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("fetch", vi.fn((url) => {
    const path = new URL(url, "http://x").pathname;
    if (path === "/api/products/75/co2") return reply(CO2);
    if (path === "/api/products/75/related") return reply(RELATED);
    return reply({ detail: "not in this test" }, 404);
  }));
});

let container;
let root;
let where;
function Where() { where = useLocation().pathname; return null; }
const mount = async (ui, at = "/product/75") => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => root.render(
    <MemoryRouter initialEntries={[at]}>
      <LanguageProvider><Where /><Routes><Route path="*" element={ui} /></Routes></LanguageProvider>
    </MemoryRouter>));
};
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });

afterEach(() => { act(() => root.unmount()); container.remove(); document.body.style.overflow = ""; vi.unstubAllGlobals(); });

describe("Co2BookLink", () => {
  it("opens the book over the page and stays on it", async () => {
    await mount(<Co2BookLink product={{ product_id: "75", name: CO2.product.name }}>Read as a book</Co2BookLink>);
    expect(document.querySelector('[role="dialog"]')).toBeNull();
    const button = container.querySelector("button");
    expect(button.getAttribute("aria-haspopup")).toBe("dialog");
    await act(async () => { button.click(); });
    await settle();
    expect(where).toBe("/product/75");
    expect(document.querySelector('[role="dialog"]').textContent).toContain(CO2.product.name);
  });

  it("renders nothing without a product id", async () => {
    await mount(<Co2BookLink product={{ name: "no id" }}>Read</Co2BookLink>);
    expect(container.querySelector("button")).toBeNull();
  });
});

describe("no page links to the old full-page book any more", () => {
  // the route itself and the components that implement the pop-up are the only places allowed
  const sources = import.meta.glob("../../../../**/*.{js,jsx}", { query: "?raw", import: "default", eager: true });
  const allowed = /((^|\/)App\.jsx|(^|\/)Story\.jsx|Co2BookModal\.jsx|Co2BookLink\.jsx|__tests__\/)/;

  it("has no link or navigation to /story/<id> outside the book itself", () => {
    const offenders = Object.entries(sources)
      .filter(([file]) => !allowed.test(file))
      .filter(([, code]) => /["'`]\/story\/\$\{/.test(code))
      .map(([file]) => file);
    expect(Object.keys(sources).length).toBeGreaterThan(50);
    expect(offenders).toEqual([]);
  });
});
