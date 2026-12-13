// Simulated carbon offset on a TEST order. Every number comes from the server (assistant/carbon_offset.py):
// the page computes nothing, and shows the price and rate with their source links and dates.
import { useI18n } from "../../../i18n/LanguageContext";
import { useShopText } from "../../../i18n/shop";
import { formatPrice } from "../../../lib/data";
import { formatKg } from "../../../lib/format";

const safeUrl = (u) => (typeof u === "string" && /^https:\/\//.test(u) ? u : null);

function SourceLink({ href }) {
  const st = useShopText();
  const url = safeUrl(href);
  return url ? (
    <> · <a href={url} target="_blank" rel="noopener noreferrer" className="underline">{st("offset.source")}</a></>
  ) : null;
}

/** What the offset is made of: amount, price, rate, sources, scope note. `offset` is the server's object. */
export function OffsetDetails({ offset }) {
  const { lang } = useI18n();
  const st = useShopText();
  if (!offset) return null;
  if (!offset.available) {
    const key = `offset.reason.${offset.reason}`;
    const text = st(key);
    return <p className="text-[14px] text-[#7c4a03]">{text === key ? st("offset.reason.no_price_source") : text}</p>;
  }
  return (
    <div className="flex flex-col gap-1 text-[14px] text-[#4b5563]">
      <p className="text-[15px] font-semibold text-[#1F5D3A]">
        {st("offset.amount", { amount: formatPrice(offset.amount_vnd, lang), kg: formatKg(offset.covered_co2e_kg, lang) })}
      </p>
      <p>
        {st("offset.price", { price: formatKg(offset.price_usd_per_t, lang), date: offset.price_accessed })}
        {offset.price_label ? ` · ${offset.price_label}` : ""}
        <SourceLink href={offset.price_source} />
      </p>
      <p>
        {st("offset.fx", { fx: formatKg(offset.fx_vnd_per_usd, lang), date: offset.fx_date })}
        <SourceLink href={offset.fx_source} />
      </p>
      {offset.excluded_items > 0 && <p>{st("offset.excluded", { n: offset.excluded_items })}</p>}
      <p className="text-[13.5px]">{st("offset.note")}</p>
    </div>
  );
}

/** Checkout block: the opt-in box. `quote` = { status: "loading"|"success"|"error", data }. */
export function OffsetChoice({ quote, checked, onChange }) {
  const st = useShopText();
  const available = quote.status === "success" && quote.data?.available;
  if (quote.status === "error") return null; // the order works without it
  return (
    <section className="rounded-2xl bg-white border border-[#ebe6d8] p-5 flex flex-col gap-2" aria-label={st("offset.title")}>
      <h2 className="text-[16px] font-semibold">{st("offset.title")}</h2>
      {quote.status === "loading" ? (
        <p className="text-[14px] text-[#6b7280]" aria-busy="true">{st("offset.loading")}</p>
      ) : (
        <>
          {available && (
            <label className="flex items-start gap-2 text-[15px] cursor-pointer">
              <input type="checkbox" className="mt-1" checked={checked} onChange={(e) => onChange(e.target.checked)} />
              <span>{st("offset.toggle")}</span>
            </label>
          )}
          <OffsetDetails offset={quote.data} />
        </>
      )}
    </section>
  );
}
