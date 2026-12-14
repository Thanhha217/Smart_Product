// @vitest-environment jsdom
// The assistant's warning codes are shown as sentences, not as raw codes such as
// "over_budget_alternatives" (seen in the chat on the live site, 09/12/2026). The codes are the ones
// backend/services/assistant/pages.py emits (outside_price_range: fix/chatbot-mcp-tools, 09/12/2026).
import { afterEach, describe, expect, it } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import { WarningsBanner } from "../PageRenderer";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
const mount = async (warnings, lang = "en") => {
  localStorage.setItem("spf.lang.v3", lang);
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => root.render(<LanguageProvider><WarningsBanner warnings={warnings} /></LanguageProvider>));
  return container.textContent;
};
afterEach(() => { act(() => root.unmount()); container.remove(); localStorage.clear(); });

const CODES = ["llm_unavailable", "explanation_timeout", "over_budget_alternatives",
  "unsupported_category", "compare_product_not_found", "outside_price_range", "no_spec_data:battery", "no_spec_data:water", "no_spec_data:design"];

describe("WarningsBanner", () => {
  it.each(["en", "vi"])("shows every warning code the assistant emits as a sentence (%s)", async (lang) => {
    const text = await mount(CODES, lang);
    for (const code of CODES) expect(text).not.toContain(code);
    expect(text.match(/⚠/g)).toHaveLength(CODES.length);
  });

  it("names the need a spec sheet could not answer", async () => {
    expect(await mount(["no_spec_data:battery"])).toContain("battery");
    act(() => root.unmount()); container.remove();
    expect(await mount(["no_spec_data:water"], "vi")).toContain("chống nước");
  });

  it("does not show the removed-AI-sentence notice (removed from the chat, 14/12/2026)", async () => {
    expect(await mount(["number_check_failed"])).toBe("");
    act(() => root.unmount()); container.remove();
    const text = await mount(["number_check_failed", "llm_unavailable"]);
    expect(text.match(/⚠/g)).toHaveLength(1);
    expect(text).not.toMatch(/quoted numbers/);
  });

  it("keeps an unknown code as it is instead of hiding it", async () => {
    expect(await mount(["something_new"])).toContain("something_new");
  });
});

describe("product page", () => {
  const sources = import.meta.glob("../../../Product.jsx", { query: "?raw", import: "default", eager: true });
  it("shows no warranty or returns chip (the scrapers hard-code those values, TASKS.md T20)", () => {
    const code = Object.values(sources)[0];
    expect(code).toBeTruthy();
    expect(code).not.toMatch(/days_for_return|warranty_duration|prod\.returns/);
  });

  it("shows no store description (uneven length across shops, removed 14/12/2026)", () => {
    const code = Object.values(sources)[0];
    expect(code).not.toMatch(/prod\.description|product\?\.description/);
  });
});

describe("assistant answer (removed from the chat, 14/12/2026)", () => {
  const files = import.meta.glob(["../PageRenderer.jsx", "../../find/ChatAnswer.jsx"], { query: "?raw", import: "default", eager: true });
  it.each(Object.keys(files))("%s shows no 'What I understood' panel and no model/latency line", (path) => {
    const code = files[path];
    expect(code).not.toMatch(/PlanPanel|What I understood|planSource/);
    expect(code).not.toMatch(/page\.meta/);
  });
  it("covers both answer views", () => expect(Object.keys(files)).toHaveLength(2));
});
