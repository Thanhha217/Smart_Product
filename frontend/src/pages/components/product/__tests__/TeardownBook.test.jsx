// @vitest-environment jsdom
// "Inside the machine" as a book: a cover, then one page per part the shop's page describes.
// The data is what GET /api/products/{id}/specs answers for a real CellphoneS tablet page
// (fixtures/specs_cellphones_tablet.json, built by db-search's spec_api from the crawler fixture).
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import { buildPages } from "../TeardownBook";
import TABLET from "./fixtures/specs_cellphones_tablet.json";
import LAPTOP from "./fixtures/specs_tgdd_laptop.json";

const product = { product_id: "102", name: "Máy tính bảng Alldocube iPlay 80 Mini Turbo 8GB 256GB",
                  display_name: "Alldocube iPlay 80 Mini Turbo", price_vnd: 4990000, co2e_kg: null, category: "tablets" };

const page = (i, data = TABLET, lang = "en") => renderToStaticMarkup(
  <MemoryRouter><LanguageProvider>{buildPages({ product, data, lang })[i]}</LanguageProvider></MemoryRouter>,
);

describe("buildPages", () => {
  it("makes a cover and one page per part", () => {
    expect(buildPages({ product, data: TABLET, lang: "en" })).toHaveLength(TABLET.parts.length + 1);
    expect(page(1)).toContain("Page 2 of 9");
  });

  it("opens on a cover with the short name, and no CO₂ when there is none", () => {
    const html = page(0);
    expect(html).toContain("Alldocube iPlay 80 Mini Turbo");
    expect(html).not.toContain("kg CO₂e");
  });

  it("prints the shop's own rows on the page of their part", () => {
    expect(page(1)).toContain("The screen");
    expect(page(1)).toContain("8.8 inches");
    expect(page(2)).toContain("MTK Dimensity 7400");
    expect(page(3)).toContain("256 GB");
    const body = page(1 + TABLET.parts.findIndex((p) => p.part === "battery_body"));
    expect(body).toContain("6500 mAh");
    expect(body).toContain("295 g");
  });

  it("splits TGDĐ's '|' lists into readable items", () => {
    const i = 1 + LAPTOP.parts.findIndex((p) => p.part === "connectivity");
    const html = page(i, LAPTOP);
    expect(html).toContain("Wi-Fi 6 (802.11ax) · Bluetooth 5.3");
    expect(html).not.toContain("|");
  });

  it("speaks Vietnamese and French in its titles", () => {
    expect(page(1, TABLET, "vi")).toContain("Màn hình");
    expect(page(2, TABLET, "fr")).toContain("Processeur");
  });
});
