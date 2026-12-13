// Trading-screen exchange + test-mode phone sign-in: labelled, no password or payment field,
// no chart without trades, session kept without the phone number.
import { describe, expect, it, beforeEach } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import { shopText } from "../../../../i18n/shop";
import PhoneLogin from "../../exchange/PhoneLogin";
import PriceChart, { scale } from "../../exchange/PriceChart";
import { clearSession, getSession, looksLikeVnMobile, onSessionChange, setSession, simHeaders } from "../../../../lib/simSession";
import * as mock from "../../../../api/mock";

const wrap = (el) => renderToStaticMarkup(<MemoryRouter><LanguageProvider>{el}</LanguageProvider></MemoryRouter>);
const TOKEN = "a".repeat(43);

describe("phone sign-in dialog", () => {
  it("says it is a test mode without SMS, in both languages", () => {
    expect(shopText("auth.testNote", "vi")).toMatch(/^CHẾ ĐỘ THỬ: không gửi SMS/);
    expect(shopText("auth.testNote", "en")).toMatch(/^TEST MODE: no SMS is sent/);
    expect(shopText("auth.testCode", "vi")).toMatch(/không gửi qua SMS/);
  });

  it("asks only for a phone number: no password, card or bank field", () => {
    const html = wrap(<PhoneLogin onClose={() => {}} />);
    expect((html.match(/<input/g) || []).length).toBe(1);
    expect(html).toContain('type="tel"');
    expect(html).toContain('role="note"');
    expect(html).not.toMatch(/password|card|iban|bank/i);
  });
});

describe("session storage", () => {
  const data = {};
  beforeEach(() => {
    for (const k of Object.keys(data)) delete data[k];
    globalThis.window = globalThis.window || globalThis;
    window.localStorage = { getItem: (k) => data[k] ?? null, setItem: (k, v) => { data[k] = String(v); }, removeItem: (k) => { delete data[k]; } };
  });

  it("keeps the token and masked number, never the full number, and tells listeners", () => {
    const seen = [];
    const off = onSessionChange((s) => seen.push(s));
    setSession({ session: TOKEN, account: { id: "abcd1234abcd1234", phone_masked: "0912***678" }, expires_at: "2999-01-01T00:00:00+00:00" });
    expect(getSession()).toMatchObject({ token: TOKEN, phone_masked: "0912***678" });
    expect(data["spf.simSession"]).not.toMatch(/912345678/);
    expect(simHeaders(() => "browser-secret")).toEqual({ "X-Sim-Trader": "browser-secret", "X-Sim-Session": TOKEN });
    clearSession();
    expect(getSession()).toBeNull();
    expect(simHeaders(() => "browser-secret")).toEqual({ "X-Sim-Trader": "browser-secret" });
    expect(seen.map((s) => s && s.token)).toEqual([TOKEN, null]);
    off();
  });

  it("drops an expired or malformed session", () => {
    data["spf.simSession"] = JSON.stringify({ token: TOKEN, expires_at: "2020-01-01T00:00:00+00:00" });
    expect(getSession()).toBeNull();
    data["spf.simSession"] = JSON.stringify({ token: "bad token" });
    expect(getSession()).toBeNull();
  });

  it("checks Vietnamese mobile numbers like the server", () => {
    for (const ok of ["0912345678", "+84 912 345 678", "84912345678", "091.234.5678"]) expect(looksLikeVnMobile(ok)).toBe(true);
    for (const bad of ["", "0212345678", "012345678", "+16505550100", "abc"]) expect(looksLikeVnMobile(bad)).toBe(false);
  });
});

describe("price chart", () => {
  it("draws nothing without trades and says why", async () => {
    const market = await mock.getSimMarket("1h");
    expect(market.candles).toEqual([]);
    expect(market.last_price_vnd_per_kg).toBeNull();
    const html = wrap(<PriceChart market={market} interval="1h" onInterval={() => {}} lang="vi" />);
    expect(html).not.toContain("<svg");
    expect(html).toContain(shopText("xch.noChart", "en"));
  });

  it("draws one candle per server candle, hollow when the price went up", () => {
    const candles = [
      { start: "2026-12-13T09:00:00+00:00", open: 1000, high: 1200, low: 900, close: 1100, volume_kg: 2, trades: 2 },
      { start: "2026-12-13T10:00:00+00:00", open: 1100, high: 1100, low: 800, close: 800, volume_kg: 1, trades: 1 },
    ];
    const html = wrap(<PriceChart market={{ candles }} interval="1h" onInterval={() => {}} lang="en" />);
    expect(html).toContain('fill="#0e1813" stroke="#1f9d6a"');     // up: hollow
    expect(html).toContain('fill="#f0505f" stroke="#f0505f"');     // down: filled
    expect(html).toContain("2 candles");
  });

  it("a single price still gets a visible range", () => {
    const { lo, hi, y } = scale([{ open: 500, high: 500, low: 500, close: 500 }]);
    expect(lo).toBeLessThan(500);
    expect(hi).toBeGreaterThan(500);
    expect(Number.isFinite(y(500))).toBe(true);
  });
});

describe("trading screen pieces", () => {
  it("marks the last price with a dashed line and an axis tag", () => {
    const candles = [{ start: "2026-12-13T09:00:00+00:00", open: 900, high: 1000, low: 900, close: 1000, volume_kg: 1, trades: 1 }];
    const html = wrap(<PriceChart market={{ candles, last_price_vnd_per_kg: 1000 }} interval="1h" onInterval={() => {}} lang="en" />);
    expect(html).toContain('stroke-dasharray="2 3"');
    expect(html).toContain(">1,000</text>");
  });

  it("full-screen texts exist in both languages", () => {
    expect(shopText("xch.full", "vi")).toBe("Toàn màn hình");
    expect(shopText("xch.exitFull", "en")).toBe("Exit full screen");
  });
});

describe("chart labels do not collide", () => {
  it("keeps time labels apart and hides an axis number under the last-price tag", () => {
    const candles = ["13:50", "13:55", "14:00"].map((t, i) => ({
      start: `2026-12-13T${t}:00+00:00`, open: 900 - i * 50, high: 900 - i * 50, low: 850 - i * 50, close: 850 - i * 50, volume_kg: 1, trades: 1 }));
    const html = wrap(<PriceChart market={{ candles, last_price_vnd_per_kg: 750 }} interval="5m" onInterval={() => {}} lang="en" />);
    const times = html.match(/text-anchor="middle"[^>]*>\d\d:\d\d</g) || [];
    expect(times.length).toBe(1);                       // three candles side by side: only the newest time
    expect(html).toContain(">750</text>");               // the tag
  });
});
