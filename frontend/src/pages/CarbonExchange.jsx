// /carbon-exchange — the SIMULATED carbon credit exchange (assistant/sim_exchange.py), laid out like a
// trading screen: ticker, order book with depth, price chart, order panel, orders / history tabs.
// Wallet: the signed-in account (test-mode phone sign-in, lib/simSession.js) or, without sign-in,
// this browser's anonymous wallet (lib/simTrader.js). Units come only from confirmed offset orders,
// prices are typed in by demo users. Every figure shown comes from the server; nothing is filled in.
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api/client";
import { useI18n } from "../i18n/LanguageContext";
import { useShopText } from "../i18n/shop";
import { formatDate } from "../lib/data";
import { clearSession, useSimSession } from "../lib/simSession";
import PhoneLogin from "./components/exchange/PhoneLogin";
import PriceChart, { DOWN, UP } from "./components/exchange/PriceChart";
import { ErrorState } from "./components/common/States";

const panel = "rounded-lg bg-[#0e1813] border border-[#1f2c25]";
const LEVELS = 12;
const num = (n, lang, max = 3) =>
  n === null || n === undefined ? "–" : new Intl.NumberFormat(lang === "vi" ? "vi-VN" : "en-US", { maximumFractionDigits: max }).format(n);

function errText(st, e) {
  const key = `xch.err.${e?.code}`;
  const v = st(key);
  return v === key ? st("xch.err.generic") : v;
}

function Ticker({ market, lang }) {
  const st = useShopText();
  const m = market || {};
  const ch = m.change_24h_pct;
  const stats = [
    ["xch.t.change", ch === null || ch === undefined ? "–" : `${ch > 0 ? "▲ +" : ch < 0 ? "▼ " : ""}${num(ch, lang, 2)}%`],
    ["xch.t.high", num(m.high_24h, lang)],
    ["xch.t.low", num(m.low_24h, lang)],
    ["xch.t.volume", `${num(m.volume_24h_kg, lang)} kg`],
    ["xch.t.trades", num(m.trades_24h, lang)],
  ];
  return (
    <div className={`${panel} flex flex-wrap items-center gap-x-6 gap-y-1.5 px-3 py-2`} aria-label={st("xch.ticker")}>
      <div className="flex items-center gap-2">
        <span className="text-[17px] font-bold text-white">CO₂e-SIM<span className="text-[#6f8a7b]">/VND</span></span>
        <span className="rounded bg-[#3a2a08] px-1.5 py-0.5 text-[11px] font-bold tracking-wide text-[#ffd58a]">{st("xch.simBadge")}</span>
      </div>
      <div>
        <div className="text-[21px] font-bold leading-none font-mono" style={{ color: ch > 0 ? UP : ch < 0 ? DOWN : "#fff" }}>{num(m.last_price_vnd_per_kg, lang)}</div>
        <div className="text-[11.5px] text-[#6f8a7b]">{st("xch.t.last")}</div>
      </div>
      {stats.map(([k, v]) => (
        <div key={k}>
          <div className="text-[11.5px] text-[#6f8a7b]">{st(k)}</div>
          <div className="text-[13px] font-mono" style={{ color: k === "xch.t.change" && ch ? (ch > 0 ? UP : DOWN) : "#d5e3da" }}>{v}</div>
        </div>
      ))}
    </div>
  );
}

function BookSide({ rows, side, lang, max }) {
  const color = side === "ask" ? DOWN : UP;
  const shown = side === "ask" ? rows.slice(0, LEVELS).reverse() : rows.slice(0, LEVELS);   // best prices meet at the spread
  return (
    <ul className="flex flex-col">
      {shown.map((r) => (
        <li key={r.price_vnd_per_kg} className="relative grid grid-cols-3 px-2.5 py-[2px] text-[12.5px] font-mono hover:bg-[#16231c]">
          <span aria-hidden="true" className="absolute inset-y-0 right-0 opacity-20" style={{ width: `${(r.cum_kg / max) * 100}%`, background: color }} />
          <span className="relative" style={{ color }}>{num(r.price_vnd_per_kg, lang)}</span>
          <span className="relative text-right text-[#d5e3da]">{num(r.amount_kg, lang)}</span>
          <span className="relative text-right text-[#8aa596]">{num(r.cum_kg, lang)}</span>
        </li>
      ))}
    </ul>
  );
}

