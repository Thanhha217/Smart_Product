// /carbon-exchange — the SIMULATED carbon credit exchange (assistant/sim_exchange.py).
// Test wallet per browser (lib/simTrader.js), units only from confirmed offset orders, prices typed
// in by demo users. The page shows the server's book, wallet and trades and computes nothing itself.
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useI18n } from "../i18n/LanguageContext";
import { useShopText } from "../i18n/shop";
import { formatDate } from "../lib/data";
import { formatKg } from "../lib/format";
import { ErrorState } from "./components/common/States";

const card = "rounded-2xl bg-white border border-[#ebe6d8] p-5";
const vnd = (n, lang) => (n === null || n === undefined ? "–" : new Intl.NumberFormat(lang === "vi" ? "vi-VN" : "en-US").format(n));

function errText(st, e) {
  const key = `xch.err.${e?.code}`;
  const v = st(key);
  return v === key ? st("xch.err.generic") : v;
}

function Levels({ title, rows, lang, tone }) {
  const st = useShopText();
  return (
    <div className="min-w-0">
      <h3 className={`font-semibold text-[15px] ${tone}`}>{title}</h3>
      {rows.length === 0 ? <p className="text-[14px] text-[#6b7280]">{st("xch.emptySide")}</p> : (
        <table className="w-full text-[14.5px]">
          <thead className="text-[#6b7280] text-left"><tr><th className="py-1 font-medium">{st("xch.col.price")}</th><th className="py-1 font-medium text-right">{st("xch.col.kg")}</th></tr></thead>
          <tbody>{rows.map((r) => <tr key={r.price_vnd_per_kg}><td className={`py-0.5 ${tone}`}>{vnd(r.price_vnd_per_kg, lang)}</td><td className="py-0.5 text-right">{formatKg(r.amount_kg, lang)}</td></tr>)}</tbody>
        </table>
      )}
    </div>
  );
}

export function OrderForm({ available, onDone }) {
  const { lang } = useI18n();
  const st = useShopText();
  const [side, setSide] = useState("buy");
  const [amount, setAmount] = useState("");
  const [price, setPrice] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState(null);
  const submit = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true);
    setMsg(null);
    try {
      const r = await api.placeSimOrder({ side, amount_kg: Number(amount), price_vnd_per_kg: Number(price) });
      setMsg({ ok: true, text: r.trades?.length ? st("xch.filled", { n: r.trades.length }) : st("xch.resting") });
      setAmount("");
      onDone();
    } catch (err) {
      setMsg({ ok: false, text: errText(st, err) });
    } finally {
      setBusy(false);
    }
  };
  return (
    <form className={`${card} flex flex-col gap-3`} onSubmit={submit} aria-label={st("xch.place")}>
      <h2 className="text-[17px] font-semibold">{st("xch.place")}</h2>
      <div role="radiogroup" className="flex gap-2">
        {["buy", "sell"].map((s) => (
          <button key={s} type="button" role="radio" aria-checked={side === s} onClick={() => setSide(s)}
            className={`flex-1 rounded-xl px-3 py-2 font-semibold border ${side === s ? (s === "buy" ? "bg-[#1F5D3A] text-white border-[#1F5D3A]" : "bg-[#b45309] text-white border-[#b45309]") : "bg-white border-[#d9d4c4]"}`}>
            {st(`xch.${s}`)}
          </button>
        ))}
      </div>
      <label className="flex flex-col gap-1 text-[14.5px]">{st("xch.amount")}
        <input inputMode="decimal" type="number" min="0.001" step="0.001" required value={amount} onChange={(e) => setAmount(e.target.value)} className="rounded-xl border border-[#d9d4c4] px-3 py-2" />
      </label>
      {side === "sell" && available !== null && <p className="text-[13.5px] text-[#6b7280]">{st("xch.available")}: {formatKg(available, lang)} kg</p>}
      <label className="flex flex-col gap-1 text-[14.5px]">{st("xch.price")}
        <input inputMode="numeric" type="number" min="1" step="1" required value={price} onChange={(e) => setPrice(e.target.value)} className="rounded-xl border border-[#d9d4c4] px-3 py-2" />
      </label>
      <button type="submit" className="btn-primary justify-center" disabled={busy} aria-busy={busy}>{busy ? st("xch.sending") : st("xch.submit")}</button>
      {msg && <p role={msg.ok ? "status" : "alert"} className={`text-[14.5px] ${msg.ok ? "text-[#1F5D3A]" : "text-[#b42318]"}`}>{msg.text}</p>}
    </form>
  );
}

