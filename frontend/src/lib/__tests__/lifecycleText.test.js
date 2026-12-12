// Where a stage split comes from must be said the same way on every page.
import { describe, expect, it } from "vitest";
import { lifecycle } from "../co2Formula";
import { splitBasis, stageShareLine } from "../lifecycleText";

const stages = [{ key: "materials_production", kg: 81.4, pct: 84.6 }, { key: "use", kg: 19.4, pct: 12.1 }];

describe("splitBasis", () => {
  it("a manufacturer report split is this product's own, without a page number", () => {
    const lc = lifecycle({ basis: "manufacturer_report", stages, report: { page: 1, source_url: "https://example.test/r.pdf" } });
    const why = splitBasis(lc, "vi");
    expect(lc.own).toBe(true);
    expect(lc.measured).toBe(false);
    expect(why.own).toBe(true);
    expect(why.note).toContain("báo cáo của hãng");
    expect(why.note).not.toMatch(/trang \d/);
    expect(stageShareLine("use", { measured: lc.own, kgText: "19,4", pctText: "12%" }, "vi")).toBe("19,4 kg CO₂e · 12%");
  });

  it("a category median is an estimate that names the number of reports", () => {
    const lc = lifecycle({ basis: "category_reports", stages, reports_n: 170 });
    const why = splitBasis(lc, "en");
    expect(lc.own).toBe(false);
    expect(why.badge).toBe("Estimate");
    expect(why.short).toBe("median of 170 manufacturer reports of this category");
    expect(stageShareLine("use", { measured: false, pctText: "18%", source: why.short }, "en"))
      .toBe("about 18% (median of 170 manufacturer reports of this category)");
  });

  it("typical shares stay labelled as an assumption", () => {
    const why = splitBasis(lifecycle({ basis: "typical_share", stages }), "vi");
    expect(why.own).toBe(false);
    expect(why.short).toContain("giả định");
    expect(stageShareLine("use", { measured: false, pctText: "19%" }, "vi")).toBe("thường chiếm khoảng 19% với loại này");
  });

  it("a formula split is computed for the product", () => {
    expect(splitBasis(lifecycle({ basis: "formula", stages }), "en").note).toContain("computed for this product");
  });
});
