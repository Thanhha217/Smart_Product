// @vitest-environment jsdom
// "Change" on the CO₂ method page: before typing it shows the suggestions; typing runs the same
// search as Find products (GET /api/search) limited to products with a CO₂ figure; category chips
// filter; "Show more" asks for the next page; picking a product reports its id.
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { LanguageProvider } from "../../../../i18n/LanguageContext";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

const search = vi.fn();
const getCategories = vi.fn();
vi.mock("../../../../api/client", () => ({
  api: { search: (...a) => search(...a), getCategories: (...a) => getCategories(...a) },
  MOCK_API: false,
}));

const { default: MethodProductSearch, PAGE } = await import("../MethodProductSearch");

let container;
let root;
const mount = (ui) => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => root.render(<LanguageProvider>{ui}</LanguageProvider>));
};
const click = (el) => act(() => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
const type = (input, value) => act(() => {
  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, "value").set;
  setter.call(input, value);
  input.dispatchEvent(new Event("input", { bubbles: true }));
});
const settle = () => act(async () => { vi.advanceTimersByTime(350); await Promise.resolve(); await Promise.resolve(); });
const buttons = () => [...container.querySelectorAll("button")];
const byText = (t) => buttons().find((b) => b.textContent.includes(t));

const product = (id, name, extra = {}) => ({ product_id: String(id), name, platform: "CellPhones", co2e_kg: 200, co2e_source: "manufacturer", ...extra });

beforeEach(() => {
  search.mockReset();
  getCategories.mockReset().mockResolvedValue({ categories: [{ category: "headphones" }, { category: "laptops" }] });
  vi.useFakeTimers({ shouldAdvanceTime: true });
});
afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.useRealTimers();
});

describe("MethodProductSearch", () => {
  it("shows the suggestions before anything is typed, without searching", async () => {
    mount(<MethodProductSearch lang="en" suggestions={[product(1, "Laptop Dell 15"), product(2, "iPad Air")]} onPick={() => {}} />);
    await settle();
    expect(byText("Laptop Dell 15")).toBeTruthy();
    expect(byText("iPad Air")).toBeTruthy();
    expect(search).not.toHaveBeenCalled();
  });

  it("searches like Find products, only products with a CO2 figure, and picks the result", async () => {
    search.mockResolvedValue({ total: 1, items: [product(913, "Laptop Asus Vivobook 14", { co2e_source: "neighbor_average" })] });
    const onPick = vi.fn();
    mount(<MethodProductSearch lang="en" suggestions={[product(1, "Laptop Dell 15")]} onPick={onPick} />);
    type(container.querySelector("input"), "asus vivobook");
    await settle();

    expect(search).toHaveBeenCalledTimes(1);
    expect(search.mock.calls[0][0]).toMatchObject({ q: "asus vivobook", has_co2: true, page: 1, page_size: PAGE });
    const row = byText("Laptop Asus Vivobook 14");
    expect(row.textContent).toContain("similar products");
    expect(byText("Laptop Dell 15")).toBeFalsy();
    click(row);
    expect(onPick).toHaveBeenCalledWith("913");
  });

  it("filters by category chip and loads the next page on Show more", async () => {
    search.mockResolvedValueOnce({ total: 13, items: Array.from({ length: PAGE }, (_, i) => product(100 + i, `Headphone ${i}`)) })
          .mockResolvedValueOnce({ total: 13, items: [product(200, "Headphone last")] });
    mount(<MethodProductSearch lang="en" onPick={() => {}} />);
    await settle();
    click(byText("Headphones"));
    await settle();
    expect(search.mock.calls[0][0]).toMatchObject({ category: "headphones", has_co2: true, sort: "complete", page: 1 });

    click(byText("Show more"));
    await settle();
    expect(search.mock.calls[1][0]).toMatchObject({ category: "headphones", page: 2 });
    expect(byText("Headphone 0")).toBeTruthy();
    expect(byText("Headphone last")).toBeTruthy();
    expect(byText("Show more")).toBeFalsy();
  });
});
