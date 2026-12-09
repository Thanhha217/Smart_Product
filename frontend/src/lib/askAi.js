// The Ask AI chat bubble: how any page opens it, and how its conversation survives page changes.
//
// The bubble (GlobalAskAi in components/find/AskAiDock.jsx) is rendered once in App.jsx. Pages
// never navigate to the old /assistant page any more: they call openAskAi(text, { send }).
// The conversation lives in sessionStorage, so it stays while the visitor moves between pages
// and is gone when the tab is closed.

export const ASK_AI_EVENT = "spf:ask-ai";
export const CHAT_KEY = "spf.askai.chat.v1";
export const MAX_TURNS = 12;

// A request made before the bubble listens (e.g. the /assistant redirect on first load, whose
// effect runs before the bubble's) waits here until the bubble mounts and takes it.
let pending = null;

/**
 * Open the chat window from anywhere.
 * @param text     question to put in the box ("" keeps what is there)
 * @param send     true: send it at once (the old `/assistant?q=…&go=1` links)
 * @param answer   {question, id, page}: show an answer that was already fetched (WebMCP tool)
 */
export function openAskAi(text = "", { send = false, answer = null } = {}) {
  const detail = { text: String(text || ""), send: Boolean(send && text), answer };
  pending = detail;
  if (typeof window !== "undefined") window.dispatchEvent(new CustomEvent(ASK_AI_EVENT, { detail }));
}

/** The request that arrived before the bubble was listening, once. */
export function takePendingAskAi() {
  const p = pending;
  pending = null;
  return p;
}

/** Address of the shareable full answer page; kept so links pasted elsewhere still open. */
export function assistantShareUrl(id, origin = typeof window !== "undefined" ? window.location.origin : "") {
  return `${origin}/assistant/${encodeURIComponent(id)}`;
}

const EMPTY = { open: false, turns: [], draft: "", followUp: true };

/** The saved conversation; anything unreadable gives an empty one. */
export function loadChat() {
  try {
    const raw = window.sessionStorage.getItem(CHAT_KEY);
    const saved = raw ? JSON.parse(raw) : null;
    if (!saved || !Array.isArray(saved.turns)) return { ...EMPTY };
    // a question still running when the page was reloaded has no answer to wait for
    // (an earlier answer being reopened has its id: it is fetched again)
    const turns = saved.turns.filter((t) => t && t.q).map((t) => {
      if (t.status !== "loading") return { ...t, fetching: false };
      return t.id ? { ...t, status: "ok", page: null, fetching: false } : { ...t, status: "error", error: "interrupted" };
    });
    return { ...EMPTY, ...saved, turns };
  } catch {
    return { ...EMPTY };
  }
}

/**
 * Save the conversation. When the answers are too big for the storage quota, the older answers
 * keep only their id and are fetched again from the assistant service when shown.
 */
export function saveChat(state) {
  const turns = (state.turns || []).slice(-MAX_TURNS);
  const body = { open: Boolean(state.open), draft: state.draft || "", followUp: state.followUp !== false, turns };
  try {
    window.sessionStorage.setItem(CHAT_KEY, JSON.stringify(body));
    return true;
  } catch {
    try {
      const light = turns.map((t, i) => (i < turns.length - 2 && t.id ? { ...t, page: null } : t));
      window.sessionStorage.setItem(CHAT_KEY, JSON.stringify({ ...body, turns: light }));
      return true;
    } catch {
      return false;      // storage blocked: the conversation still works for this page view
    }
  }
}

export function clearChat() {
  try { window.sessionStorage.removeItem(CHAT_KEY); } catch { /* storage blocked */ }
}

/** The last answered turn: its id is sent as parent_id so the backend reads the follow-up in context. */
export function lastAnswered(turns) {
  for (let i = turns.length - 1; i >= 0; i -= 1) if (turns[i].status === "ok" && turns[i].id) return turns[i];
  return null;
}
