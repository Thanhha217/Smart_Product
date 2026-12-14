// Test-mode e-wallet box: type a Vietnamese mobile number, see the simulated carbon units that number
// holds (POST /api/sim-wallet/lookup). No sign-in, no code; every figure comes from the server.
// Units are shown in kg CO2e and in tonnes (1 t = 1 000 kg, a unit conversion only).
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../../../api/client";
import { useI18n } from "../../../i18n/LanguageContext";
import { useShopText } from "../../../i18n/shop";
import { formatDate } from "../../../lib/data";
import { looksLikeVnMobile, setWalletPhone, useWalletPhone } from "../../../lib/phoneWallet";

const num = (n, lang, max = 3) =>
  n === null || n === undefined ? "–" : new Intl.NumberFormat(lang === "vi" ? "vi-VN" : "en-US", { maximumFractionDigits: max }).format(n);

export const tonnes = (kg) => (kg === null || kg === undefined ? null : Math.round(kg) / 1000);

export default function PhoneWallet() {
  const { lang } = useI18n();
  const st = useShopText();
  const saved = useWalletPhone();
  const [phone, setPhone] = useState(saved || "");
  const [state, setState] = useState({ status: "idle", wallet: null, error: null });

  const lookup = useCallback(async (raw) => {
    if (!looksLikeVnMobile(raw)) { setState({ status: "idle", wallet: null, error: "invalid_phone" }); return; }
    setState((s) => ({ ...s, status: "loading", error: null }));
    try {
      const w = await api.lookupSimWallet(raw);
      setWalletPhone(raw);
      setState({ status: "success", wallet: w, error: null });
    } catch (e) {
      setState({ status: "idle", wallet: null, error: e?.code || "generic" });
    }
  }, []);

  useEffect(() => { if (saved) lookup(saved); }, []);   // eslint-disable-line react-hooks/exhaustive-deps

  const change = () => { setWalletPhone(null); setPhone(""); setState({ status: "idle", wallet: null, error: null }); };
  const w = state.wallet;
  const errKey = state.error ? (st(`wallet.err.${state.error}`) === `wallet.err.${state.error}` ? "wallet.err.generic" : `wallet.err.${state.error}`) : null;

  return (
    <section className="flex flex-col gap-3 rounded-lg border border-[#d4d4d4] bg-white p-3" aria-label={st("wallet.title")}>
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-[15px] font-bold text-[#111]">{st("wallet.title")}</h2>
        <span className="rounded bg-[#111] px-1.5 py-0.5 text-[11px] font-bold tracking-wide text-white">{st("wallet.testBadge")}</span>
      </div>
      {!w ? (
        <form className="flex flex-col gap-2" onSubmit={(e) => { e.preventDefault(); lookup(phone.trim()); }}>
          <label className="flex flex-col gap-1 text-[13px] text-[#444]">{st("wallet.phone")}
            <input type="tel" inputMode="tel" autoComplete="off" value={phone} onChange={(e) => setPhone(e.target.value)} placeholder="0912 345 678"
              aria-invalid={Boolean(state.error)}
              className="rounded-md border border-[#bdbdbd] bg-white px-3 py-2 text-[15px] font-mono text-[#111] outline-none focus:border-[#111]" />
          </label>
          <button type="submit" disabled={state.status === "loading"} aria-busy={state.status === "loading"}
            className="rounded-md bg-[#111] py-2 text-[14px] font-semibold text-white disabled:opacity-60">
            {state.status === "loading" ? st("wallet.loading") : st("wallet.open")}
          </button>
        </form>
      ) : (
        <div className="flex flex-col gap-2.5">
          <div className="flex items-center justify-between gap-2">
            <span className="font-mono text-[15px] font-semibold text-[#111]">{w.phone_masked}</span>
            <button type="button" onClick={change} className="text-[13px] text-[#444] underline">{st("wallet.change")}</button>
          </div>
          <div className="rounded-md bg-[#111] p-3 text-white">
            <div className="text-[12px] text-[#bdbdbd]">{st("wallet.holding")}</div>
            <div className="font-mono text-[24px] font-bold leading-tight">{num(w.balance_kg, lang)} <span className="text-[14px] font-normal">kg CO₂e</span></div>
            <div className="font-mono text-[13px] text-[#d4d4d4]">= {num(tonnes(w.balance_kg), lang)} {st("wallet.tonnes")}</div>
          </div>
          <dl className="grid grid-cols-2 gap-2 text-[12.5px]">
            <div className="rounded-md border border-[#e5e5e5] p-2"><dt className="text-[#6b6b6b]">{st("wallet.reserved")}</dt><dd className="font-mono text-[#111]">{num(w.reserved_kg, lang)} kg</dd></div>
            <div className="rounded-md border border-[#e5e5e5] p-2"><dt className="text-[#6b6b6b]">{st("wallet.available")}</dt><dd className="font-mono text-[#111]">{num(w.available_kg, lang)} kg</dd></div>
          </dl>
          {(w.history || []).length === 0 ? (
            <p className="text-[12.5px] text-[#444]">{st("wallet.empty")}</p>
          ) : (
            <div>
              <h3 className="mb-1 text-[12.5px] font-semibold text-[#111]">{st("wallet.recent")}</h3>
              <ul className="flex flex-col divide-y divide-[#eee] text-[12.5px]">
                {w.history.slice(0, 6).map((e) => (
                  <li key={e.serial} className="flex justify-between gap-2 py-1">
                    <span className="text-[#444]">{formatDate(e.at, lang) || e.at} · {st(`wallet.type.${e.type}`) === `wallet.type.${e.type}` ? e.type : st(`wallet.type.${e.type}`)}</span>
                    <Link to={`/carbon-registry/${encodeURIComponent(e.serial)}`} className="font-mono text-[#111] underline" title={e.serial}>{num(e.co2e_kg, lang)} kg</Link>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
      {errKey && <p role="alert" className="text-[13px] text-[#d6262f]">{st(errKey)}</p>}
      <p className="text-[12px] leading-snug text-[#6b6b6b]">{st("wallet.note")}</p>
    </section>
  );
}
