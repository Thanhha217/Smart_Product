// Test-mode phone sign-in for the simulated exchange (assistant/sim_auth.py). The browser keeps the
// session token (header X-Sim-Session) and the masked number only; the full phone number is never
// stored here. Listeners let the exchange page and the shell update when the user signs in or out.
import { useEffect, useState } from "react";
import { readJson, writeJson } from "./storage";

const KEY = "spf.simSession";
const TOKEN = /^[A-Za-z0-9_-]{32,64}$/;
const listeners = new Set();

export function getSession() {
  const s = readJson(KEY, null);
  if (!s || typeof s !== "object" || !TOKEN.test(s.token || "")) return null;
  if (s.expires_at && Date.parse(s.expires_at) < Date.now()) return null;
  return { token: s.token, phone_masked: s.phone_masked || null, account_id: s.account_id || null, expires_at: s.expires_at || null };
}

export function setSession(verifyAnswer) {
  const v = verifyAnswer || {};
  writeJson(KEY, v.session ? { token: v.session, phone_masked: v.account?.phone_masked, account_id: v.account?.id, expires_at: v.expires_at } : null);
  listeners.forEach((fn) => fn(getSession()));
}

export function clearSession() {
  setSession(null);
}

export function onSessionChange(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

// Headers for exchange calls: the browser wallet always, the account session when signed in
// (the server then uses the account's wallet).
export function simHeaders(getTraderSecret) {
  const s = getSession();
  return { "X-Sim-Trader": getTraderSecret(), ...(s ? { "X-Sim-Session": s.token } : {}) };
}

// Vietnamese mobile number check before sending (the server checks again).
export function looksLikeVnMobile(raw) {
  return /^(?:\+?84|0)[35789]\d{8}$/.test(String(raw || "").replace(/[\s.\-()]/g, ""));
}

export function useSimSession() {
  const [session, setS] = useState(() => getSession());
  useEffect(() => onSessionChange(setS), []);
  return session;
}
