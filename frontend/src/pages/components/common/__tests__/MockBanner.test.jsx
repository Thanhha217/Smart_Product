// Fixture mode must be impossible to miss on screen, and impossible to ship in a production build.
import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import { MockBanner } from "../States";
import vi from "../../../../i18n/vi.json";
import en from "../../../../i18n/en.json";
import fr from "../../../../i18n/fr.json";
import { assertNoMockBuild } from "../../../../../mockGuard.js";

const render = (props) => renderToStaticMarkup(<LanguageProvider><MockBanner {...props} /></LanguageProvider>);

describe("MockBanner", () => {
  it("shows the sample-data banner when fixtures are on", () => {
    const html = render({ enabled: true });
    expect(html).toContain('data-testid="mock-banner"');
    expect(html).toContain('role="status"');
  });

  it("renders nothing on real data", () => {
    expect(render({ enabled: false })).toBe("");
  });

  it("is off in the test environment, which runs without VITE_MOCK_API", () => {
    expect(render({})).toBe("");
  });

  it("says sample data in every language", () => {
    expect(vi["common.mockBanner"]).toMatch(/^DỮ LIỆU MẪU/);
    expect(en["common.mockBanner"]).toMatch(/^SAMPLE DATA/);
    expect(fr["common.mockBanner"]).toMatch(/^DONNÉES D’EXEMPLE/);
  });
});

describe("assertNoMockBuild", () => {
  it("refuses a production build with fixtures on", () => {
    expect(() => assertNoMockBuild("build", { VITE_MOCK_API: "1" })).toThrow(/VITE_MOCK_API=1/);
  });

  it("allows a normal build and the dev server", () => {
    expect(() => assertNoMockBuild("build", {})).not.toThrow();
    expect(() => assertNoMockBuild("build", { VITE_MOCK_API: "0" })).not.toThrow();
    expect(() => assertNoMockBuild("serve", { VITE_MOCK_API: "1" })).not.toThrow();
  });

  it("allows a deliberate offline fallback build", () => {
    expect(() => assertNoMockBuild("build", { VITE_MOCK_API: "1", ALLOW_MOCK_BUILD: "1" })).not.toThrow();
  });
});