function OrderBook({ book, lang }) {
  const st = useShopText();
  const max = Math.max(0.001, ...book.asks.slice(0, LEVELS).map((r) => r.cum_kg), ...book.bids.slice(0, LEVELS).map((r) => r.cum_kg));
  const bestAsk = book.asks[0]?.price_vnd_per_kg;
  const bestBid = book.bids[0]?.price_vnd_per_kg;
  const lastSide = book.trades[0]?.taker_side || null;
  return (
    <section className={`${panel} flex flex-col min-w-0`} aria-label={st("xch.book")}>
      <h2 className="px-2.5 py-1.5 border-b border-[#1f2c25] text-[13px] font-semibold text-[#e6efe9]">{st("xch.book")}</h2>
      <div className="grid grid-cols-3 px-2.5 py-1 text-[11px] text-[#6f8a7b]">
        <span>{st("xch.col.price")}</span><span className="text-right">{st("xch.col.kg")}</span><span className="text-right">{st("xch.col.total")}</span>
      </div>
      <div className="min-h-[220px] flex flex-col justify-end">
        {book.asks.length === 0 ? <p className="px-2.5 py-2 text-[12.5px] text-[#6f8a7b]">{st("xch.asks")}: {st("xch.emptySide")}</p> : <BookSide rows={book.asks} side="ask" lang={lang} max={max} />}
      </div>
      <div className="flex items-baseline justify-between border-y border-[#1f2c25] px-2.5 py-1.5">
        <span className="font-mono text-[17px] font-bold" style={{ color: lastSide === "sell" ? DOWN : lastSide === "buy" ? UP : "#fff" }}>
          {num(book.last_price_vnd_per_kg, lang)}{lastSide === "sell" ? " ↓" : lastSide === "buy" ? " ↑" : ""}
        </span>
        <span className="text-[11.5px] text-[#8aa596]">
          {bestAsk && bestBid ? st("xch.spread", { p: num(bestAsk - bestBid, lang) }) : st("xch.lastShort")}
        </span>
      </div>
      <div className="min-h-[220px]">
        {book.bids.length === 0 ? <p className="px-2.5 py-2 text-[12.5px] text-[#6f8a7b]">{st("xch.bids")}: {st("xch.emptySide")}</p> : <BookSide rows={book.bids} side="bid" lang={lang} max={max} />}
      </div>
    </section>
  );
}

