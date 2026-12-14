// /carbon-registry and /carbon-registry/:serial — the SIMULATED carbon credit registry.
// Entries come only from confirmed test orders (assistant/carbon_registry.py); the page shows the
// server's figures and its hash-chain check, and computes nothing itself.
import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api/client";
import { useI18n } from "../i18n/LanguageContext";
import { useShopText } from "../i18n/shop";
import { formatDate } from "../lib/data";
import { formatKg } from "../lib/format";
import { CARBON_MARKET_SOURCES } from "../lib/carbonMarketSources";
import { safeUrl } from "./components/common/CarbonOffset";
import { EmptyState, ErrorState } from "./components/common/States";

const short = (h) => (typeof h === "string" ? `${h.slice(0, 10)}…${h.slice(-6)}` : "");

function SimNote() {
  const st = useShopText();
  return <p role="note" className="rounded-xl bg-[#fff8eb] px-4 py-3 text-[14.5px] font-medium text-[#7c4a03]">{st("registry.simulated")}</p>;
}

function ChainStatus({ verify }) {
  const st = useShopText();
  if (!verify) return null;
  return verify.ok
    ? <span className="text-[#1F5D3A] font-semibold">{st("registry.chainOk", { n: verify.checked })}</span>
    : <span className="text-[#b42318] font-semibold">{st("registry.chainBroken", { seq: verify.broken_seq })}</span>;
}

