// The simulated registry page: labelled as a simulation, legal context sourced, no "digital asset" claim.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import CarbonRegistry, { LegalContext } from "../../../CarbonRegistry";
import { CARBON_MARKET_SOURCES } from "../../../../lib/carbonMarketSources";
import { shopText } from "../../../../i18n/shop";

const wrap = (el) => renderToStaticMarkup(<MemoryRouter><LanguageProvider>{el}</LanguageProvider></MemoryRouter>);

describe("carbon market sources", () => {
  it("every source has an https link and an access date", () => {
    expect(CARBON_MARKET_SOURCES.length).toBeGreaterThan(0);
    for (const s of CARBON_MARKET_SOURCES) {
      expect(s.url).toMatch(/^https:\/\//);
      expect(s.accessed).toMatch(/^\d{4}-\d{2}-\d{2}$/);
      expect(s.vi && s.en && s.doc).toBeTruthy();
    }
  });

  it("never states that carbon credits are digital assets (no source says so)", () => {
    const all = CARBON_MARKET_SOURCES.map((s) => `${s.vi} ${s.en}`).join(" ").toLowerCase();
    expect(all).not.toMatch(/tín chỉ carbon (là|được coi là|được xem là) tài sản số/);
    expect(all).not.toMatch(/carbon credits? (are|is|as) (a )?digital asset/);
  });
});

describe("CarbonRegistry page", () => {
  it("says it is a simulation in both languages", () => {
    expect(shopText("registry.simulated", "vi")).toMatch(/^MÔ PHỎNG/);
    expect(shopText("registry.simulated", "en")).toMatch(/^SIMULATION/);
    const html = wrap(<CarbonRegistry />);
    expect(html).toContain('role="note"');
  });

  it("lists every legal source with its link", () => {
    const html = wrap(<LegalContext />);
    for (const s of CARBON_MARKET_SOURCES) expect(html).toContain(`href="${s.url}"`);
  });

  it("has no form field at all (nothing to buy or sell)", () => {
    expect(wrap(<CarbonRegistry />)).not.toMatch(/<input|<form|<select/);
  });
});
