// @vitest-environment jsdom
// The zoomable isometric view: the drawing is clickable, picking a zone shows that zone's rows,
// and the level the camera reports changes what the drawing says -- not just how big it is.
import { afterEach, describe, expect, it } from "vitest";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { LanguageProvider } from "../../../../i18n/LanguageContext";
import IsoMachine, { ISO_W, iso } from "../IsoMachine";
import MachineExplorer, { headline } from "../MachineExplorer";
import LAPTOP from "./fixtures/specs_tgdd_laptop.json";

globalThis.IS_REACT_ACT_ENVIRONMENT = true;
window.matchMedia = (q) => ({ matches: false, media: q, addEventListener() {}, removeEventListener() {},
                              addListener() {}, removeListener() {}, dispatchEvent: () => false });
// jsdom ships neither of these; the camera watches its element and reads its box.
globalThis.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} };

// what the API answers for a real TGDĐ laptop page (fixtures/specs_tgdd_laptop.json)
const props = { parts: LAPTOP.parts, normalized: LAPTOP.normalized };
const rows = (list) => <ul>{list.map((r, i) => <li key={i}>{r.key}: {r.value}</li>)}</ul>;

let container;
let root;
const mount = (ui) => {
  container = document.createElement("div");
  document.body.appendChild(container);
  root = createRoot(container);
  act(() => root.render(<LanguageProvider>{ui}</LanguageProvider>));
};
const click = (el) => act(() => { el.dispatchEvent(new MouseEvent("click", { bubbles: true })); });
afterEach(() => { if (!root) return; act(() => root.unmount()); container.remove(); root = null; });

describe("iso projection", () => {
  it("puts the whole machine inside the drawing area", () => {
    // the eight corners of the laptop's bounding box, 357 × 276 × 250 mm
    const corners = [];
    for (const x of [0, 357]) for (const y of [0, 276]) for (const z of [0, 250]) corners.push(iso(x, y, z));
    for (const [px, py] of corners) {
      expect(px).toBeGreaterThanOrEqual(0);
      expect(px).toBeLessThanOrEqual(ISO_W);
      expect(py).toBeGreaterThanOrEqual(0);
    }
  });

  it("lifts z up the page and spreads x and y apart", () => {
    const [, lowY] = iso(0, 0, 0);
    const [, highY] = iso(0, 0, 100);
    expect(highY).toBeLessThan(lowY);                    // +z goes up
    expect(iso(100, 0, 0)[0]).toBeGreaterThan(iso(0, 0, 0)[0]);   // +x goes right
    expect(iso(0, 100, 0)[0]).toBeLessThan(iso(0, 0, 0)[0]);      // +y goes left
  });
});

describe("MachineExplorer", () => {
  const zone = (part) => container.querySelector(`[data-part="${part}"]`);

  it("draws the two zones a visitor can pick", () => {
    mount(<MachineExplorer {...props} lang="en" renderRows={rows} />);
    expect(zone("screen")).not.toBeNull();
    expect(zone("base")).not.toBeNull();
  });

  it("invites a tap before anything is picked", () => {
    mount(<MachineExplorer {...props} lang="en" renderRows={rows} />);
    expect(container.textContent).toContain("Tap a part");
  });

  it("shows the screen's own rows when the screen is picked", () => {
    mount(<MachineExplorer {...props} lang="en" renderRows={rows} />);
    click(zone("screen"));
    expect(container.textContent).toContain("Tần số quét: 60 Hz");
    expect(container.textContent).toContain("45% NTSC");
    expect(container.textContent).not.toContain("7530U");        // that belongs to the body
  });

  it("shows the processor, memory and battery rows when the body is picked", () => {
    mount(<MachineExplorer {...props} lang="en" renderRows={rows} />);
    click(zone("base"));
    expect(container.textContent).toContain("AMD Ryzen 5 - 7530U");
    expect(container.textContent).toContain("512 GB SSD NVMe PCIe");
    expect(container.textContent).toContain("3-cell Li-ion, 41 Wh");
  });

  it("takes the headline figures from the API's numbers and the shop's rows", () => {
    expect(headline(LAPTOP.parts, LAPTOP.normalized, "en"))
      .toEqual({ screen: '14" · 60 Hz', cpu: "AMD Ryzen 5 - 7530U", power: "41 Wh" });
    expect(headline([], {}, "en")).toEqual({ screen: null, cpu: null, power: null });   // nothing said, nothing shown
  });

  it("marks the picked zone so the drawing shows what is selected", () => {
    mount(<MachineExplorer {...props} lang="en" renderRows={rows} />);
    expect(zone("screen").getAttribute("data-on")).toBe("0");
    click(zone("screen"));
    expect(zone("screen").getAttribute("data-on")).toBe("1");
    expect(zone("base").getAttribute("data-on")).toBe("0");
  });
});

describe("semantic zoom", () => {
  const head = { screen: '16" · 180 Hz', cpu: "Intel Core i7-14650HX", power: "90 Wh" };
  const labels = { aria: "x", screen: "Screen", board: "Board", body: "Body" };
  const draw = (level) => {
    mount(<IsoMachine level={level} focus={null} head={head} labels={labels} onPick={() => {}} />);
    return container.textContent;
  };

  it("names the zones at level 1 and nothing more", () => {
    const text = draw(1);
    expect(text).toContain("Screen");
    expect(text).not.toContain("180 Hz");
  });

  it("adds each zone's headline figure from level 2", () => {
    const text = draw(2);
    expect(text).toContain("Screen");
    expect(text).toContain("180 Hz");
    expect(text).toContain("90 Wh");
  });
});

// Labels used to be placed by a fixed offset, so a long one ran off the edge and was clipped.
// Every box now has to land inside the drawing, in every language and at both zoom levels.
describe("labels stay inside the frame", () => {
  const boxes = () => [...container.querySelectorAll("g rect")].map((r) => ({
    x: Number(r.getAttribute("x")), y: Number(r.getAttribute("y")),
    w: Number(r.getAttribute("width")), h: Number(r.getAttribute("height")),
  }));

  for (const lang of ["en", "vi", "fr"]) {
    it(`fits every label in ${lang}`, () => {
      mount(<MachineExplorer {...props} lang={lang} renderRows={rows} />);
      const found = boxes();
      expect(found.length).toBeGreaterThan(0);
      for (const b of found) {
        expect(b.x, `${lang} left`).toBeGreaterThanOrEqual(0);
        expect(b.x + b.w, `${lang} right`).toBeLessThanOrEqual(ISO_W);
        expect(b.y, `${lang} top`).toBeGreaterThanOrEqual(0);
      }
    });
  }
});
