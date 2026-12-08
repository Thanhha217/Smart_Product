// @vitest-environment jsdom
// French was removed from the website (08/12/2026): the switcher offers EN and VI only, a saved or
// linked "fr" gives English, and the helpers never pick a French text.
import { afterEach, describe, expect, it } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { LanguageProvider, SUPPORTED_LANGS, LOCALES, pick, tri, useI18n } from "../LanguageContext";
import LanguageSwitcher from "../../pages/components/header/LanguageSwitcher";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

let container;
let root;
const mount = async (ui) => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  await act(async () => root.render(<LanguageProvider>{ui}</LanguageProvider>));
};
function Shown() {
  const { lang } = useI18n();
  return <span data-lang={lang}>{lang}</span>;
}
const shown = () => container.querySelector("[data-lang]").getAttribute("data-lang");

afterEach(() => {
  if (root) act(() => root.unmount());
  container?.remove();
  root = null; container = null;
  localStorage.clear();
  window.history.replaceState(null, "", "/");
});

describe("no French on the website", () => {
  it("supports English and Vietnamese only", () => {
    expect(SUPPORTED_LANGS).toEqual(["en", "vi"]);
    expect(Object.keys(LOCALES).sort()).toEqual(["en", "vi"]);
  });

  it("shows EN and VI in the switcher", async () => {
    await mount(<LanguageSwitcher />);
    const labels = [...container.querySelectorAll('[role="radio"]')].map((b) => b.textContent.trim());
    expect(labels).toEqual(["EN", "VI"]);
  });

  it("gives English to a visitor who had saved French", async () => {
    localStorage.setItem("spf.lang.v3", "fr");
    await mount(<Shown />);
    expect(shown()).toBe("en");
    expect(document.documentElement.lang).toBe("en");
  });

  it("gives English to a ?lang=fr link and keeps ?lang=vi", async () => {
    window.history.replaceState(null, "", "/?lang=fr");
    await mount(<Shown />);
    expect(shown()).toBe("en");
    act(() => root.unmount()); container.remove();
    window.history.replaceState(null, "", "/?lang=vi");
    await mount(<Shown />);
    expect(shown()).toBe("vi");
    expect(document.documentElement.lang).toBe("vi");
  });

  it("never picks a French text, even from an old three-text call", () => {
    expect(tri("fr")("Xin chào", "Hello", "Bonjour")).toBe("Hello");
    expect(tri("vi")("Xin chào", "Hello")).toBe("Xin chào");
    expect(pick("fr", { en: "Hello", vi: "Xin chào", fr: "Bonjour" })).toBe("Hello");
  });
});
