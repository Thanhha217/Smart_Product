// Carbon price board and symbol page: sample data is deterministic and labelled, pages are read only
// (no buy / sell), the e-wallet opens by phone number, and the chart draws only what it is given.
import { beforeEach, describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import { shopText } from "../../../../i18n/shop";
import CarbonBoard from "../../../CarbonBoard";
import CarbonSymbol, { sessionRows } from "../../../CarbonSymbol";
import PriceChart, { scale } from "../../exchange/PriceChart";
import { tonnes } from "../../exchange/PhoneWallet";
import { FIRST_DAY, LAST_DAY, OWN_SYMBOL, SYMBOLS, boardRow, boardRows, sampleSessions, sessionDays } from "../../../../lib/sampleMarket";
import { getWalletPhone, looksLikeVnMobile, maskPhone, setWalletPhone, walletHeaders } from "../../../../lib/phoneWallet";
import { getTraderSecret } from "../../../../lib/simTrader";
import * as mock from "../../../../api/mock";

const wrap = (el, path = "/") => renderToStaticMarkup(
  <MemoryRouter initialEntries={[path]}><LanguageProvider>
    <Routes><Route path="/carbon-exchange" element={el} /><Route path="/carbon-exchange/:code" element={el} /><Route path="*" element={el} /></Routes>
  </LanguageProvider></MemoryRouter>);

describe("sample market data", () => {
  it("covers about 3 months of weekday sessions with fixed dates", () => {
    const days = sessionDays();
    expect(days[0]).toBe(FIRST_DAY);
    expect(days[days.length - 1]).toBe(LAST_DAY);
    expect(days.length).toBe(65);
    for (const d of days) expect([0, 6]).not.toContain(new Date(`${d}T00:00:00Z`).getUTCDay());
  });

  it("is the same on every run and every session is a valid candle", () => {
    for (const s of SYMBOLS) {
      const rows = sampleSessions(s.code);
      expect(rows.length).toBe(65);
      for (const r of rows) {
        expect(r.low).toBeLessThanOrEqual(Math.min(r.open, r.close));
        expect(r.high).toBeGreaterThanOrEqual(Math.max(r.open, r.close));
        expect(r.low).toBeGreaterThan(0);
        expect(r.volume_kg).toBeGreaterThan(0);
      }
    }
    // pinned so a change to the generator shows up in review
    expect(boardRow(OWN_SYMBOL)).toMatchObject({ ref: 362, open: 363, close: 366, change: 4, change_pct: 1.1 });
  });

  it("the board row compares the last close with the previous close", () => {
    for (const r of boardRows()) {
      const rows = sampleSessions(r.code);
      expect(r.ref).toBe(rows[rows.length - 2].close);
      expect(r.change).toBe(r.close - r.ref);
    }
  });

  it("only CO2E-SIM is ours; the other codes say they are sample codes", () => {
    expect(SYMBOLS.filter((s) => s.own).map((s) => s.code)).toEqual([OWN_SYMBOL]);
    for (const s of SYMBOLS.filter((x) => !x.own)) {
      expect(s.code).toMatch(/-M$/);
      expect(s.vi).toMatch(/mã mẫu/);
      expect(s.en).toMatch(/sample code/);
    }
  });
});

describe("price board page", () => {
  it("lists every code with the sample-data note and no buy or sell control", () => {
    const html = wrap(<CarbonBoard />, "/carbon-exchange");
    for (const s of SYMBOLS) expect(html).toContain(`>${s.code}</a>`);
    expect(html).toContain('role="note"');
    expect(shopText("board.sampleNote", "vi")).toMatch(/^DỮ LIỆU MẪU/);
    expect(html).not.toMatch(/>(Mua|Bán|Buy|Sell)</);
    // inputs: the code search and the wallet phone number only
    expect((html.match(/<input/g) || []).length).toBe(2);
    expect(html).toContain('type="tel"');
    expect(html).not.toMatch(/card|iban|bank|password/i);
  });
});

describe("symbol page", () => {
  it("shows each session's open and close for 3 months, newest first", () => {
    const html = wrap(<CarbonSymbol />, "/carbon-exchange/RUNG-M");
    expect(html).toContain("RUNG-M");
    expect((html.match(/<tr class="border-t/g) || []).length).toBe(65);
    expect(html).toContain("<svg");
    expect(html).not.toContain(shopText("sym.src.real", "en"));   // a sample code has no real source
    const rows = sessionRows(sampleSessions("RUNG-M"));
    expect(rows[0].date).toBe(LAST_DAY);
    expect(rows[rows.length - 1].ref).toBeNull();
  });

  it("our own code can switch to the real trades of the simulated exchange", () => {
    const html = wrap(<CarbonSymbol />, "/carbon-exchange/co2e-sim");
    expect(html).toContain(shopText("sym.src.real", "en"));
    expect(html).toContain(shopText("board.own", "en"));
  });

  it("an unknown code says so", () => {
    expect(wrap(<CarbonSymbol />, "/carbon-exchange/NOPE")).toContain("There is no code NOPE on the board.");
  });
});

describe("price chart", () => {
  it("draws nothing without candles and says why", async () => {
    const market = await mock.getSimMarket("1h");
    const html = wrap(<PriceChart candles={market.candles} lang="vi" />);
    expect(html).not.toContain("<svg");
    expect(html).toContain(shopText("xch.noChart", "en"));
  });

  it("up candles are hollow (white), down candles filled; the last price has a dashed line", () => {
    const candles = [
      { start: "2026-12-10T02:00:00Z", open: 1000, high: 1200, low: 900, close: 1100, volume_kg: 2 },
      { start: "2026-12-11T02:00:00Z", open: 1100, high: 1100, low: 800, close: 800, volume_kg: 1 },
    ];
    const html = wrap(<PriceChart candles={candles} lang="en" />);
    expect(html).toContain('fill="#ffffff" stroke="#0a8f4e"');
    expect(html).toContain('fill="#d6262f" stroke="#d6262f"');
    expect(html).toContain('stroke-dasharray="2 3"');
    expect(html).toContain("2 candles");
  });

  it("a single price still gets a visible range", () => {
    const { lo, hi, y } = scale([{ open: 500, high: 500, low: 500, close: 500 }]);
    expect(lo).toBeLessThan(500);
    expect(hi).toBeGreaterThan(500);
    expect(Number.isFinite(y(500))).toBe(true);
  });
});

describe("phone e-wallet", () => {
  beforeEach(() => setWalletPhone(null));

  it("checks Vietnamese mobile numbers like the server and masks them", () => {
    for (const ok of ["0912345678", "+84 912 345 678", "84912345678", "091.234.5678"]) expect(looksLikeVnMobile(ok)).toBe(true);
    for (const bad of ["", "0212345678", "012345678", "+16505550100", "abc"]) expect(looksLikeVnMobile(bad)).toBe(false);
    expect(maskPhone("+84 912 345 678")).toBe("0912***678");
  });

  it("keeps the number in memory only and sends it as X-Sim-Phone", () => {
    expect(walletHeaders(() => "browser-secret")).toEqual({ "X-Sim-Trader": "browser-secret" });
    setWalletPhone("0912 345 678");
    expect(getWalletPhone()).toBe("0912345678");
    expect(walletHeaders(() => "browser-secret")).toEqual({ "X-Sim-Trader": "browser-secret", "X-Sim-Phone": "0912345678" });
    expect(walletHeaders(() => "browser-secret", null)).toEqual({ "X-Sim-Trader": "browser-secret" });
    setWalletPhone("not a phone");
    expect(getWalletPhone()).toBeNull();
  });

  it("shows tonnes as a plain unit conversion of the server's kg", () => {
    expect(tonnes(1234.5)).toBe(1.235);
    expect(tonnes(0)).toBe(0);
    expect(tonnes(null)).toBeNull();
  });

  it("the wallet is unavailable in fixture mode", async () => {
    await expect(mock.simUnavailable()).rejects.toMatchObject({ code: "mock_unavailable" });
    expect(shopText("wallet.err.mock_unavailable", "vi")).toMatch(/ví điện tử/);
  });
});

describe("browser wallet secret", () => {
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
  });

  it("the phone number never goes to localStorage", () => {
    setWalletPhone("0912345678");
    getTraderSecret();
    expect(JSON.stringify(data)).not.toMatch(/912345678/);
    setWalletPhone(null);
  });
});

describe("real HNX market panel", () => {
  it("shows the press figures with their sources and draws no candle from them", async () => {
    const { HNX_VN2025, SOURCES } = await import("../../../../lib/realMarket");
    const html = wrap(<CarbonBoard />, "/carbon-exchange");
    expect(html).toContain("VN2025");
    expect(html).toContain("130,000 – 136,000");
    expect(html).toContain("1,210");
    expect(html).toContain("Month 09/2026");
    for (const s of Object.values(SOURCES)) expect(html).toContain(s.url.replace(/&/g, "&amp;"));
    // the trades add up to the stated totals
    expect(HNX_VN2025.trades.reduce((a, t) => a + t.count, 0)).toBe(HNX_VN2025.trades_total);
    expect(HNX_VN2025.trades.reduce((a, t) => a + t.volume_t, 0)).toBe(HNX_VN2025.volume_total_t);
    expect(SYMBOLS.map((s) => s.code)).not.toContain("VN2025");
  });
});
