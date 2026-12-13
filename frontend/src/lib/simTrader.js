// The simulated exchange wallet of this browser: a random secret kept in localStorage and sent as
// X-Sim-Trader. The server shows only its SHA-256 wallet id. No account, no money: clearing the
// browser storage starts a new, empty wallet.
import { readJson, writeJson } from "./storage";

const KEY = "spf.simTrader";

function randomSecret() {
  if (typeof crypto !== "undefined" && crypto.randomUUID) return crypto.randomUUID();
  const bytes = new Uint8Array(16);
  (typeof crypto !== "undefined" && crypto.getRandomValues ? crypto.getRandomValues(bytes) : bytes.forEach((_, i) => { bytes[i] = Math.floor(Math.random() * 256); }));
  return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
}

const VALID = /^[A-Za-z0-9-]{8,64}$/;
let current = null;   // kept for the page's life too, so blocked storage still gives one wallet per visit

export function getTraderSecret() {
  const saved = readJson(KEY, null);
  if (typeof saved === "string" && VALID.test(saved)) return (current = saved);
  if (!current) current = randomSecret();
  writeJson(KEY, current);
  return current;
}
