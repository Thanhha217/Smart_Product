// "Inside the machine": the parts of one product, read page by page in the book the CO₂ story
// already uses (components/story/Flipbook.jsx -- no new dependency, same paper and page turn).
//
// Every row is the shop's own spec row, word for word (GET /api/products/{id}/specs, filled from
// the product page by the crawler, T7). The API sorts the rows into parts (screen, processor,
// memory...); a part the page says nothing about has no page. No CO₂ per part is shown: nobody
// publishes one.
import { useEffect, useState } from "react";
import { tri } from "../../../i18n/LanguageContext";
import { formatPrice } from "../../../lib/data";
import { formatKg } from "../../../lib/format";
import ProductThumb from "../common/ProductThumb";
import Flipbook from "../story/Flipbook";
import Icon from "../ui/Icon";

/** Title of a part (spec_normalize.PARTS in db-search), in the visitor's language. */
export function partTitle(part, L3) {
  return {
    screen: L3("Màn hình", "The screen", "L'écran"),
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
const shown = (value) => String(value ?? "").split("|").map((s) => s.trim()).filter(Boolean).join(" · ");

export function Rows({ rows }) {
  return (
    <dl className="mt-4 divide-y divide-[#EDE6D5]">
      {rows.map((r, i) => (
        <div key={`${r.key}-${i}`} className="grid grid-cols-[minmax(96px,34%)_1fr] gap-3 py-2.5">
          <dt className="text-[14px] text-[#8b7f66]">{r.key}</dt>
          <dd className="text-[15.5px] font-semibold leading-snug text-[#2a2316]">{shown(r.value)}</dd>
        </div>
      ))}
    </dl>
  );
}

function Head({ eyebrow, title }) {
  return (
    <>
      <p className="text-[12px] font-bold uppercase tracking-[0.16em] text-[#a8976f]">{eyebrow}</p>
      <h3 className="mt-1 font-display text-[26px] font-semibold leading-tight text-[#2a2316]">{title}</h3>
    </>
  );
}

/** Wide enough for a two-page spread? Same breakpoint Flipbook itself uses. */
function useWide() {
  const q = "(min-width: 900px)";
  const [wide, setWide] = useState(() => typeof window !== "undefined" && window.matchMedia(q).matches);
  useEffect(() => {
    const mq = window.matchMedia(q);
    const on = () => setWide(mq.matches);
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return wide;
}

/** A cover, then one page per part the shop's page describes. */
export function buildPages({ product, data, lang }) {
  const L3 = tri(lang);
  const parts = data.parts || [];
  const total = parts.length + 1;
  const n = (i) => L3(`Trang ${i} / ${total}`, `Page ${i} of ${total}`, `Page ${i} / ${total}`);
  const hasCo2 = product.co2e_kg !== null && product.co2e_kg !== undefined;

  return [
    <div key="cover" className="flex h-full flex-col items-center justify-center text-center">
      <div className="w-full max-w-[260px] overflow-hidden rounded-2xl bg-[#F3EFE4]">
        <ProductThumb product={product} className="h-40" rounded="rounded-2xl" standIn={false} />
      </div>
      <p className="mt-5 text-[12px] font-bold uppercase tracking-[0.16em] text-[#a8976f]">
        {L3("Bên trong máy", "Inside the machine", "Dans la machine")}
      </p>
      <h2 className="mt-1 font-display text-[27px] font-semibold leading-tight text-[#2a2316]">
        {product.display_name || product.name}
      </h2>
      <p className="mt-3 text-[15px] text-[#6b6354]">
        {product.price_vnd ? formatPrice(product.price_vnd, lang) : null}
        {product.price_vnd && hasCo2 ? " · " : null}
        {hasCo2 ? `${formatKg(product.co2e_kg, lang)} kg CO₂e` : null}
      </p>
      <p className="mt-5 text-[14px] text-[#8b7f66]">
        {L3("Lật trang để xem từng bộ phận.", "Turn the page to see each part.", "Tournez la page pour voir chaque pièce.")}
      </p>
    </div>,
    ...parts.map((p, i) => (
      <div key={p.part}>
        <Head eyebrow={n(i + 2)} title={partTitle(p.part, L3)} />
        <Rows rows={p.rows} />
      </div>
    )),
  ];
}

export default function TeardownBook({ product, data, lang, height }) {
  const L3 = tri(lang);
  const [index, setIndex] = useState(0);
  const pages = buildPages({ product, data, lang });
  const wide = useWide();
  // On a wide screen the book shows a spread and ignores the odd index (target = index - index % 2),
  // so stepping by one looked like "the page did not change". Step by the spread, and name it.
  const step = wide ? 2 : 1;
  const left = wide ? index - (index % 2) : index;
  const last = pages.length - 1;
  const atEnd = left + step > last;
  const where = wide
    ? `${left + 1}–${Math.min(left + 2, pages.length)} / ${pages.length}`
    : `${index + 1} / ${pages.length}`;

  // Flipbook's own root is `mx-auto` with no width of its own, so it must sit in normal block
  // flow. As a flex child the auto margins beat `stretch` and the book collapses to its spine.
  return (
    <div className="min-h-0 flex-1 overflow-y-auto">
      <Flipbook pages={pages} index={index} onIndex={setIndex} height={height} />
      <div className="mt-3 flex items-center justify-center gap-3">
        <button type="button" onClick={() => setIndex(Math.max(0, left - step))} disabled={left === 0}
                className="grid h-10 w-10 place-items-center rounded-full border border-[#DCD6C6] bg-white text-[#1E2B22] transition hover:border-[#2E7D4F] disabled:opacity-35"
                aria-label={L3("Trang trước", "Previous page", "Page précédente")}>
          <Icon name="arrowRight" size={17} className="rotate-180" />
        </button>
        <p className="min-w-[96px] text-center text-[14px] font-semibold text-[#6b6354]" aria-live="polite">
          {where}
        </p>
        <button type="button" onClick={() => setIndex(Math.min(last, left + step))} disabled={atEnd}
                className="grid h-10 w-10 place-items-center rounded-full border border-[#DCD6C6] bg-white text-[#1E2B22] transition hover:border-[#2E7D4F] disabled:opacity-35"
                aria-label={L3("Trang sau", "Next page", "Page suivante")}>
          <Icon name="arrowRight" size={17} />
        </button>
      </div>
    </div>
  );
}
