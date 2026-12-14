// REAL figures of Vietnam's domestic carbon exchange (HNX, pilot since 29/06/2026), copied from the
// press articles below (accessed 14/12/2026). Only what the articles state: no daily price series is
// published in them, so nothing here is drawn as candles. Conflicts between sources are kept as notes.
export const ACCESSED = "2026-12-14";

export const SOURCES = {
  vietstock: { name: "Vietstock, 11/12/2026", url: "https://vietstock.vn/2026/12/5-thang-van-hanh-chi-7-giao-dich-khop-khi-nao-san-giao-dich-carbon-moi-nhon-nhip-768-1522615.htm" },
  dnktx: { name: "Doanh nghiệp & Kinh tế xanh, 29/06/2026", url: "https://doanhnghiepkinhtexanh.vn/hnx-chinh-thuc-van-hanh-san-giao-dich-carbon-trong-nuoc-a50245.html" },
  dantri: { name: "Dân trí, 04/07/2026", url: "https://dantri.com.vn/kinh-doanh/thong-tin-moi-ve-san-giao-dich-carbon-cua-viet-nam-20260704104938617.htm" },
};

export const HNX_VN2025 = {
  code: "VN2025",
  exchange: "HNX",
  kind: "allowance",                 // hạn ngạch phát thải, not a carbon credit
  opened: "2026-06-29",
  last_trading_day: "2027-12-24",
  allowances_allocated: 511473846,   // DNKTX
  unit_t_co2e: 1,                    // Decree 06/2022 as amended by 119/2025, Art. 19(1)(a)
  trades_total: 7,
  volume_total_t: 1310,
  credit_codes_listed: 0,
  trades: [
    { when: "2026-06-29", day_known: true, count: 6, volume_t: 1210, price_min: 130000, price_max: 136000, value_vnd_over: 161000000, source: "vietstock" },
    { when: "2026-09", day_known: false, count: 1, volume_t: 100, price_min: 132000, price_max: 132000, value_vnd_over: null, source: "vietstock" },
  ],
  as_of: "2026-12-11",
};
