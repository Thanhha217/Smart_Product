// "Inside the machine" as a zoomable isometric view instead of a book.
//
// The camera is the one the CO₂ world runs on (world/useCamera.js): it writes the viewBox
// directly, so dragging and pinching never re-render React. What this file adds is SEMANTIC
// zoom -- the drawing does not merely get bigger, it starts saying more:
//
//   level 1  the machine, its zones named
//   level 2  each zone also shows its headline figure
//   level 3  reserved for the exploded view (next step)
//
// Clicking a zone flies the camera to it and opens that zone's rows: the shop's own spec rows,
// sorted into parts by the API (GET /api/products/{id}/specs). The drawing is the same for every
// laptop -- an earlier version laid hotspots over one product's photo, with coordinates measured
// by hand on that one picture, and was dropped for that reason (T7).
import { useCallback, useMemo, useRef, useState } from "react";
import { tri } from "../../../i18n/LanguageContext";
import { formatNum } from "../../../lib/format";
import { useCamera } from "../world/useCamera";
import IsoMachine, { ISO_H, ISO_W, iso } from "./IsoMachine";

// Where the camera sits when a zone is picked: centre in page units, plus the width to show.
// A gentle move, not a dive: the machine has to stay recognisable after the camera lands, so a
// pick shows about three quarters of the world rather than filling the frame with one panel.
const TARGET = {
  screen: { at: [150, 12, 150], w: 590 },
  base: { at: [178, 150, 20], w: 590 },
};

/** Which parts (spec_normalize.PARTS in db-search) a zone of the drawing stands for. */
const SECTIONS = {
  screen: ["screen"],
  base: ["chip", "memory", "battery_body"],
};

/** Headline figures at zoom level 2: numbers the API read from a named row, or the first row of
 * the part as the shop wrote it. Nothing is shown when the page did not say it. */
export function headline(parts, normalized, lang) {
  const rowsOf = (part) => (parts.find((p) => p.part === part) || {}).rows || [];
  const n = (field, unit) => (normalized[field] ? `${formatNum(normalized[field].value, lang, 2)} ${unit}` : null);
  const refresh = rowsOf("screen").find((r) => /tần số quét/i.test(r.key));
  const screen = [normalized.screen_inch ? `${formatNum(normalized.screen_inch.value, lang, 2)}"` : null,
                  refresh ? refresh.value : null].filter(Boolean).join(" · ");
  const cpu = rowsOf("chip")[0];
  return { screen: screen || null, cpu: cpu ? cpu.value : null, power: n("battery_wh", "Wh") || n("battery_mah", "mAh") };
}

const levelOf = (w) => (w > ISO_W * 0.8 ? 1 : w > ISO_W * 0.4 ? 2 : 3);

