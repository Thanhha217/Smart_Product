// Test-mode e-wallet of the simulated exchange: a Vietnamese mobile number opens that number's wallet
// (assistant/sim_auth.py phone_wallet), with no sign-in and no code. The number is kept only in this
// page's memory (gone on reload, never in localStorage) and sent as X-Sim-Phone; without a number the
// browser's anonymous wallet (lib/simTrader.js, X-Sim-Trader) is used as before.
import { useEffect, useState } from "react";

let phone = null;
const listeners = new Set();

export function looksLikeVnMobile(raw) {
  return /^(?:\+?84|0)[35789]\d{8}$/.test(String(raw || "").replace(/[\s.\-()]/g, ""));
}

export function maskPhone(raw) {
  const d = String(raw || "").replace(/[\s.\-()]/g, "").replace(/^\+?84/, "0");
  return d.length === 10 ? `${d.slice(0, 4)}***${d.slice(-3)}` : null;
}

export function getWalletPhone() {
  return phone;
}

export function setWalletPhone(raw) {
  phone = raw && looksLikeVnMobile(raw) ? String(raw).replace(/[\s.\-()]/g, "") : null;
  listeners.forEach((fn) => fn(phone));
}

export function onWalletPhoneChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

// Headers for exchange calls: the browser wallet always, the phone wallet when a number is set
// (the server then uses the number's wallet).
export function walletHeaders(getTraderSecret, override = undefined) {
  const p = override === undefined ? phone : override;
  return { "X-Sim-Trader": getTraderSecret(), ...(p ? { "X-Sim-Phone": p } : {}) };
}

export function useWalletPhone() {
  const [p, setP] = useState(() => phone);
  useEffect(() => onWalletPhoneChange(setP), []);
  return p;
}
