// "Inside the machine": the product's own photo, one button per part of the machine, and the
// shop's spec rows of the part that is picked.
//
// The photo is the one the catalogue stores for this product (product.image_url, the shop's own
// shot, the same as on the cards). Nothing is placed ON the photo: shop pictures differ in angle
// and often carry printed text, so any zone drawn over one picture would be wrong on the next.
// An earlier version did that with coordinates measured by hand on one laptop and was removed
// in T7. The buttons work the same for every product of the six categories.
//
// Rows and parts come from GET /api/products/{id}/specs; the short figure on a button is a number
// the API read from a named row (`normalized`), or the shop's first row of that part.
import { useEffect, useState } from "react";
import { tri } from "../../../i18n/LanguageContext";
import { formatNum } from "../../../lib/format";
import ProductThumb from "../common/ProductThumb";

/** Title of a part (spec_normalize.PARTS in db-search), in the visitor's language. */
export function partTitle(part, L3) {
  return {
    screen: L3("Màn hình", "Screen", "Écran"),
    chip: L3("Vi xử lý & đồ hoạ", "Processor & graphics", "Processeur & graphismes"),
    memory: L3("Bộ nhớ & lưu trữ", "Memory & storage", "Mémoire & stockage"),
    camera: L3("Camera", "Cameras", "Caméras"),
    sound: L3("Âm thanh", "Sound", "Son"),
    connectivity: L3("Cổng & kết nối", "Ports & connections", "Ports & connexions"),
    battery_body: L3("Pin & thân máy", "Battery & body", "Batterie & châssis"),
    made: L3("Ra mắt & nơi sản xuất", "Launch & where it is made", "Sortie & fabrication"),
    other: L3("Tính năng khác", "Other features", "Autres fonctions"),
    info: L3("Thông tin chung", "About this model", "À propos du modèle"),
  }[part] || part;
}

/** TGDĐ and ĐMX separate the items of one cell with "|". */
export const shown = (value) => String(value ?? "").split("|").map((s) => s.trim()).filter(Boolean).join(" · ");

export function Rows({ rows }) {
  return (
    <dl className="mt-3 divide-y divide-[#EDE6D5]">
      {rows.map((r, i) => (
        <div key={`${r.key}-${i}`} className="grid grid-cols-[minmax(96px,38%)_1fr] gap-3 py-2.5">
          <dt className="text-[14px] text-[#8b7f66]">{r.key}</dt>
          <dd className="text-[15px] font-semibold leading-snug text-[#2a2316]">{shown(r.value)}</dd>
        </div>
      ))}
    </dl>
  );
}

/** The short figure under a part's name on its button, or null when the page did not give one. */
export function partNote(part, rows, normalized = {}, lang = "en") {
  const v = (field) => (normalized[field] ? normalized[field].value : null);
  const num = (x, digits = 2) => formatNum(x, lang, digits);
  const size = (gb) => (gb === null ? null : gb < 1 ? `${num(gb * 1024, 0)} MB` : `${num(gb, 0)} GB`);
  const weight = (kg) => (kg === null ? null : kg < 1 ? `${num(kg * 1000, 1)} g` : `${num(kg, 2)} kg`);
  const join = (...xs) => xs.filter(Boolean).join(" · ") || null;
  switch (part) {
    case "screen":
      return v("screen_inch") !== null ? `${num(v("screen_inch"))}"` : null;
    case "memory":
      return join(size(v("ram_gb")), size(v("storage_gb")));
    case "battery_body":
      return join(v("battery_wh") !== null ? `${num(v("battery_wh"), 1)} Wh`
        : v("battery_mah") !== null ? `${num(v("battery_mah"), 0)} mAh` : null, weight(v("weight_kg")));
    case "made":
      return join(v("origin"), v("release_year") !== null ? String(v("release_year")) : null);
    case "chip":
      return rows[0] ? shown(rows[0].value) : null;
    default:
      return null;
  }
}

export default function PartsExplorer({ product, parts = [], normalized = {}, lang, height = 420 }) {
  const L3 = tri(lang);
  // open on the first part, so the panel never starts empty
  const [picked, setPicked] = useState(parts[0]?.part || null);
  useEffect(() => { setPicked(parts[0]?.part || null); }, [parts]);
  const current = parts.find((p) => p.part === picked) || parts[0];

  return (
    <div className="flex min-h-0 flex-col gap-3 lg:flex-row">
      <div className="flex min-w-0 flex-1 flex-col gap-3">
        <div className="overflow-hidden rounded-[18px] border border-[#E3DFD3] bg-[#F3EFE4]"
             style={{ height: Math.round(height * 0.58) }}>
          <ProductThumb product={product} className="h-full" rounded="rounded-[18px]" standIn={false} tone="find" />
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label={L3("Bộ phận", "Parts", "Pièces")}>
          {parts.map((p) => {
            const on = current && p.part === current.part;
            const note = partNote(p.part, p.rows, normalized, lang);
            return (
              <button key={p.part} type="button" aria-pressed={on} data-part={p.part} onClick={() => setPicked(p.part)}
                      className={`max-w-full rounded-[14px] border px-3 py-1.5 text-left transition ${on
                        ? "border-[#1B4332] bg-[#1B4332] text-white"
                        : "border-[#DCD6C6] bg-white text-[#1E2B22] hover:border-[#2E7D4F]"}`}>
                <span className="block text-[14px] font-semibold leading-tight">{partTitle(p.part, L3)}</span>
                {note && (
                  <span className={`block max-w-[220px] truncate text-[12.5px] leading-tight ${on ? "text-[#BFE0C8]" : "text-[#6B7468]"}`}>
                    {note}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      <aside className="w-full shrink-0 overflow-y-auto rounded-[18px] border border-[#E3DFD3] bg-white p-4 lg:w-[340px]"
             style={{ maxHeight: height }} aria-live="polite">
        {current && (
          <>
            <h3 className="font-display text-[20px] font-semibold text-[#1E2B22]">{partTitle(current.part, L3)}</h3>
            <Rows rows={current.rows} />
          </>
        )}
      </aside>
    </div>
  );
}
