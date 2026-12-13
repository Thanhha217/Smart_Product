// Test-mode phone sign-in dialog (assistant/sim_auth.py). No SMS is sent: the server returns the code
// and this dialog shows it, with a label saying so. Only a masked number is kept in the browser.
import { useEffect, useRef, useState } from "react";
import { api } from "../../../api/client";
import { useShopText } from "../../../i18n/shop";
import { looksLikeVnMobile, setSession } from "../../../lib/simSession";

function errText(st, e) {
  const key = `auth.err.${e?.code}`;
  const v = st(key);
  return v === key ? st("auth.err.generic") : v;
}

export default function PhoneLogin({ onClose, onSignedIn }) {
  const st = useShopText();
  const [step, setStep] = useState("phone");
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [sent, setSent] = useState(null);       // answer of request-code
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState(null);
  const [wait, setWait] = useState(0);
  const first = useRef(null);

  useEffect(() => { first.current?.focus(); }, [step]);
  useEffect(() => {
    if (wait <= 0) return undefined;
    const t = setTimeout(() => setWait((w) => w - 1), 1000);
    return () => clearTimeout(t);
  }, [wait]);
  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const ask = async (e) => {
    e?.preventDefault();
    if (busy) return;
    if (!looksLikeVnMobile(phone)) { setErr(st("auth.err.invalid_phone")); return; }
    setBusy(true); setErr(null);
    try {
      const r = await api.requestSimCode(phone);
      setSent(r); setStep("code"); setCode(""); setWait(r.resend_after_s || 60);
    } catch (e2) {
      setErr(errText(st, e2));
    } finally { setBusy(false); }
  };

  const verify = async (e) => {
    e.preventDefault();
    if (busy) return;
    setBusy(true); setErr(null);
    try {
      const r = await api.verifySimCode(phone, code);
      setSession(r);
      onSignedIn?.(r.account);
      onClose();
    } catch (e2) {
      setErr(errText(st, e2));
    } finally { setBusy(false); }
  };

  const input = "w-full rounded-lg !bg-[#0b1410] !border-[#2a3a31] border px-3 py-2.5 text-[16px] !text-white outline-none focus:border-[#4fd18b]";
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div role="dialog" aria-modal="true" aria-labelledby="sim-login-title" className="w-full max-w-sm rounded-2xl bg-[#121d17] border border-[#2a3a31] p-5 text-[#e6efe9] shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <h2 id="sim-login-title" className="text-[18px] font-semibold">{st("auth.title")}</h2>
          <button type="button" onClick={onClose} aria-label={st("auth.close")} className="text-[#8aa596] hover:text-white text-[20px] leading-none">×</button>
        </div>
        <p role="note" className="mt-3 rounded-lg bg-[#3a2a08] px-3 py-2 text-[13.5px] text-[#ffd58a]">{st("auth.testNote")}</p>
        {step === "phone" ? (
          <form onSubmit={ask} className="mt-4 flex flex-col gap-3" aria-label={st("auth.title")}>
            <label className="flex flex-col gap-1 text-[14px] text-[#b8cabf]">{st("auth.phone")}
              <input ref={first} type="tel" inputMode="tel" autoComplete="tel" placeholder="0912 345 678" required maxLength={20}
                value={phone} onChange={(e) => setPhone(e.target.value)} className={input} />
            </label>
            <button type="submit" disabled={busy} aria-busy={busy} className="rounded-lg bg-[#2ebd85] py-2.5 font-semibold text-[#06110b] disabled:opacity-60">
              {busy ? st("auth.sending") : st("auth.getCode")}
            </button>
          </form>
        ) : (
          <form onSubmit={verify} className="mt-4 flex flex-col gap-3" aria-label={st("auth.enterCode")}>
            <p className="text-[14px] text-[#b8cabf]">{st("auth.codeFor", { phone: sent?.phone_masked })}</p>
            {sent?.test_code && (
              <div className="rounded-lg border border-dashed border-[#ffd58a] px-3 py-2 text-center">
                <div className="text-[12.5px] text-[#ffd58a]">{st("auth.testCode")}</div>
                <div className="font-mono text-[26px] tracking-[0.3em] text-white" data-testid="sim-test-code">{sent.test_code}</div>
              </div>
            )}
            <label className="flex flex-col gap-1 text-[14px] text-[#b8cabf]">{st("auth.enterCode")}
              <input ref={first} inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required
                value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} className={`${input} font-mono tracking-[0.3em]`} />
            </label>
            <button type="submit" disabled={busy || code.length !== 6} aria-busy={busy} className="rounded-lg bg-[#2ebd85] py-2.5 font-semibold text-[#06110b] disabled:opacity-60">
              {busy ? st("auth.sending") : st("auth.signIn")}
            </button>
            <div className="flex justify-between text-[13.5px]">
              <button type="button" className="text-[#8aa596] underline" onClick={() => { setStep("phone"); setErr(null); }}>{st("auth.changePhone")}</button>
              <button type="button" className="text-[#8aa596] underline disabled:no-underline disabled:opacity-60" disabled={wait > 0 || busy} onClick={ask}>
                {wait > 0 ? st("auth.resendIn", { s: wait }) : st("auth.resend")}
              </button>
            </div>
          </form>
        )}
        {err && <p role="alert" className="mt-3 text-[14px] text-[#ff8a95]">{err}</p>}
      </div>
    </div>
  );
}
