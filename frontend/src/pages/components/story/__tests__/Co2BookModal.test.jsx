// @vitest-environment jsdom
// The CO₂ book of a Find card opens as a pop-up over the Find page (the address does not change),
// fits the window and turns by itself, closes like a dialog, and opening another product's book from inside swaps the book in place.
// The API answers are real staging answers for product 75 (FPT, Acer Nitro ANV15, 08/12/2026),
// served through a stubbed fetch so the real api client runs.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import Co2BookModal from "../Co2BookModal";
import FindCard from "../../find/FindCard";
import CO2 from "./fixtures/co2_fpt_laptop_75.json";
import RELATED from "./fixtures/related_fpt_laptop_75.json";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const card = { product_id: "75", name: CO2.product.name, display_name: "Acer Nitro ProPanel ANV15",
               price_vnd: CO2.product.price_vnd, co2e_kg: CO2.product.co2e_kg, category: "laptops", has_specs: false };
const ALT_ID = String(RELATED.greener_alternative.product.id);

let calls;
const reply = (body, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
beforeEach(() => {
  calls = [];
  // jsdom has no matchMedia; the Flipbook asks it whether the screen is wide enough for two pages
  vi.stubGlobal("matchMedia", (query) => ({ matches: true, media: query, addEventListener() {}, removeEventListener() {} }));
  vi.stubGlobal("fetch", vi.fn((url) => {
    const path = new URL(url, "http://x").pathname;
    calls.push(path);
    if (path === "/api/products/75/co2") return reply(CO2);
    if (path === "/api/products/75/related") return reply(RELATED);
    if (path === `/api/products/${ALT_ID}/co2`) return reply({ ...CO2, product: { ...CO2.product, product_id: ALT_ID } });
    return reply({ detail: "not in this test" }, 404);
  }));
});

let container;
let root;
let where;
function Where() { where = useLocation().pathname; return null; }
const mount = async (ui) => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => root.render(
    <MemoryRouter initialEntries={["/search?q=acer"]}>
      <LanguageProvider><Where /><Routes><Route path="*" element={ui} /></Routes></LanguageProvider>
    </MemoryRouter>));
  await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
};
const click = (el) => act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const settle = () => act(async () => { await new Promise((r) => setTimeout(r, 0)); });
const press = (key) => act(() => { window.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true })); });

afterEach(() => { act(() => root.unmount()); container.remove(); document.body.style.overflow = ""; vi.unstubAllGlobals(); });

describe("the CO₂ book button on a Find card", () => {
  const bookButton = () => [...container.querySelectorAll("button")].find((b) => b.textContent.includes("CO₂ book"));

  it("opens the book over the page instead of moving to /story", async () => {
    await mount(<FindCard product={card} />);
    expect(container.querySelector('a[href="/story/75"]')).toBeNull();
    await click(bookButton());
    await settle();
    expect(where).toBe("/search");
    const dialog = document.querySelector('[role="dialog"]');
    expect(dialog).not.toBeNull();
    expect(dialog.getAttribute("aria-label")).toBe("Acer Nitro ProPanel ANV15");
    expect(calls).toContain("/api/products/75/co2");
    expect(dialog.textContent).toContain(CO2.product.name);          // the book's cover
  });

  it("has no book to open when the product has no CO₂ figure", async () => {
    await mount(<FindCard product={{ ...card, co2e_kg: null }} />);
    expect([...container.querySelectorAll("button")].some((b) => b.textContent.includes("CO₂ book"))).toBe(false);
  });
});

describe("Co2BookModal", () => {
  it("closes on Escape and on the backdrop, and holds the page still meanwhile", async () => {
    const onClose = vi.fn();
    await mount(<Co2BookModal product={card} lang="en" onClose={onClose} />);
    expect(document.body.style.overflow).toBe("hidden");
    press("Escape");
    await click(container.querySelector('button[aria-label="Close"]'));
    expect(onClose).toHaveBeenCalledTimes(2);
    act(() => root.unmount());
    expect(document.body.style.overflow).not.toBe("hidden");
    await mount(<span />);
  });

  it("turns its pages by itself from the start, and has no link away from the page", async () => {
    await mount(<Co2BookModal product={card} lang="en" onClose={() => {}} />);
    const buttons = [...container.querySelectorAll("button")].map((x) => x.textContent);
    expect(buttons).toContain("⏸ Stop");
    expect(buttons).not.toContain("▶ Autoplay");
    expect(container.querySelector('a[href^="/story/"]')).toBeNull();
  });

  it("fits the book to the window, controls included", async () => {
    window.innerWidth = 1440; window.innerHeight = 900;
    await mount(<Co2BookModal product={card} lang="en" onClose={() => {}} />);
    // two-page spread: the book is 900 − 160 = 740 px, plus its 20 px cover
    const cover = [...container.querySelectorAll("div")].find((d) => d.style.height === "760px");
    expect(cover).toBeTruthy();
  });

  it("gives no page a scroll bar: a long page is shrunk to fit instead", async () => {
    await mount(<Co2BookModal product={card} lang="en" onClose={() => {}} />);
    const pages = [...container.querySelectorAll("[data-book-page]")];
    expect(pages.length).toBeGreaterThan(0);
    for (const p of pages) {
      expect(p.querySelector(".overflow-y-auto")).toBeNull();
      expect(p.querySelector("[data-fit]")).not.toBeNull();
    }
  });

  it("swaps to another product's book in place", async () => {
    await mount(<Co2BookModal product={card} lang="en" onClose={() => {}} />);
    await click(container.querySelector('button[aria-label="page 9"]'));    // the compare page
    await act(async () => { await new Promise((r) => setTimeout(r, 900)); }); // the page turn
    const open = [...container.querySelectorAll("button")].find((b) => b.textContent === "See its journey →");
    expect(open).toBeTruthy();
    await click(open);
    await settle();
    expect(where).toBe("/search");
    expect(calls).toContain(`/api/products/${ALT_ID}/co2`);
    expect(container.querySelector('[role="dialog"]').getAttribute("aria-label")).toBe("CO₂ book"); // another product now
  });
});