export default function MachineExplorer({ parts = [], normalized = {}, lang, height = 420, renderRows }) {
  const L3 = tri(lang);
  const [focus, setFocus] = useState(null);
  const [level, setLevel] = useState(1);
  // The camera reports every frame of a drag. Re-rendering that often would stutter, so only a
  // change of LEVEL is pushed into React state; the viewBox itself is the camera's own business.
  const levelRef = useRef(1);
  const onChange = useCallback((c) => {
    const next = levelOf(c.w);
    if (next !== levelRef.current) { levelRef.current = next; setLevel(next); }
  }, []);
  const camera = useCamera({ width: ISO_W, height: ISO_H, minW: 220, margin: 160, onChange });
  const clear = useCallback((e) => {
    if (!camera.wasDrag() && !e.target.closest("[data-part]")) setFocus(null);
  }, [camera]);

  const pick = useCallback((part) => {
    setFocus(part);
    const t = TARGET[part];
    if (!t) return;
    const [cx, cy] = iso(...t.at);
    camera.flyTo({ cx, cy, w: t.w }, 650);
  }, [camera]);

  const head = useMemo(() => headline(parts, normalized, lang), [parts, normalized, lang]);

  const labels = {
    aria: L3("Hình vẽ chung của một laptop", "Generic drawing of a laptop", "Dessin générique d'un ordinateur portable"),
    screen: L3("Màn hình", "Screen", "Écran"),
    board: L3("Bo mạch & vi xử lý", "Board & processor", "Carte & processeur"),
    body: L3("Thân máy & pin", "Body & battery", "Châssis & batterie"),
  };

  const rows = focus ? (SECTIONS[focus] || []).flatMap((s) => (parts.find((p) => p.part === s) || {}).rows || []) : [];
  const title = { screen: labels.screen, base: labels.board }[focus] || null;

  return (
    <div className="flex flex-col gap-3 lg:flex-row">
      <div className="relative min-w-0 flex-1 overflow-hidden rounded-[18px] border border-[#E3DFD3] bg-[#F7F5EF]"
           style={{ height }}>
        <IsoMachine svgRef={camera.svgRef} level={level} focus={focus} head={head} labels={labels}
                    onPick={pick} onClick={clear} />

        <div className="absolute left-3 top-3 rounded-full bg-white/90 px-3 py-1 text-[12.5px] font-semibold text-[#55604F] shadow-sm">
          {level === 1 ? L3("Phóng to để xem rõ hơn", "Zoom in to see more", "Zoomez pour en voir plus")
            : level === 2 ? L3("Mức 2 — có thông số chính", "Level 2 — headline figures", "Niveau 2 — chiffres clés")
            : L3("Mức 3 — mổ máy (đang làm)", "Level 3 — opened up (coming)", "Niveau 3 — vue éclatée (à venir)")}
        </div>

        <div className="absolute right-3 top-3 flex gap-1.5">
          <button type="button" onClick={() => camera.zoomBy(0.8)} aria-label={L3("Phóng to", "Zoom in", "Zoom avant")}
                  className="grid h-9 w-9 place-items-center rounded-full border border-[#DCD6C6] bg-white text-[17px] font-bold text-[#1E2B22] hover:border-[#2E7D4F]">+</button>
          <button type="button" onClick={() => camera.zoomBy(1.25)} aria-label={L3("Thu nhỏ", "Zoom out", "Zoom arrière")}
                  className="grid h-9 w-9 place-items-center rounded-full border border-[#DCD6C6] bg-white text-[17px] font-bold text-[#1E2B22] hover:border-[#2E7D4F]">−</button>
          <button type="button" onClick={() => { setFocus(null); camera.overview(); }} aria-label={L3("Nhìn toàn máy", "Whole machine", "Machine entière")}
                  className="grid h-9 w-9 place-items-center rounded-full border border-[#DCD6C6] bg-white text-[#1E2B22] hover:border-[#2E7D4F]">⤢</button>
        </div>
      </div>

      <aside className="w-full shrink-0 overflow-y-auto rounded-[18px] border border-[#E3DFD3] bg-white p-4 lg:w-[300px]"
             style={{ maxHeight: height }} aria-live="polite">
        {focus ? (
          <>
            <h3 className="font-display text-[20px] font-semibold text-[#1E2B22]">{title}</h3>
            {renderRows(rows)}
          </>
        ) : (
          <>
            <h3 className="font-display text-[20px] font-semibold text-[#1E2B22]">
              {L3("Bấm vào một bộ phận", "Tap a part", "Touchez une pièce")}
            </h3>
            <p className="mt-2 text-[14.5px] leading-relaxed text-[#55604F]">
              {L3("Bấm màn hình hoặc thân máy để xem thông số. Kéo để xoay quanh, lăn chuột để phóng to.",
                  "Tap the screen or the body to read its specs. Drag to move around, scroll to zoom.",
                  "Touchez l'écran ou le châssis pour lire ses caractéristiques. Faites glisser, molette pour zoomer.")}
            </p>
          </>
        )}
      </aside>
    </div>
  );
}
