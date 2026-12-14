// @vitest-environment jsdom
// The formula line comes from the backend in Vietnamese only ("CO₂ = số hãng công bố cho đúng mẫu"
// showed in the English Ask AI window, 14/12/2026); the English page shows it in English.
import { describe, expect, it } from "vitest";
import { formulaExpression } from "../FormulaCard";

const METHODS = ["manufacturer", "neighbor_average", "llm_estimate", "lifecycle_formula", "category_model", "eeio_price"];

describe("formulaExpression", () => {
  it("keeps the Vietnamese expression on the Vietnamese page", () => {
    const f = { method: "manufacturer", expression: "CO₂ = số hãng công bố cho đúng mẫu" };
    expect(formulaExpression(f, "vi")).toBe("CO₂ = số hãng công bố cho đúng mẫu");
  });

  it("shows the manufacturer line in English on the English page", () => {
    const f = { method: "manufacturer", expression: "CO₂ = số hãng công bố cho đúng mẫu" };
    expect(formulaExpression(f, "en")).toBe("CO₂ = the manufacturer's published figure for this exact model");
  });

  it.each(METHODS)("has no Vietnamese words in English for %s", (method) => {
    const text = formulaExpression({ method, expression: "CO₂ = trung bình" }, "en");
    expect(text).toMatch(/^CO₂ = /);
    expect(text).not.toMatch(/[àáảãạăâđèéẻẽẹêìíỉĩịòóỏõọôơùúủũụưỳýỷỹỵ]/i);
  });

  it("shows nothing without an expression and keeps an unknown method's text", () => {
    expect(formulaExpression({ method: "none" }, "en")).toBe("");
    expect(formulaExpression({ method: "new_one", expression: "CO₂ = x" }, "en")).toBe("CO₂ = x");
  });
});

describe("Ask AI chat answer", () => {
  const files = import.meta.glob("../../find/ChatAnswer.jsx", { query: "?raw", import: "default", eager: true });
  it("has no share button (it linked to the old full answer page, removed 14/12/2026)", () => {
    const code = Object.values(files)[0];
    expect(code).toBeTruthy();
    expect(code).not.toMatch(/assistantShareUrl|action\.share|onClick=\{share\}/);
  });
});
