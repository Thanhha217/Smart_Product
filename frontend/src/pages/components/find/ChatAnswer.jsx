// One answer of the Ask AI chat, rendered from the same page spec as the shareable full page
// (/assistant/:id, PageRenderer): every number was filled in by the backend from the database
// (page_spec.fill_text) or comes straight from a product row (co2e_kg, price_vnd). Nothing here
// computes a CO₂ figure. The page is too wide for the chat window, so the recommendations become a
// compact list and the other sections (formula, lifecycle, charts, stats, savings, sources) open
// on demand under "Details".
import { useState } from "react";
import { Link } from "react-router-dom";
import { tri, useI18n } from "../../../i18n/LanguageContext";
import { explore } from "../../../i18n/explore";
import { formatPrice, normalizeProduct } from "../../../lib/data";
import { formatKg } from "../../../lib/format";
import { addToCart } from "../../../lib/cart";
import { assistantShareUrl } from "../../../lib/askAi";
import { PlanPanel, WarningsBanner } from "../assistant/PageRenderer";
import { SECTION_COMPONENTS } from "../assistant/sections/Sections";
import ProductThumb from "../common/ProductThumb";
import Icon from "../ui/Icon";

function ProductRow({ raw, reason, best, lang }) {
  const { t } = useI18n();
  const p = normalizeProduct(raw);
  if (!p) return null;
  return (
    <li className={`flex gap-3 rounded-2xl border bg-white p-2.5 ${best ? "border-[#2E7D4F] ring-2 ring-[#2E7D4F]/10" : "border-[#E6E2D6]"}`}>
      <Link to={`/product/${p.product_id}`} className="shrink-0" tabIndex={-1} aria-hidden="true">
        <ProductThumb product={p} size={64} tone="soft" />
      </Link>
      <div className="min-w-0 flex-1">
        <Link to={`/product/${p.product_id}`} className="line-clamp-2 text-[14.5px] font-semibold leading-snug text-[#1E2B22] hover:text-[#1F5D3A] hover:underline">
          {p.name}
        </Link>
        <p className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[13px] text-[#4B554A]">
          {p.co2e_kg !== null
            ? <span className="rounded-full bg-[#EAF4EC] px-2 py-0.5 font-semibold text-[#1E2B22]">{formatKg(p.co2e_kg, lang)} kg CO₂e</span>
            : <span className="rounded-full bg-[#f3f4f6] px-2 py-0.5">{t("common.noCo2")}</span>}
          <span>{formatPrice(p.price_vnd, lang)}</span>
          {p.platform && <span className="text-[#6B7468]">· {p.platform}</span>}
        </p>
        {reason && <p className="mt-1.5 rounded-lg bg-[#f6f3ea] px-2.5 py-1.5 text-[13px] leading-snug text-[#374151]">{reason}</p>}
      </div>
    </li>
  );
}

export default function ChatAnswer({ turn, onAsk, onEdit, busy }) {
  const { t, lang } = useI18n();
  const L3 = tri(lang);
  const X = explore(lang);
  const [details, setDetails] = useState(false);
  const [added, setAdded] = useState(false);
  const [copied, setCopied] = useState(false);
  const page = turn.page;
  const products = page.products || {};
  const rec = page.sections?.find((s) => s.type === "recommendations");
  const recIds = (rec?.product_ids || Object.keys(products)).filter((id) => products[id]);
  const best = products[recIds[0]];
  const others = (page.sections || []).filter((s) => s.type !== "recommendations" && SECTION_COMPONENTS[s.type]);

  const share = async () => {
    const url = assistantShareUrl(turn.id);
    try {
      await navigator.clipboard.writeText(url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      window.prompt(t("action.copyPrompt"), url);
    }
  };
  const pill = "inline-flex items-center gap-1.5 rounded-full border border-[#E1DCCD] bg-white px-3 py-1.5 text-[13px] font-semibold text-[#1E2B22] hover:border-[#2E7D4F]";

  return (
    <div className="flex flex-col gap-2.5" data-testid="chat-answer">
      <WarningsBanner warnings={page.warnings} />
      <div className="rounded-2xl rounded-tl-md border border-[#DCEBD9] bg-[#F3F9F2] px-3.5 py-3">
        <p className="whitespace-pre-line text-[15px] leading-relaxed text-[#1E2B22]">{page.summary || t("page.noSummary")}</p>
        <p className="mt-1.5 text-[12px] leading-snug text-[#6B7468]">{t("assistant.disclaimer")}</p>
      </div>

      <PlanPanel plan={page.plan} onAsk={onAsk} busy={busy} onEdit={onEdit} compact />

      {recIds.length > 0 ? (
        <section aria-label={t("page.recommendations")}>
          <h3 className="mb-1.5 text-[14px] font-semibold text-[#1E2B22]">{t("page.recommendations")}</h3>
          <ul className="flex flex-col gap-2">
            {recIds.map((id, i) => <ProductRow key={id} raw={products[id]} reason={rec?.reasons?.[id]} best={i === 0} lang={lang} />)}
          </ul>
        </section>
      ) : (
        <p className="rounded-xl bg-white px-3 py-2 text-[14px] text-[#4B554A]">{X.noResultsTitle}. {X.noResultsBody}</p>
      )}

      <div className="flex flex-wrap gap-1.5">
        {recIds.length >= 2 && (
          <Link className={pill} to={`/compare?ids=${recIds.slice(0, 4).join(",")}`}><Icon name="scale" size={14} />{t("action.compare")}</Link>
        )}
        {best && (
          <button type="button" className={pill} onClick={() => { addToCart(best, 1); setAdded(true); }}>
            <Icon name="cart" size={14} />{added ? t("cart.added") : t("cart.addTest")}
          </button>
        )}
        {turn.id && (
          <button type="button" className={pill} onClick={share}><Icon name="link" size={14} />{copied ? t("action.copied") : t("action.share")}</button>
        )}
      </div>

      {others.length > 0 && (
        <div className="rounded-2xl border border-[#E6E2D6] bg-white">
          <button type="button" aria-expanded={details} onClick={() => setDetails((d) => !d)}
                  className="flex w-full items-center justify-between gap-2 px-3.5 py-2.5 text-left text-[14px] font-semibold text-[#1F5D3A]">
            {L3("Chi tiết: công thức CO₂, vòng đời, biểu đồ, nguồn", "Details: CO₂ formula, lifecycle, charts, sources")}
            <span aria-hidden="true">{details ? "▴" : "▾"}</span>
          </button>
          {details && (
            <div className="chat-details flex flex-col gap-3 border-t border-[#EFEBDF] p-2.5">
              {others.map((section, i) => {
                const Component = SECTION_COMPONENTS[section.type];
                return <div key={`${section.type}-${i}`} className="min-w-0"><Component section={section} products={products} /></div>;
              })}
            </div>
          )}
        </div>
      )}

      {page.meta && (
        <p className="text-right text-[11.5px] text-[#9AA096]">
          {t("page.meta", { model: page.meta.model || "–", ms: page.meta.latency_ms ?? "–", fails: page.meta.number_check_failures ?? 0 })}
        </p>
      )}
    </div>
  );
}
