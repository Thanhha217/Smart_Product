// @vitest-environment jsdom
// The exchange screen colours book prices by side and trades by the side that made the match,
// with an arrow too so colour is not the only signal; a trade without that record stays neutral.
import { describe, expect, it, vi } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { LanguageProvider } from "../../../../i18n/LanguageContext";

const BOOK = {
  asks: [{ price_vnd_per_kg: 950, amount_kg: 2, cum_kg: 2 }],
  bids: [{ price_vnd_per_kg: 900, amount_kg: 1, cum_kg: 1 }],
  trades: [
    { serial: "SIM-VN-000003", at: "2026-12-13T10:00:00+00:00", amount_kg: 1, price_vnd_per_kg: 920, taker_side: "sell" },
    { serial: "SIM-VN-000002", at: "2026-12-13T09:00:00+00:00", amount_kg: 1, price_vnd_per_kg: 930, taker_side: "buy" },
    { serial: "SIM-VN-000001", at: "2026-12-13T08:00:00+00:00", amount_kg: 1, price_vnd_per_kg: 940, taker_side: null },
  ],
  last_price_vnd_per_kg: 920, simulated: true,
};
const WALLET = { trader: "abcd", balance_kg: 0, reserved_kg: 0, available_kg: 0, open_orders: [], history: [], simulated: true };
const MARKET = { candles: [], last_price_vnd_per_kg: 920, change_24h_pct: -2.13, high_24h: 940, low_24h: 920, volume_24h_kg: 3, trades_24h: 3 };

vi.mock("../../../../api/client", () => ({
  api: { getSimBook: async () => BOOK, getSimWallet: async () => WALLET, getSimMarket: async () => MARKET },
}));

describe("exchange screen", () => {
  it("colours book prices and trades by side, with arrows, and offers full screen", async () => {
    const { default: CarbonExchange } = await import("../../../CarbonExchange");
    const el = document.createElement("div");
    document.body.appendChild(el);
    const root = createRoot(el);
    await act(async () => { root.render(<MemoryRouter><LanguageProvider><CarbonExchange /></LanguageProvider></MemoryRouter>); });
    await act(async () => { await new Promise((r) => setTimeout(r, 0)); });
    const html = el.innerHTML;
    expect(html).toMatch(/color: rgb\(240, 80, 95\);">950</);          // ask price in the sell colour
    expect(html).toMatch(/color: rgb\(31, 157, 106\);">900</);         // bid price in the buy colour
    expect(html).toContain("920 ↓");
    expect(html).toContain("930 ↑");
    expect(html).toMatch(/>940<\/a>/);                                  // no taker recorded: no arrow
    expect(html).toContain("Full screen");
    const btn = [...el.querySelectorAll("button")].find((b) => b.textContent.includes("Full screen"));
    await act(async () => { btn.click(); });
    expect(el.querySelector('[role="dialog"]')).not.toBeNull();
    expect(document.body.style.overflow).toBe("hidden");
    await act(async () => { window.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape" })); });
    expect(el.querySelector('[role="dialog"]')).toBeNull();
    await act(async () => { root.unmount(); });
  });
});
