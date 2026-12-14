// The simulated carbon offset shows only the server's numbers, with sources, and never offers a payment field.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import { OffsetChoice, OffsetDetails } from "../CarbonOffset";
import { shopText } from "../../../../i18n/shop";
import * as mock from "../../../../api/mock";

const wrap = (el) => renderToStaticMarkup(<MemoryRouter><LanguageProvider>{el}</LanguageProvider></MemoryRouter>);
const SOURCED = {
  requested: true, available: true, included: true, reason: null, priced: true, price_reason: null, simulated: true,
  covered_co2e_kg: 300, excluded_items: 2, amount_vnd: 157500,
  price_usd_per_t: 20, price_source: "https://example.org/price", price_accessed: "2026-12-13", price_label: "Project X",
  fx_vnd_per_usd: 26250, fx_source: "https://example.org/fx", fx_date: "2026-12-13",
};

describe("OffsetDetails", () => {
  it("shows the server amount, both sources with dates, and the simulated note", () => {
    const html = wrap(<OffsetDetails offset={SOURCED} />);
    expect(html).toMatch(/157[.,]500/);
    expect(html).toContain('href="https://example.org/price"');
    expect(html).toContain('href="https://example.org/fx"');
    expect(html).toContain("2026-12-13");
    expect(html).toContain("Project X");
    // a priced amount always says it is a reference price, not the price of a credit bought
    expect([shopText("offset.priceRef", "en"), shopText("offset.priceRef", "vi")].some((t) => html.includes(t))).toBe(true);
  });

  it("without a sourced price: shows the kg to record, no money, and says why", () => {
    const html = wrap(<OffsetDetails offset={{ ...SOURCED, priced: false, price_reason: "no_price_source", amount_vnd: null, price_usd_per_t: null }} />);
    expect(html).toContain("300");
    expect(html).not.toMatch(/157[.,]500/);
    expect([shopText("offset.priceReason.no_price_source", "en"), shopText("offset.priceReason.no_price_source", "vi")]
      .some((t) => html.includes(t))).toBe(true);
    expect(html).toContain('href="/carbon-registry"');
    expect(html).not.toContain(shopText("offset.priceRef", "en"));
    expect(html).not.toContain(shopText("offset.priceRef", "vi"));
  });

  it("explains why nothing can be recorded when there is no CO2 figure", () => {
    const html = wrap(<OffsetDetails offset={{ requested: true, available: false, reason: "no_co2", amount_vnd: null }} />);
    expect(html).not.toMatch(/\d{3}[.,]\d{3}/);
    expect([shopText("offset.reason.no_co2", "en"), shopText("offset.reason.no_co2", "vi")]
      .some((t) => html.includes(t))).toBe(true);
  });

  it("does not link a source that is not https", () => {
    const html = wrap(<OffsetDetails offset={{ ...SOURCED, price_source: "javascript:alert(1)" }} />);
    expect(html).not.toContain("javascript:");
  });
});

describe("OffsetChoice", () => {
  it("offers the opt-in box only when the server says it is available", () => {
    expect(wrap(<OffsetChoice quote={{ status: "success", data: SOURCED }} checked={false} onChange={() => {}} />)).toContain('type="checkbox"');
    const off = wrap(<OffsetChoice quote={{ status: "success", data: { available: false, reason: "no_co2" } }} checked={false} onChange={() => {}} />);
    expect(off).not.toContain('type="checkbox"');
  });

  it("has no card, bank or wallet field", () => {
    const html = wrap(<OffsetChoice quote={{ status: "success", data: SOURCED }} checked onChange={() => {}} />);
    expect(html).not.toMatch(/type="(text|number|tel|password)"|card|wallet|iban/i);
  });

  it("hides itself when the quote fails, so the order still works", () => {
    expect(wrap(<OffsetChoice quote={{ status: "error", data: null }} checked={false} onChange={() => {}} />)).toBe("");
  });
});

describe("mock API", () => {
  it("has no registry and no sourced price, so the offset is never available in fixture mode", async () => {
    const q = await mock.quoteCarbonOffset([{ product_id: "1", quantity: 1 }]);
    expect(q.available).toBe(false);
    expect(q.amount_vnd).toBeNull();
    const reg = await mock.getCarbonRegistry();
    expect(reg.entries).toBe(0);
    expect(reg.items).toEqual([]);
  });
});