function RecentTrades({ trades, lang }) {
  const st = useShopText();
  return (
    <section className={`${panel} flex flex-col min-w-0`} aria-label={st("xch.trades")}>
      <h2 className="px-2.5 py-1.5 border-b border-[#1f2c25] text-[13px] font-semibold text-[#e6efe9]">{st("xch.trades")}</h2>
      <div className="grid grid-cols-3 px-2.5 py-1 text-[11px] text-[#6f8a7b]">
        <span>{st("xch.col.price")}</span><span className="text-right">kg</span><span className="text-right">{st("xch.col.time")}</span>
      </div>
      {trades.length === 0 ? <p className="px-2.5 pb-2 text-[12.5px] text-[#6f8a7b]">{st("xch.noTrade")}</p> : (
        <ul className="max-h-[260px] overflow-y-auto pb-1">
          {trades.map((t) => (
            <li key={t.serial} className="grid grid-cols-3 px-2.5 py-[2px] text-[12.5px] font-mono">
              <Link to={`/carbon-registry/${encodeURIComponent(t.serial)}`} title={t.serial}
                style={{ color: t.taker_side === "sell" ? DOWN : t.taker_side === "buy" ? UP : "#d5e3da" }}>
                {num(t.price_vnd_per_kg, lang)}{t.taker_side === "sell" ? " ↓" : t.taker_side === "buy" ? " ↑" : ""}
              </Link>
              <span className="text-right text-[#d5e3da]">{num(t.amount_kg, lang)}</span>
              <span className="text-right text-[#8aa596]">{new Date(t.at).toLocaleTimeString(lang === "vi" ? "vi-VN" : "en-GB", { hour12: false })}</span>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export function OrderForm({ available, onDone, lastPrice = null }) {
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
  const total = Number(amount) > 0 && Number(price) > 0 ? Math.round(Number(amount) * Number(price)) : null;
  const field = "w-full rounded-lg !bg-[#0b1410] !border-[#2a3a31] border px-3 py-2 !text-white font-mono outline-none focus:border-[#4fd18b]";
  return (
    <form className={`${panel} flex flex-col gap-2.5 p-2.5`} onSubmit={submit} aria-label={st("xch.place")}>
      <div role="radiogroup" aria-label={st("xch.place")} className="grid grid-cols-2 rounded-lg bg-[#0b1410] p-1">
        {["buy", "sell"].map((s) => (
          <button key={s} type="button" role="radio" aria-checked={side === s} onClick={() => setSide(s)}
            className={`rounded-md py-1.5 text-[14px] font-semibold ${side === s ? (s === "buy" ? "bg-[#1f9d6a] text-white" : "bg-[#d9404f] text-white") : "text-[#8aa596]"}`}>
            {st(`xch.${s}`)}
          </button>
        ))}
      </div>
      <p className="text-[12px] text-[#6f8a7b]">{st("xch.limitOnly")}</p>
      <label className="flex flex-col gap-1 text-[12.5px] text-[#8aa596]">
        <span className="flex justify-between">{st("xch.price")}
          {lastPrice !== null && <button type="button" className="underline" onClick={() => setPrice(String(lastPrice))}>{st("xch.useLast")}</button>}
        </span>
        <input inputMode="numeric" type="number" min="1" step="1" required value={price} onChange={(e) => setPrice(e.target.value)} className={field} />
      </label>
      <label className="flex flex-col gap-1 text-[12.5px] text-[#8aa596]">{st("xch.amount")}
        <input inputMode="decimal" type="number" min="0.001" step="0.001" required value={amount} onChange={(e) => setAmount(e.target.value)} className={field} />
      </label>
      {side === "sell" && available !== null && available > 0 && (
        <div className="grid grid-cols-4 gap-1">
          {[25, 50, 75, 100].map((p) => (
            <button key={p} type="button" className="rounded bg-[#16231c] py-1 text-[12px] text-[#b8cabf] hover:bg-[#24352c]"
              onClick={() => setAmount(String(Math.floor((available * p) / 100 * 1000) / 1000))}>{p}%</button>
          ))}
        </div>
      )}
      <div className="flex justify-between text-[12.5px] text-[#8aa596]">
        <span>{side === "sell" ? st("xch.available") : st("xch.simValue")}</span>
        <span className="font-mono text-[#d5e3da]">{side === "sell" ? `${num(available, lang)} kg` : total === null ? "–" : `${num(total, lang)} đ`}</span>
      </div>
      <button type="submit" disabled={busy} aria-busy={busy}
        className={`rounded-lg py-2.5 font-semibold text-white disabled:opacity-60 ${side === "buy" ? "bg-[#1f9d6a]" : "bg-[#d9404f]"}`}>
        {busy ? st("xch.sending") : st(side === "buy" ? "xch.submitBuy" : "xch.submitSell")}
      </button>
      {msg && <p role={msg.ok ? "status" : "alert"} className={`text-[13.5px] ${msg.ok ? "text-[#4fd18b]" : "text-[#ff8a95]"}`}>{msg.text}</p>}
    </form>
  );
}

function Account({ session, wallet, onLogin, onLogout, onDone }) {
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
  return (
    <section className={`${panel} flex flex-col gap-2 p-2.5`} aria-label={st("xch.wallet")}>
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <div className="text-[14px] font-semibold text-[#e6efe9]">{session ? session.phone_masked : st("xch.browserWallet")}</div>
          <div className="font-mono text-[11.5px] text-[#6f8a7b] truncate">{st("xch.walletId", { id: wallet.trader })}</div>
        </div>
        {session
          ? <button type="button" onClick={onLogout} className="shrink-0 whitespace-nowrap rounded-md border border-[#2a3a31] px-2.5 py-1 text-[12.5px] text-[#b8cabf]">{st("auth.signOut")}</button>
          : <button type="button" onClick={onLogin} className="shrink-0 whitespace-nowrap rounded-md bg-[#2ebd85] px-3 py-1.5 text-[13px] font-semibold text-[#06110b]">{st("auth.signIn")}</button>}
      </div>
      {!session && <p className="text-[12.5px] text-[#8aa596]">{st("xch.anonNote")}</p>}
      <dl className="grid grid-cols-3 gap-2">
        {[["xch.balance", wallet.balance_kg], ["xch.reserved", wallet.reserved_kg], ["xch.available", wallet.available_kg]].map(([k, v]) => (
          <div key={k} className="rounded-lg bg-[#0b1410] p-2"><dt className="text-[11.5px] text-[#6f8a7b]">{st(k)}</dt><dd className="font-mono text-[14.5px] text-white">{num(v, lang)} kg</dd></div>
        ))}
      </dl>
      {wallet.balance_kg === 0 && <p className="text-[12.5px] text-[#8aa596]">{st("xch.howToGet")} <Link to="/search" className="underline text-[#b8cabf]">{st("cmp.goSearch")}</Link></p>}
      {wallet.available_kg > 0 && (
        <form onSubmit={retire} className="flex items-end gap-2" aria-label={st("xch.retire")}>
          <label className="flex flex-1 flex-col gap-1 text-[12.5px] text-[#8aa596]">{st("xch.retire")} (kg)
            <input type="number" min="0.001" step="0.001" max={wallet.available_kg} required value={amount} onChange={(e) => setAmount(e.target.value)}
              className="rounded-lg !bg-[#0b1410] !border-[#2a3a31] border px-3 py-1.5 !text-white font-mono" />
          </label>
          <button type="submit" className="rounded-lg border border-[#2a3a31] px-3 py-1.5 text-[13px] text-[#e6efe9]">{st("xch.retireBtn")}</button>
        </form>
      )}
      {msg && <p role={msg.ok ? "status" : "alert"} className={`text-[13.5px] ${msg.ok ? "text-[#4fd18b]" : "text-[#ff8a95]"}`}>{msg.text}</p>}
    </section>
  );
}

const TYPE_KEY = { issue: "registry.type.issue", trade: "registry.type.trade", retire: "registry.type.retire" };

function Tabs({ wallet, lang, onDone }) {
  const st = useShopText();
  const [tab, setTab] = useState("open");
  const [err, setErr] = useState(null);
  const cancel = async (id) => {
    setErr(null);
    try { await api.cancelSimOrder(id); onDone(); } catch (e) { setErr(errText(st, e)); }
  };
  const th = "py-1.5 px-2 font-medium text-left";
  const td = "py-1.5 px-2 font-mono";
  const tabs = [["open", st("xch.myOrders"), wallet.open_orders.length], ["history", st("xch.history"), null]];
  return (
    <section className={`${panel} min-w-0`} aria-label={st("xch.activity")}>
      <div role="tablist" className="flex gap-1 border-b border-[#1f2c25] px-2">
        {tabs.map(([k, label, count]) => (
          <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
            className={`px-3 py-2 text-[13.5px] font-medium border-b-2 -mb-px ${tab === k ? "border-[#2ebd85] text-white" : "border-transparent text-[#8aa596]"}`}>
            {label}{count ? ` (${count})` : ""}
          </button>
        ))}
      </div>
      <div className="overflow-x-auto text-[13px] text-[#d5e3da]" role="tabpanel">
        {tab === "open" && (wallet.open_orders.length === 0 ? <p className="p-3 text-[#6f8a7b]">{st("xch.noOpen")}</p> : (
          <table className="w-full">
            <thead className="text-[11.5px] text-[#6f8a7b]"><tr><th className={th}>{st("xch.col.time")}</th><th className={th}>{st("xch.col.side")}</th><th className={th}>{st("xch.col.price")}</th><th className={th}>{st("xch.col.left")}</th><th className={th} /></tr></thead>
            <tbody>{wallet.open_orders.map((o) => (
              <tr key={o.id} className="border-t border-[#16231c]">
                <td className={td}>{formatDate(o.created_at, lang, true) || o.created_at}</td>
                <td className="py-1.5 px-2 font-semibold" style={{ color: o.side === "buy" ? UP : DOWN }}>{st(`xch.${o.side}`)}</td>
                <td className={td}>{num(o.price_vnd_per_kg, lang)}</td>
                <td className={td}>{num(o.left_kg, lang)} / {num(o.amount_kg, lang)} kg</td>
                <td className="py-1.5 px-2 text-right"><button type="button" className="text-[#ff8a95] underline" onClick={() => cancel(o.id)}>{st("xch.cancel")}</button></td>
              </tr>))}</tbody>
          </table>
        ))}
        {tab === "history" && ((wallet.history || []).length === 0 ? <p className="p-3 text-[#6f8a7b]">{st("xch.noHistory")}</p> : (
          <table className="w-full">
            <thead className="text-[11.5px] text-[#6f8a7b]"><tr><th className={th}>{st("xch.col.time")}</th><th className={th}>{st("registry.col.type")}</th><th className={th}>kg</th><th className={th}>{st("xch.col.price")}</th><th className={th}>{st("registry.col.serial")}</th></tr></thead>
            <tbody>{wallet.history.map((e) => (
              <tr key={e.serial} className="border-t border-[#16231c]">
                <td className={td}>{formatDate(e.at, lang, true) || e.at}</td>
                <td className="py-1.5 px-2">{e.type === "trade" ? st(e.to === wallet.trader ? "xch.bought" : "xch.sold") : st(TYPE_KEY[e.type] || "registry.type.retire_on_confirm")}</td>
                <td className={td}>{num(e.co2e_kg, lang)}</td>
                <td className={td}>{e.price_vnd_per_kg ? num(e.price_vnd_per_kg, lang) : "–"}</td>
                <td className="py-1.5 px-2"><Link to={`/carbon-registry/${encodeURIComponent(e.serial)}`} className="underline text-[#b8cabf]">{e.serial}</Link></td>
              </tr>))}</tbody>
          </table>
        ))}
        {err && <p role="alert" className="p-3 text-[#ff8a95]">{err}</p>}
      </div>
    </section>
  );
}

export default function CarbonExchange() {
  const { lang } = useI18n();
  const st = useShopText();
  const session = useSimSession();
  const [interval, setIntervalKey] = useState("1h");
  const [login, setLogin] = useState(false);
  const [full, setFull] = useState(false);
  useEffect(() => {
    if (!full) return undefined;
    const onKey = (e) => { if (e.key === "Escape" && !login) setFull(false); };
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";   // the shell behind must not scroll
    window.addEventListener("keydown", onKey);
    return () => { document.body.style.overflow = prev; window.removeEventListener("keydown", onKey); };
  }, [full, login]);
  const [state, setState] = useState({ status: "loading", book: null, wallet: null, market: null });
  const load = useCallback(() => {
    Promise.all([api.getSimBook(), api.getSimWallet(), api.getSimMarket(interval)])
      .then(([book, wallet, market]) => setState({ status: "success", book, wallet, market }))
      .catch((e) => {
        if (e?.code === "session_expired") { clearSession(); return; }   // reload as the browser wallet
        setState((s) => ({ ...s, status: s.book ? "success" : "error" }));
      });
  }, [interval]);
  useEffect(() => {
    load();
    const t = setInterval(load, 5000);   // other demo users trade too
    return () => clearInterval(t);
  }, [load, session?.token]);
  const logout = async () => {
    try { await api.simLogout(); } catch { /* the token is dropped here anyway */ }
    clearSession();
  };

  return (
    <main className="page-wrap flex flex-col gap-3 max-w-[1600px] min-w-0">
      <div className={`min-w-0 bg-[#08100c] flex flex-col gap-2 text-[#e6efe9] ${full ? "fixed inset-0 z-[70] overflow-y-auto p-2 sm:p-3" : "rounded-2xl p-2.5 sm:p-3"}`}
        role={full ? "dialog" : undefined} aria-modal={full || undefined} aria-label={full ? st("xch.title") : undefined}>
        <header className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            <h1 className={`${full ? "text-[16px]" : "text-[20px]"} font-bold text-white`}>{st("xch.title")}</h1>
            {!full && <p className="text-[13px] text-[#8aa596] max-w-3xl">{st("xch.lead")}</p>}
          </div>
          <div className="flex items-center gap-2">
          <button type="button" onClick={() => setFull((f) => !f)} aria-pressed={full}
            className="rounded-lg border border-[#2a3a31] px-3 py-1.5 text-[13px] text-[#b8cabf] hover:text-white">
            {full ? `✕ ${st("xch.exitFull")}` : `⤢ ${st("xch.full")}`}
          </button>
          {session
            ? <span className="rounded-full border border-[#2a3a31] px-3 py-1 text-[13px] text-[#b8cabf]">{st("auth.signedInAs", { phone: session.phone_masked })}</span>
            : <button type="button" onClick={() => setLogin(true)} className="rounded-lg bg-[#2ebd85] px-4 py-2 text-[14px] font-semibold text-[#06110b]">{st("auth.signInPhone")}</button>}
          </div>
        </header>
        <p role="note" className="rounded-lg bg-[#3a2a08] px-3 py-1.5 text-[12.5px] font-medium text-[#ffd58a]">{st("xch.simulated")}</p>
        {state.status === "loading" && <div className="h-64 rounded-xl bg-[#0e1813] animate-pulse" aria-busy="true" />}
        {state.status === "error" && <div className="rounded-xl bg-white p-4"><ErrorState onRetry={load} /></div>}
        {state.status === "success" && (
          <>
            <Ticker market={state.market} lang={lang} />
            <div className="grid grid-cols-1 gap-2 md:grid-cols-[250px_minmax(0,1fr)] xl:grid-cols-[250px_minmax(0,1fr)_300px] items-start min-w-0">
              <OrderBook book={state.book} lang={lang} />
              <div className="flex flex-col gap-2 min-w-0">
                <div className={panel}><PriceChart market={state.market} interval={interval} onInterval={setIntervalKey} lang={lang} /></div>
                <Tabs wallet={state.wallet} lang={lang} onDone={load} />
              </div>
              <div className="flex flex-col gap-2 md:col-span-2 xl:col-span-1 md:grid md:grid-cols-2 xl:flex">
                <OrderForm available={state.wallet.available_kg} onDone={load} lastPrice={state.book.last_price_vnd_per_kg} />
                <Account session={session} wallet={state.wallet} onLogin={() => setLogin(true)} onLogout={logout} onDone={load} />
                <RecentTrades trades={state.book.trades} lang={lang} />
              </div>
            </div>
            <p className="text-[12.5px] text-[#8aa596]">{st("xch.registry")} <Link to="/carbon-registry" className="underline text-[#b8cabf]">{st("registry.title")}</Link></p>
          </>
        )}
      </div>
      {login && <PhoneLogin onClose={() => setLogin(false)} />}
    </main>
  );
}