function Wallet({ wallet, onDone }) {
  const { lang } = useI18n();
  const st = useShopText();
  const [amount, setAmount] = useState("");
  const [msg, setMsg] = useState(null);
  const retire = async (e) => {
    e.preventDefault();
    setMsg(null);
    try {
      await api.retireSimUnits({ amount_kg: Number(amount) });
      setMsg({ ok: true, text: st("xch.retired") });
      setAmount("");
      onDone();
    } catch (err) {
      setMsg({ ok: false, text: errText(st, err) });
    }
  };
  const cancel = async (id) => {
    try { await api.cancelSimOrder(id); onDone(); } catch (err) { setMsg({ ok: false, text: errText(st, err) }); }
  };
  return (
    <section className={`${card} flex flex-col gap-3`} aria-label={st("xch.wallet")}>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-[17px] font-semibold">{st("xch.wallet")}</h2>
        <span className="font-mono text-[12.5px] text-[#6b7280]">{st("xch.walletId", { id: wallet.trader })}</span>
      </div>
      <dl className="grid grid-cols-3 gap-2 text-center">
        {[["xch.balance", wallet.balance_kg], ["xch.reserved", wallet.reserved_kg], ["xch.available", wallet.available_kg]].map(([k, v]) => (
          <div key={k} className="rounded-xl bg-[#f6f3ea] p-2"><dt className="text-[13px] text-[#6b7280]">{st(k)}</dt><dd className="text-[18px] font-bold text-[#1F5D3A]">{formatKg(v, lang)} kg</dd></div>
        ))}
      </dl>
      {wallet.balance_kg === 0 && <p className="text-[14px] text-[#4b5563]">{st("xch.howToGet")} <Link to="/search" className="underline">{st("cmp.goSearch")}</Link></p>}
      {wallet.available_kg > 0 && (
        <form onSubmit={retire} className="flex flex-wrap items-end gap-2" aria-label={st("xch.retire")}>
          <label className="flex flex-col gap-1 text-[14px]">{st("xch.retire")} (kg)
            <input type="number" min="0.001" step="0.001" max={wallet.available_kg} required value={amount} onChange={(e) => setAmount(e.target.value)} className="rounded-xl border border-[#d9d4c4] px-3 py-2 w-40" />
          </label>
          <button type="submit" className="btn-secondary">{st("xch.retireBtn")}</button>
        </form>
      )}
      {msg && <p role={msg.ok ? "status" : "alert"} className={`text-[14.5px] ${msg.ok ? "text-[#1F5D3A]" : "text-[#b42318]"}`}>{msg.text}</p>}
      {wallet.open_orders.length > 0 && (
        <div>
          <h3 className="font-semibold text-[15px]">{st("xch.myOrders")}</h3>
          <ul className="divide-y divide-[#efece2] text-[14.5px]">
            {wallet.open_orders.map((o) => (
              <li key={o.id} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
                <span>{st(`xch.${o.side}`)} · {formatKg(o.left_kg, lang)}/{formatKg(o.amount_kg, lang)} kg · {vnd(o.price_vnd_per_kg, lang)} {st("xch.col.price")}</span>
                <button type="button" className="text-[#b42318] underline" onClick={() => cancel(o.id)}>{st("xch.cancel")}</button>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

export default function CarbonExchange() {
  const { lang } = useI18n();
  const st = useShopText();
  const [state, setState] = useState({ status: "loading", book: null, wallet: null });
  const load = useCallback(() => {
    Promise.all([api.getSimBook(), api.getSimWallet()])
      .then(([book, wallet]) => setState({ status: "success", book, wallet }))
      .catch(() => setState((s) => ({ ...s, status: s.book ? "success" : "error" })));
  }, []);
  useEffect(() => {
    load();
    const t = setInterval(load, 5000);   // other demo users trade too
    return () => clearInterval(t);
  }, [load]);

  return (
    <main className="page-wrap flex flex-col gap-5 max-w-6xl">
      <header>
        <h1 className="page-title">{st("xch.title")}</h1>
        <p className="page-lead">{st("xch.lead")}</p>
      </header>
      <p role="note" className="rounded-xl bg-[#fff8eb] px-4 py-3 text-[14.5px] font-medium text-[#7c4a03]">{st("xch.simulated")}</p>
      {state.status === "loading" && <div className="h-48 rounded-2xl bg-white border border-[#ebe6d8] animate-pulse" aria-busy="true" />}
      {state.status === "error" && <ErrorState onRetry={load} />}
      {state.status === "success" && (
        <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_360px] items-start">
          <div className="flex flex-col gap-5 min-w-0">
            <section className={`${card} flex flex-col gap-3`} aria-label={st("xch.book")}>
              <div className="flex flex-wrap items-baseline justify-between gap-2">
                <h2 className="text-[17px] font-semibold">{st("xch.book")}</h2>
                <span className="text-[14px] text-[#4b5563]">{state.book.last_price_vnd_per_kg ? st("xch.lastPrice", { p: vnd(state.book.last_price_vnd_per_kg, lang) }) : st("xch.noTrade")}</span>
              </div>
              <div className="grid grid-cols-2 gap-4">
                <Levels title={st("xch.bids")} rows={state.book.bids} lang={lang} tone="text-[#1F5D3A]" />
                <Levels title={st("xch.asks")} rows={state.book.asks} lang={lang} tone="text-[#b45309]" />
              </div>
            </section>
            <section className={card} aria-label={st("xch.trades")}>
              <h2 className="text-[17px] font-semibold mb-2">{st("xch.trades")}</h2>
              {state.book.trades.length === 0 ? <p className="text-[14px] text-[#6b7280]">{st("xch.noTrade")}</p> : (
                <div className="overflow-x-auto">
                  <table className="w-full text-[14.5px]">
                    <thead className="text-left text-[#6b7280]"><tr>
                      <th className="py-1 font-medium">{st("xch.col.time")}</th><th className="py-1 font-medium">{st("xch.col.kg")}</th>
                      <th className="py-1 font-medium">{st("xch.col.price")}</th><th className="py-1 font-medium">{st("registry.col.serial")}</th></tr></thead>
                    <tbody className="divide-y divide-[#efece2]">
                      {state.book.trades.map((t) => (
                        <tr key={t.serial}>
                          <td className="py-1 whitespace-nowrap">{formatDate(t.at, lang, true) || t.at}</td>
                          <td className="py-1">{formatKg(t.amount_kg, lang)}</td>
                          <td className="py-1">{vnd(t.price_vnd_per_kg, lang)}</td>
                          <td className="py-1"><Link to={`/carbon-registry/${encodeURIComponent(t.serial)}`} className="underline">{t.serial}</Link></td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
              <p className="mt-3 text-[14px] text-[#4b5563]">{st("xch.registry")} <Link to="/carbon-registry" className="underline">{st("registry.title")}</Link></p>
            </section>
          </div>
          <div className="flex flex-col gap-5">
            <Wallet wallet={state.wallet} onDone={load} />
            <OrderForm available={state.wallet.available_kg} onDone={load} />
          </div>
        </div>
      )}
    </main>
  );
}
