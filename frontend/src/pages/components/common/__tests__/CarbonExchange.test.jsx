// Simulated exchange page: labelled as a simulation, no money field, wallet secret stays local.
import { describe, expect, it, beforeEach } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import CarbonExchange, { OrderForm } from "../../../CarbonExchange";
import { shopText } from "../../../../i18n/shop";
import { getTraderSecret } from "../../../../lib/simTrader";
import * as mock from "../../../../api/mock";

const wrap = (el) => renderToStaticMarkup(<MemoryRouter><LanguageProvider>{el}</LanguageProvider></MemoryRouter>);

describe("CarbonExchange", () => {
  it("is labelled a simulation with typed-in prices in both languages", () => {
    expect(shopText("xch.simulated", "vi")).toMatch(/^MÔ PHỎNG/);
    expect(shopText("xch.simulated", "en")).toMatch(/^SIMULATION/);
    expect(shopText("xch.price", "vi")).toMatch(/do bạn nhập/);
    expect(wrap(<CarbonExchange />)).toContain('role="note"');
  });

  it("the order form asks only for side, kg and a simulated price: no card, bank or wallet field", () => {
    const html = wrap(<OrderForm available={5} onDone={() => {}} />);
    expect((html.match(/<input/g) || []).length).toBe(2);
    expect(html).not.toMatch(/card|iban|bank|password|type="text"/i);
  });
});

describe("simulated wallet secret", () => {
  const data = {};
  beforeEach(() => {
    for (const k of Object.keys(data)) delete data[k];
    globalThis.window = globalThis.window || globalThis;
    window.localStorage = { getItem: (k) => data[k] ?? null, setItem: (k, v) => { data[k] = String(v); }, removeItem: (k) => { delete data[k]; } };
  });

  it("is created once per browser and reused", () => {
    const a = getTraderSecret();
    expect(a).toMatch(/^[A-Za-z0-9-]{8,64}$/);
    expect(getTraderSecret()).toBe(a);
    expect(JSON.parse(data["spf.simTrader"])).toBe(a);
  });

  it("blocked storage still gives one wallet for the whole visit", () => {
    window.localStorage = { getItem: () => { throw new Error("blocked"); }, setItem: () => { throw new Error("blocked"); } };
    expect(getTraderSecret()).toBe(getTraderSecret());
  });

  it("a bad stored value is replaced", () => {
    window.localStorage.setItem("spf.simTrader", JSON.stringify("x y"));
    expect(getTraderSecret()).toMatch(/^[A-Za-z0-9-]{8,64}$/);
  });
});

describe("mock API", () => {
  it("has an empty book and wallet and refuses trades", async () => {
    expect((await mock.getSimBook()).asks).toEqual([]);
    expect((await mock.getSimWallet()).balance_kg).toBe(0);
    await expect(mock.simUnavailable()).rejects.toMatchObject({ status: 503 });
  });
});
