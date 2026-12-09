// @vitest-environment jsdom
// Photo search on the Find page (T17): the buttons are in the search bar with labels, a chosen file is
// sent to POST /query as base64, the results show as Find cards under "Results for your photo" with the
// preview and a Clear button, and bad files / server refusals show an error instead of results.
// The two products are a minimal stand-in for db-search's /query items (shape only, no real numbers needed).
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import SearchResults from "../../../SearchResults";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const QUERY_ITEMS = [
  { platform_name: "FPT Shop", image_url: null, product: { id: 11, name: "Laptop Test Alpha 14", final_price: 1000, co2e_kg: null } },
  { platform_name: "CellPhones", image_url: null, product: { id: 12, name: "Laptop Test Beta 15", final_price: 2000, co2e_kg: null } },
];

let calls;
let queryReply;
const reply = (body, status = 200) => Promise.resolve(new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));
const setPointer = (coarse) => vi.stubGlobal("matchMedia", (q) => ({ matches: coarse && q.includes("coarse"), media: q, addEventListener() {}, removeEventListener() {} }));

beforeEach(() => {
  calls = [];
  queryReply = () => reply({ products: { products: QUERY_ITEMS } });
  setPointer(false);
  URL.createObjectURL = vi.fn(() => "blob:preview");
  URL.revokeObjectURL = vi.fn();
  vi.stubGlobal("fetch", vi.fn((url, init = {}) => {
    const u = new URL(url, "http://x");
    calls.push({ path: u.pathname, search: u.search, method: init.method || "GET", body: init.body ? JSON.parse(init.body) : null });
    if (u.pathname === "/query") return queryReply();
    if (u.pathname === "/api/categories") return reply({ categories: [] });
    if (u.pathname === "/api/search") return reply({ items: [], total: 0, page: 1, page_size: 24 });
    return reply({ detail: "not in this test" }, 404);
  }));
});

let container;
let root;
const mount = async () => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => root.render(
    <MemoryRouter initialEntries={["/search?lang=en"]}>
      <LanguageProvider><Routes><Route path="*" element={<SearchResults />} /></Routes></LanguageProvider>
    </MemoryRouter>));
  await settle();
};
const settle = () => act(async () => { for (let i = 0; i < 5; i += 1) await new Promise((r) => setTimeout(r, 0)); });
const click = (el) => act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const choose = async (input, file) => {
  Object.defineProperty(input, "files", { value: [file], configurable: true });
  await act(async () => { input.dispatchEvent(new Event("change", { bubbles: true })); });
  await settle();
};
const $ = (id) => container.querySelector(`[data-testid="${id}"]`);

afterEach(() => { act(() => root.unmount()); container.remove(); vi.unstubAllGlobals(); });

describe("photo search on the Find page", () => {
  it("puts a labelled photo button in the search bar; the camera button only on touch screens", async () => {
    await mount();
    const btn = $("photo-upload");
    expect(btn).not.toBe(null);
    expect(btn.closest("form[role=search]")).not.toBe(null);
    expect(btn.getAttribute("aria-label")).toBe("Search with a photo");
    expect($("photo-input").getAttribute("accept")).toBe("image/*");
    expect($("photo-camera")).toBe(null);
  });

  it("offers the back camera on a touch screen", async () => {
    setPointer(true);
    await mount();
    expect($("photo-camera").getAttribute("aria-label")).toBe("Take a photo to search");
    const cam = $("camera-input");
    expect(cam.getAttribute("capture")).toBe("environment");
    expect(cam.getAttribute("accept")).toBe("image/*");
  });

  it("sends the photo as base64 and shows the products as Find cards with a preview and Clear", async () => {
    await mount();
    await choose($("photo-input"), new File(["ABC"], "my-laptop.jpg", { type: "image/jpeg" }));
    const q = calls.find((c) => c.path === "/query");
    expect(q.method).toBe("POST");
    expect(q.body).toEqual({ image: "QUJD" });          // jsdom cannot redraw: the small file goes as it is
    expect($("photo-header").textContent).toContain("Results for your photo");
    expect($("photo-header").textContent).toContain("my-laptop.jpg");
    expect($("photo-header").querySelector("img").getAttribute("src")).toBe("blob:preview");
    const names = [...$("photo-results").querySelectorAll("h3")].map((h) => h.textContent);
    expect(names).toHaveLength(2);
    expect(names.join(" ")).toContain("Alpha");

    await click($("photo-clear"));
    expect($("photo-header")).toBe(null);
    expect($("photo-results")).toBe(null);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:preview");
  });

  it("refuses a non-image file without calling the API", async () => {
    await mount();
    await choose($("photo-input"), new File(["hello"], "notes.txt", { type: "text/plain" }));
    expect(calls.some((c) => c.path === "/query")).toBe(false);
    expect($("photo-results").querySelector("[role=alert]").textContent).toContain("Please choose an image file");
  });

  it("explains a refused upload (413 / unreadable) instead of showing results", async () => {
    queryReply = () => reply({ detail: "Image too large" }, 413);
    await mount();
    await choose($("photo-input"), new File(["ABC"], "big.jpg", { type: "image/jpeg" }));
    expect($("photo-results").querySelector("[role=alert]").textContent).toContain("could not be read");
    expect($("photo-results").querySelectorAll("h3")).toHaveLength(0);
  });

  it("offers a retry when the server fails", async () => {
    queryReply = () => reply({ detail: "boom" }, 500);
    await mount();
    await choose($("photo-input"), new File(["ABC"], "a.jpg", { type: "image/jpeg" }));
    const retry = [...$("photo-results").querySelectorAll("button")].find((b) => /retry|try again/i.test(b.textContent));
    expect(retry).toBeTruthy();
    queryReply = () => reply({ products: { products: QUERY_ITEMS } });
    await click(retry);
    await settle();
    expect($("photo-results").querySelectorAll("h3")).toHaveLength(2);
  });
});
