// "Change" on the CO₂ method page: the same search as Find products (GET /api/search, which
// understands price, category and "low CO₂" in the typed words), limited to products that have a
// CO₂ figure, plus the category chips. With nothing typed it shows the suggestions (recently viewed
// products and the greenest product of each category). Picking a product swaps the worked example.
import { useEffect, useRef, useState } from "react";
import { api } from "../../../api/client";
import { tri } from "../../../i18n/LanguageContext";
import { useShopText } from "../../../i18n/shop";
import { formatCount, normalizeList } from "../../../lib/data";
import { formatKg } from "../../../lib/format";
import ProductThumb from "../common/ProductThumb";
import { InlineSpinner } from "../common/States";

export const PAGE = 12;
const CHIP_ORDER = ["laptops", "monitors", "tablets", "smartphones", "smartwatches", "headphones"];
const SHORT = { smartwatches: ["Đồng hồ", "Watches"], headphones: ["Tai nghe", "Headphones"] };

function sourceLabel(source, L3) {
  if (source === "manufacturer") return L3("số hãng", "published");
  if (source === "neighbor_average") return L3("mẫu giống", "similar products");
  if (source === "category_model") return L3("mức giữa của loại", "category level");
  if (source === "lifecycle_formula") return L3("công thức", "formula");
  if (source === "eeio_price") return L3("theo giá", "price-based");
  return null;
}

function Row({ product, on, onPick, lang }) {
  const L3 = tri(lang);
  const src = sourceLabel(product.co2e_source, L3);
  return (
    <button type="button" onClick={() => onPick(product.product_id)} aria-pressed={on}
            className={`flex w-full items-center gap-3 rounded-xl border px-2.5 py-2 text-left transition ${on ? "border-[#2E7D4F] bg-[#F7FBF6]" : "border-transparent hover:bg-[#F1F7EF]"}`}>
      <ProductThumb product={product} size={40} rounded="rounded-lg" standIn={false} />
      <span className="min-w-0 flex-1">
        <span className="block truncate text-[14.5px] font-semibold text-[#1E2B22]">{product.name}</span>
        <span className="block truncate text-[12.5px] text-[#6B7468]">{[product.platform, src].filter(Boolean).join(" · ") || "—"}</span>
      </span>
      {product.co2e_kg !== null && product.co2e_kg !== undefined && (
        <span className="shrink-0 rounded-full bg-[#E4F1E6] px-2 py-0.5 text-[12.5px] font-bold text-[#1F5D3A]">
          {formatKg(product.co2e_kg, lang)} kg
        </span>
      )}
    </button>
  );
}