export function LegalContext() {
  const { lang } = useI18n();
  const st = useShopText();
  return (
    <section className="rounded-2xl bg-white border border-[#ebe6d8] p-5 flex flex-col gap-3" aria-label={st("registry.legalTitle")}>
      <h2 className="text-[17px] font-semibold">{st("registry.legalTitle")}</h2>
      <p className="text-[14px] text-[#4b5563]">{st("registry.legalNote")}</p>
      <ul className="flex flex-col gap-2 text-[14.5px]">
        {CARBON_MARKET_SOURCES.map((s) => (
          <li key={s.id}>
            <span className="font-semibold">{s.doc}</span>: {lang === "vi" ? s.vi : s.en}{" "}
            {safeUrl(s.url) && <a href={s.url} target="_blank" rel="noopener noreferrer" className="underline">{st("offset.source")}</a>}
            <span className="text-[#6b7280]"> ({st("registry.accessed", { date: s.accessed })})</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Entry({ serial }) {
  const { lang } = useI18n();
  const st = useShopText();
  const [state, setState] = useState({ status: "loading", data: null });
  useEffect(() => {
    let alive = true;
    api.getCarbonRegistryEntry(serial)
      .then((d) => alive && setState({ status: "success", data: d }))
      .catch((e) => alive && setState({ status: e?.status === 404 ? "notfound" : "error", data: null }));
    return () => { alive = false; };
  }, [serial]);
  if (state.status === "loading") return <div className="h-40 rounded-2xl bg-white border border-[#ebe6d8] animate-pulse" aria-busy="true" />;
  if (state.status === "notfound") return <EmptyState icon="leaf" title={st("registry.notFound")}><Link to="/carbon-registry" className="btn-primary">{st("registry.back")}</Link></EmptyState>;
  if (state.status === "error") return <ErrorState onRetry={() => setState({ status: "loading", data: null })} />;
  const e = state.data;
  const lines = Array.isArray(e.lines) ? e.lines : [];
  return (
    <section className="rounded-2xl bg-white border border-[#ebe6d8] p-5 flex flex-col gap-3">
      <h2 className="text-[18px] font-semibold break-all">{st("registry.entryTitle", { serial: e.serial })}</h2>
      <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-[14.5px]">
        <dt className="text-[#6b7280]">{st("registry.col.type")}</dt><dd>{st(`registry.type.${e.type || "retire_on_confirm"}`)}</dd>
        <dt className="text-[#6b7280]">{st("registry.col.date")}</dt><dd>{formatDate(e.at || e.retired_at, lang, true) || e.at || e.retired_at}</dd>
        <dt className="text-[#6b7280]">{st("registry.col.kg")}</dt><dd className="font-semibold text-[#1F5D3A]">{formatKg(e.co2e_kg, lang)}</dd>
        {e.price_vnd_per_kg ? <><dt className="text-[#6b7280]">{st("xch.price")}</dt><dd>{formatKg(e.price_vnd_per_kg, lang)} {st("xch.col.price")}</dd></> : null}
        {e.from ? <><dt className="text-[#6b7280]">{st("registry.from")}</dt><dd className="font-mono text-[12.5px]">{e.from}</dd></> : null}
        {e.to ? <><dt className="text-[#6b7280]">{st("registry.to")}</dt><dd className="font-mono text-[12.5px]">{e.to}</dd></> : null}
        {e.order_id ? <><dt className="text-[#6b7280]">{st("registry.col.order")}</dt><dd className="break-all"><Link to={`/orders/${encodeURIComponent(e.order_id)}`} className="underline">{e.order_id}</Link></dd></> : null}
        <dt className="text-[#6b7280]">{st("registry.col.hash")}</dt><dd className="font-mono text-[12.5px] break-all">{e.hash}</dd>
        <dt className="text-[#6b7280]">{st("registry.prevHash")}</dt><dd className="font-mono text-[12.5px] break-all">{e.prev_hash}</dd>
        <dt className="text-[#6b7280]">{st("registry.chain")}</dt><dd><ChainStatus verify={e.verify} /></dd>
      </dl>
      {lines.length > 0 && (
        <div>
          <h3 className="font-semibold text-[15px]">{st("registry.products")}</h3>
          <ul className="text-[14.5px]">
            {lines.map((l) => (
              <li key={l.product_id}>
                <Link to={`/product/${encodeURIComponent(l.product_id)}`} className="underline">{l.quantity} × {l.name || l.product_id}</Link>
                {l.co2e_kg !== null && l.co2e_kg !== undefined ? ` · ${formatKg(l.co2e_kg * l.quantity, lang)} kg CO₂e` : ""}
              </li>
            ))}
          </ul>
        </div>
      )}
      <Link to="/carbon-registry" className="text-[15px] font-medium text-[#1F5D3A] underline">{st("registry.back")}</Link>
    </section>
  );
}

function Listing() {
  const { lang } = useI18n();
  const st = useShopText();
  const [state, setState] = useState({ status: "loading", data: null });
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    let alive = true;
    setState({ status: "loading", data: null });
    api.getCarbonRegistry(50)
      .then((d) => alive && setState({ status: "success", data: d }))
      .catch(() => alive && setState({ status: "error", data: null }));
    return () => { alive = false; };
  }, [retry]);
  if (state.status === "loading") return <div className="h-40 rounded-2xl bg-white border border-[#ebe6d8] animate-pulse" aria-busy="true" />;
  if (state.status === "error") return <ErrorState onRetry={() => setRetry((n) => n + 1)} />;
  const d = state.data;
  const items = Array.isArray(d.items) ? d.items : [];
  return (
    <>
      <section className="grid gap-3 sm:grid-cols-3">
        <div className="rounded-2xl bg-white border border-[#ebe6d8] p-4"><p className="text-[13.5px] text-[#6b7280]">{st("registry.entries")}</p><p className="text-[22px] font-bold">{d.entries}</p></div>
        <div className="rounded-2xl bg-white border border-[#ebe6d8] p-4"><p className="text-[13.5px] text-[#6b7280]">{st("registry.total")}</p><p className="text-[22px] font-bold text-[#1F5D3A]">{formatKg(d.retired_co2e_kg, lang)} kg</p></div>
        <div className="rounded-2xl bg-white border border-[#ebe6d8] p-4"><p className="text-[13.5px] text-[#6b7280]">{st("registry.chain")}</p><p className="text-[16px]"><ChainStatus verify={d.verify} /></p></div>
      </section>
      {items.length === 0 ? (
        <EmptyState icon="leaf" title={st("registry.empty")} />
      ) : (
        <div className="overflow-x-auto rounded-2xl bg-white border border-[#ebe6d8]">
          <table className="w-full text-[14.5px]">
            <thead className="text-left text-[#6b7280]">
              <tr>{["serial", "type", "date", "kg", "order", "hash"].map((c) => <th key={c} className="px-4 py-2 font-medium">{st(`registry.col.${c}`)}</th>)}</tr>
            </thead>
            <tbody className="divide-y divide-[#efece2]">
              {items.map((e) => (
                <tr key={e.serial}>
                  <td className="px-4 py-2"><Link to={`/carbon-registry/${encodeURIComponent(e.serial)}`} className="underline font-medium">{e.serial}</Link></td>
                  <td className="px-4 py-2 whitespace-nowrap">{st(`registry.type.${e.type || "retire_on_confirm"}`)}</td>
                  <td className="px-4 py-2 whitespace-nowrap">{formatDate(e.at || e.retired_at, lang, true) || e.at || e.retired_at}</td>
                  <td className="px-4 py-2">{formatKg(e.co2e_kg, lang)}</td>
                  <td className="px-4 py-2">{e.order_id ? <Link to={`/orders/${encodeURIComponent(e.order_id)}`} className="underline">{String(e.order_id).slice(0, 8)}</Link> : "–"}</td>
                  <td className="px-4 py-2 font-mono text-[12.5px]">{short(e.hash)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

export default function CarbonRegistry() {
  const { serial } = useParams();
  const st = useShopText();
  return (
    <main className="page-wrap flex flex-col gap-5 max-w-5xl">
      <header>
        <h1 className="page-title">{st("registry.title")}</h1>
        <p className="page-lead">{st("registry.lead")}</p>
      </header>
      <SimNote />
      {serial ? <Entry serial={serial} /> : <Listing />}
      <LegalContext />
    </main>
  );
}
