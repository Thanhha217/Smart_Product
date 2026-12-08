// @vitest-environment jsdom
// The pop-up: it loads the product's spec rows from the API when it opens, it closes the way a
// dialog should, and it gives the page back its scroll and its focus when it goes. The button
// on a Find card exists only for a product the API marks has_specs.
import { afterEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import TeardownModal from "../TeardownModal";
import FindCard from "../../find/FindCard";
import TABLET from "./fixtures/specs_cellphones_tablet.json";
import LAPTOP from "./fixtures/specs_tgdd_laptop.json";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const tablet = { product_id: "102", name: "Máy tính bảng Alldocube iPlay 80 Mini Turbo 8GB 256GB",
                 display_name: "Alldocube iPlay 80 Mini Turbo", price_vnd: 4990000, co2e_kg: null,
                 category: "tablets", has_specs: true };
const laptop = { ...tablet, product_id: "101", name: "Laptop HP 245 G10 R5 7530U", display_name: "HP 245 G10",
                 category: "laptops" };
const plain = { ...tablet, product_id: "99999", has_specs: false };

let container;
let root;
const mount = async (ui) => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => root.render(<MemoryRouter><LanguageProvider>{ui}</LanguageProvider></MemoryRouter>));
};
const press = (key) => act(() => { window.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true })); });
const click = (el) => act(async () => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const loads = (body) => vi.fn(() => Promise.resolve(body));

afterEach(() => { act(() => root.unmount()); container.remove(); document.body.style.overflow = ""; });

describe("TeardownModal", () => {
  it("asks the API for this product's specs", async () => {
    const load = loads(TABLET);
    await mount(<TeardownModal product={tablet} load={load} lang="en" onClose={() => {}} />);
    expect(load).toHaveBeenCalledWith("102", "en");
    expect(container.textContent).toContain("8.8 inches");             // the screen part opens first
    expect(container.textContent).toContain("Dec 7, 2026");             // scraped_at
  });

  it("names the shop page and the day it was read", async () => {
    await mount(<TeardownModal product={tablet} load={loads(TABLET)} lang="en" onClose={() => {}} />);
    const link = container.querySelector('a[href^="https://cellphones.com.vn/"]');
    expect(link).not.toBeNull();
    // the rows may be shown in English: the note says where they come from, not "word for word"
    expect(container.textContent).toContain("Specs from the shop's page");
    expect(container.textContent).not.toContain("word for word");
    expect(container.textContent).toContain("no manufacturer publishes such a number");
  });

  it("shows the product's photo and its parts, whatever the category", async () => {
    await mount(<TeardownModal product={{ ...laptop, image_url: "https://cdn.test/hp.jpg" }} load={loads(LAPTOP)}
                               lang="en" onClose={() => {}} />);
    expect(container.querySelector('img[src="https://cdn.test/hp.jpg"]')).not.toBeNull();
    expect(container.querySelector('button[data-part="screen"]')).not.toBeNull();
    expect(container.textContent).toContain("45% NTSC");               // first part open
  });

  it("says so when the page had no spec table, and when the API fails", async () => {
    await mount(<TeardownModal product={tablet} load={loads({ count: 0, parts: [] })} lang="en" onClose={() => {}} />);
    expect(container.textContent).toContain("has no spec table");
    act(() => root.unmount()); container.remove();
    await mount(<TeardownModal product={tablet} load={() => Promise.reject(new Error("502"))} lang="en" onClose={() => {}} />);
    expect(container.textContent).toContain("Could not load the specs");
  });

  it("closes on Escape and on the backdrop", async () => {
    const onClose = vi.fn();
    await mount(<TeardownModal product={tablet} load={loads(TABLET)} lang="en" onClose={onClose} />);
    press("Escape");
    await click(container.querySelector('button[aria-label="Close"]'));
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("holds the page still while it is open and lets it go afterwards", async () => {
    await mount(<TeardownModal product={tablet} load={loads(TABLET)} lang="en" onClose={() => {}} />);
    expect(document.body.style.overflow).toBe("hidden");
    act(() => root.unmount());
    expect(document.body.style.overflow).not.toBe("hidden");
    await mount(<span />);
  });

  it("asks for the English rows in English and the shop's own rows in Vietnamese", async () => {
    const english = {
      ...TABLET,
      lang: "en",
      parts: [{ part: "screen", rows: [{ group: "Screen", key: "Screen size", value: "8.8 inches" }] }],
    };
    const load = vi.fn((id, lang) => Promise.resolve(lang === "en" ? english : TABLET));
    await mount(<TeardownModal product={tablet} load={load} lang="en" onClose={() => {}} />);
    expect(load).toHaveBeenLastCalledWith("102", "en");
    expect(container.textContent).toContain("Screen size");
    act(() => root.unmount()); container.remove();
    await mount(<TeardownModal product={tablet} load={load} lang="vi" onClose={() => {}} />);
    expect(load).toHaveBeenLastCalledWith("102", "vi");
    expect(container.textContent).toContain("Thông số lấy từ trang của sàn");
    expect(container.textContent).not.toContain("nguyên văn");
  });

  it("names itself for a screen reader", async () => {
    await mount(<TeardownModal product={tablet} load={loads(TABLET)} lang="en" onClose={() => {}} />);
    const dialog = container.querySelector('[role="dialog"]');
    expect(dialog.getAttribute("aria-modal")).toBe("true");
    expect(dialog.getAttribute("aria-label")).toBe("Alldocube iPlay 80 Mini Turbo");
  });
});

describe("the button on a Find products card", () => {
  const openers = () => [...container.querySelectorAll("button")]
    .filter((b) => (b.getAttribute("aria-label") || "") === "Inside the machine");

  it("appears on any product with specs, whatever its id", async () => {
    await mount(<FindCard product={tablet} />);
    expect(openers()).toHaveLength(1);
  });

  it("stays away from a product without specs", async () => {
    await mount(<FindCard product={plain} />);
    expect(openers()).toHaveLength(0);
  });
});

// A card without a memory size used to drop its second line, so the CO₂ figures of a row did not
// line up. The line stays, empty when there is nothing to say.
describe("the second line of a Find card", () => {
  const line = () => container.querySelector("h3").parentElement.nextElementSibling;

  it("is always there, empty or not", async () => {
    await mount(<FindCard product={{ ...plain, name: "Apple Watch SE", display_name: "Apple Watch SE" }} />);
    expect(line().tagName).toBe("P");
    expect(line().textContent).toBe(" ");
  });
});