export default function MethodProductSearch({ suggestions = [], current, onPick, lang }) {
  const L3 = tri(lang);
  const st = useShopText();
  const li = lang === "vi" ? 0 : 1;
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [page, setPage] = useState(1);
  const [cats, setCats] = useState([]);
  const [res, setRes] = useState({ status: "idle", items: [], total: null });
  const input = useRef(null);
  const seq = useRef(0);

  useEffect(() => { input.current?.focus(); }, []);
  useEffect(() => {
    let alive = true;
    api.getCategories?.()
      .then((d) => alive && setCats((Array.isArray(d?.categories) ? d.categories : []).map((c) => c.category)
        .sort((a, b) => ((CHIP_ORDER.indexOf(a) + 100) % 100) - ((CHIP_ORDER.indexOf(b) + 100) % 100))))
      .catch(() => {});
    return () => { alive = false; };
  }, []);

  const text = q.replace(/\s+/g, " ").trim();
  const searching = text.length >= 2 || Boolean(category);

  // search as you type (debounced); a newer query cancels the one in flight, "more" appends a page
  useEffect(() => {
    if (!searching) { setRes({ status: "idle", items: [], total: null }); return undefined; }
    const id = ++seq.current;
    const ctl = new AbortController();
    const timer = setTimeout(() => {
      setRes((r) => ({ ...r, status: page > 1 ? "more" : "loading" }));
      const params = { q: text, category, has_co2: true, page, page_size: PAGE };
      if (!text) params.sort = "complete"; // same rule as Find: no words → full information first
      api.search(params, { signal: ctl.signal })
        .then((data) => {
          if (id !== seq.current) return;
          const items = normalizeList(data?.items).filter((p) => p.co2e_kg !== null && p.co2e_kg !== undefined);
          setRes((r) => ({ status: "done", items: page > 1 ? [...r.items, ...items] : items,
                           total: typeof data?.total === "number" ? data.total : null }));
        })
        .catch((e) => { if (id === seq.current && e?.code !== "cancelled") setRes((r) => ({ ...r, status: "error" })); });
    }, page > 1 ? 0 : 300);
    return () => { clearTimeout(timer); ctl.abort(); };
  }, [text, category, page, searching]); // eslint-disable-line react-hooks/exhaustive-deps

  const catLabel = (slug) => (SHORT[slug] ? SHORT[slug][li] : (st(`cat.${slug}`) === `cat.${slug}` ? slug : st(`cat.${slug}`)));
  const chip = (on) => `rounded-full border px-3 py-1 text-[13.5px] font-medium transition ${on ? "border-[#1B4332] bg-[#1B4332] text-white" : "border-[#DCD7C9] bg-white text-[#1E2B22] hover:border-[#2E7D4F]"}`;
  const list = searching ? res.items : suggestions;
  const more = searching && res.total !== null && res.items.length < res.total;

  return (
    <div className="flex flex-col gap-2.5">
      <input ref={input} type="search" value={q} onChange={(e) => { setQ(e.target.value); setPage(1); }}
             placeholder={L3("Tìm như trang Tìm sản phẩm: tên, hãng, giá, “CO₂ thấp”…", "Search like Find products: name, brand, price, “low CO₂”…")}
             aria-label={L3("Tìm sản phẩm làm ví dụ", "Search a product for the example")}
             className="h-11 w-full rounded-[12px] border border-[#DCD7C9] bg-white px-3 text-[15px] focus:border-[#2E7D4F] focus:outline-none" />
      {cats.length > 0 && (
        <div className="flex flex-wrap gap-1.5" role="group" aria-label={L3("Loại sản phẩm", "Category")}>
          <button type="button" className={chip(!category)} aria-pressed={!category} onClick={() => { setCategory(""); setPage(1); }}>{L3("Tất cả", "All")}</button>
          {cats.map((c) => (
            <button key={c} type="button" className={chip(category === c)} aria-pressed={category === c}
                    onClick={() => { setCategory(category === c ? "" : c); setPage(1); }}>{catLabel(c)}</button>
          ))}
        </div>
      )}
      <p className="px-1 text-[13px] text-[#6B7468]" aria-live="polite">
        {!searching ? L3("Gợi ý: vừa xem và CO₂ thấp nhất mỗi loại. Gõ để tìm trong toàn bộ sản phẩm có số CO₂.",
                         "Suggestions: recently viewed and the lowest CO₂ of each category. Type to search every product with a CO₂ figure.")
          : res.status === "loading" ? L3("Đang tìm…", "Searching…")
          : res.status === "error" ? L3("Không tìm được, thử lại sau.", "Search failed, try again later.")
          : res.total !== null ? L3(`${formatCount(res.total, lang)} sản phẩm`, `${formatCount(res.total, lang)} products`) : ""}
      </p>
      <div className="max-h-[52vh] overflow-y-auto pr-1">
        {res.status === "loading" && searching ? <InlineSpinner label={L3("Đang tìm", "Searching")} />
          : list.length === 0 ? <p className="px-1 py-3 text-[14px] text-[#6B7468]">
              {searching && res.status === "done" ? L3("Không có sản phẩm nào khớp.", "No product matches.") : L3("Đang tải sản phẩm…", "Loading products…")}
            </p>
          : list.map((p) => <Row key={p.product_id} product={p} on={String(p.product_id) === String(current)} onPick={onPick} lang={lang} />)}
        {more && (
          <button type="button" onClick={() => setPage((n) => n + 1)} disabled={res.status === "more"}
                  className="mt-1 w-full rounded-xl border border-[#DCD7C9] py-2 text-[14px] font-medium text-[#1B4332] hover:border-[#2E7D4F] disabled:opacity-50">
            {res.status === "more" ? L3("Đang tải…", "Loading…") : L3("Xem thêm", "Show more")}
          </button>
        )}
      </div>
    </div>
  );
}
