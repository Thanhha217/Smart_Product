// @vitest-environment jsdom
// "Inside the machine": the product's own photo, one button per part, the shop's rows of the
// picked part. Data: what GET /api/products/{id}/specs answers for real TGDĐ and CellphoneS pages
// (fixtures/*.json, built by db-search's spec_api from the crawler fixtures).
import { afterEach, describe, expect, it } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import PartsExplorer, { partNote } from "../PartsExplorer";
import TABLET from "./fixtures/specs_cellphones_tablet.json";
import LAPTOP from "./fixtures/specs_tgdd_laptop.json";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const laptop = { product_id: "101", name: "Laptop HP 245 G10 R5 7530U", image_url: "https://cdn.test/hp.jpg" };
const noPhoto = { product_id: "102", name: "Máy tính bảng Alldocube iPlay 80 Mini Turbo", image_url: null };

let container;
let root;
const mount = (ui) => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => root.render(<LanguageProvider>{ui}</LanguageProvider>));
};
const click = (el) => act(() => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const button = (part) => container.querySelector(`button[data-part="${part}"]`);
const panel = () => container.querySelector("aside").textContent;
afterEach(() => { act(() => root.unmount()); container.remove(); });

describe("PartsExplorer", () => {
  it("shows the product's own photo, with nothing drawn over it", () => {
    mount(<PartsExplorer product={laptop} parts={LAPTOP.parts} normalized={LAPTOP.normalized} lang="en" />);
    const img = container.querySelector("img");
    expect(img.getAttribute("src")).toBe("https://cdn.test/hp.jpg");
    expect(container.querySelector("svg [data-part]")).toBeNull();    // no zones placed on the picture
  });

  it("has one button per part the page describes", () => {
    mount(<PartsExplorer product={laptop} parts={LAPTOP.parts} normalized={LAPTOP.normalized} lang="en" />);
    const parts = [...container.querySelectorAll("button[data-part]")].map((b) => b.getAttribute("data-part"));
    expect(parts).toEqual(LAPTOP.parts.map((p) => p.part));
  });

  it("opens on the first part and switches on a click", () => {
    mount(<PartsExplorer product={laptop} parts={LAPTOP.parts} normalized={LAPTOP.normalized} lang="en" />);
    expect(button("screen").getAttribute("aria-pressed")).toBe("true");
    expect(panel()).toContain("45% NTSC");
    click(button("chip"));
    expect(button("chip").getAttribute("aria-pressed")).toBe("true");
    expect(button("screen").getAttribute("aria-pressed")).toBe("false");
    expect(panel()).toContain("AMD Ryzen 5 - 7530U");
    expect(panel()).not.toContain("45% NTSC");
  });

  it("prints TGDĐ's '|' lists as readable items", () => {
    mount(<PartsExplorer product={laptop} parts={LAPTOP.parts} normalized={LAPTOP.normalized} lang="en" />);
    click(button("connectivity"));
    expect(panel()).toContain("Wi-Fi 6 (802.11ax) · Bluetooth 5.3");
  });

  it("works the same for a product of another category without a photo", () => {
    mount(<PartsExplorer product={noPhoto} parts={TABLET.parts} normalized={TABLET.normalized} lang="vi" />);
    expect(container.querySelector("img")).toBeNull();                 // no photo, no stand-in
    click(button("camera"));
    expect(panel()).toContain("Camera sau");
    expect(container.textContent).toContain("Pin & thân máy");
  });
});

describe("partNote", () => {
  it("shows numbers the API read, from named rows", () => {
    const note = (part, data = LAPTOP) => partNote(part, data.parts.find((p) => p.part === part)?.rows || [], data.normalized, "en");
    expect(note("screen")).toBe('14"');
    expect(note("memory")).toBe("8 GB · 512 GB");
    expect(note("battery_body")).toBe("41 Wh · 1.36 kg");
    expect(note("chip")).toBe("AMD Ryzen 5 - 7530U");
    expect(note("battery_body", TABLET)).toBe("6,500 mAh · 295 g");
  });

  it("says nothing when the page did not say it", () => {
    expect(partNote("screen", [], {}, "en")).toBeNull();
    expect(partNote("battery_body", [], {}, "en")).toBeNull();
    expect(partNote("sound", [{ key: "Công nghệ âm thanh", value: "Stereo" }], {}, "en")).toBeNull();
  });
});
