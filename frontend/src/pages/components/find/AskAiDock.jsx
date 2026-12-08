// Ask AI on every page: the robot bubble opens a chat window. The question goes to the assistant
// service (POST /api/assistant) and the answer is shown INSIDE the window, rendered from the page
// spec the service returns (ChatAnswer). Follow-up questions append below and are sent with the
// previous answer's id as parent_id, which the service already uses to read them in context;
// "New question" / "New conversation" ask without it. The conversation is kept in sessionStorage
// (lib/askAi.js), so it stays while the visitor moves between pages.
//
// Pages open the window with openAskAi(text, { send }) instead of navigating to the old /assistant
// page. Desktop: a panel bottom-right (460 px wide, height capped to the window, the conversation
// scrolls inside). Phone (< 640 px): a full-screen sheet. z-50: under the CO₂ book and teardown
// pop-ups (z-[60]); asking the AI from inside a book closes the book first (Co2BookModal).
import { useCallback, useEffect, useRef, useState } from "react";
import { useLocation } from "react-router-dom";
import { api } from "../../../api/client";
import { tri, useI18n } from "../../../i18n/LanguageContext";
import { explore } from "../../../i18n/explore";
import { addHistory, getHistory } from "../../../lib/storage";
import { useCompare } from "../../../lib/compare";
import { shortName } from "../../../lib/shortName";
import { composeQuery } from "../../../lib/needs";
import {
  ASK_AI_EVENT, clearChat, lastAnswered, loadChat, MAX_TURNS, openAskAi, saveChat, takePendingAskAi,
} from "../../../lib/askAi";
import VoiceInput from "../assistant/VoiceInput";
import NeedPicker from "../assistant/NeedPicker";
import { InlineSpinner } from "../common/States";
import Icon from "../ui/Icon";
import ChatAnswer from "./ChatAnswer";

export { openAskAi };

const PHONE = "(max-width: 639px)";
const isPhone = () => typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(PHONE).matches;
let turnSeq = 0;
const newKey = () => `t${Date.now().toString(36)}${(turnSeq += 1)}`;

function Robot({ size = 40 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 48 48" aria-hidden="true">
      <line x1="24" y1="6" x2="24" y2="12" stroke="#E9F2EA" strokeWidth="2.4" strokeLinecap="round" />
      <circle cx="24" cy="5" r="3" fill="#F2B544" />
      <rect x="9" y="12" width="30" height="24" rx="9" fill="#E9F2EA" />
      <rect x="5" y="20" width="5" height="9" rx="2.5" fill="#7FBF8E" />
      <rect x="38" y="20" width="5" height="9" rx="2.5" fill="#7FBF8E" />
      <rect x="14" y="18" width="20" height="11" rx="5.5" fill="#1B4332" />
      <circle cx="19.5" cy="23.5" r="2.4" fill="#8BE39B" />
      <circle cx="28.5" cy="23.5" r="2.4" fill="#8BE39B" />
      <path d="M19 32.5c3 1.8 7 1.8 10 0" fill="none" stroke="#1B4332" strokeWidth="2" strokeLinecap="round" />
    </svg>
  );
}

/**
 * The one Ask AI bubble of the app, on every page (rendered once in App.jsx, outside the routes,
 * so it is not remounted when the page changes). It suggests a question from the page: the search
 * on Find products, the products on Compare.
 */
export function GlobalAskAi() {
  const { lang } = useI18n();
  const L3 = tri(lang);
  const location = useLocation();
  const compare = useCompare();
  const names = compare.map((p) => shortName(p.name));
  const fromPage = location.pathname === "/search" ? new URLSearchParams(location.search).get("q") || ""
    : location.pathname === "/compare" && names.length >= 2
      ? L3(`So sánh ${names.join(" và ")}: nên chọn món nào?`, `Compare ${names.join(" and ")}: which one should I choose?`)
      : "";
  return <AskAiChat fromPage={fromPage} />;
}

export default function AskAiChat({ fromPage = "" }) {
  const { lang } = useI18n();
  const L3 = tri(lang);
  const X = explore(lang);
  const [chat, setChat] = useState(loadChat);
  const { open, turns, draft, followUp } = chat;
  const chatRef = useRef(chat);
  chatRef.current = chat;
  const busy = useRef(false);
  const box = useRef(null);
  const panel = useRef(null);
  const scroller = useRef(null);
  const robot = useRef(null);
  const wasOpen = useRef(open);
  const langRef = useRef(lang);
  langRef.current = lang;

  const patch = useCallback((p) => setChat((c) => ({ ...c, ...(typeof p === "function" ? p(c) : p) })), []);
  useEffect(() => { saveChat(chat); }, [chat]);

  const loading = turns.some((t) => t.status === "loading");
  const parent = lastAnswered(turns);

  /** Ask one question; standalone questions (a page's own question) go without the previous answer. */
  const send = useCallback(async (value, { standalone = false } = {}) => {
    const q = String(value ?? "").replace(/\s+/g, " ").trim();
    if (!q || busy.current) return;
    busy.current = true;
    const key = newKey();
    const parentId = standalone ? null : lastAnswered(chatRef.current.turns)?.id || null;
    setChat((c) => ({ ...c, open: true, draft: "", followUp: true, turns: [...c.turns, { key, q, status: "loading", parentId }].slice(-MAX_TURNS) }));
    const update = (fields) => setChat((c) => ({ ...c, turns: c.turns.map((t) => (t.key === key ? { ...t, ...fields } : t)) }));
    try {
      const res = await api.askAssistant({ message: q, lang: langRef.current, parent_id: parentId || undefined });
      if (!res?.id || !res.page) throw new Error("no page");
      addHistory({ id: res.id, query: q });
      update({ status: "ok", id: res.id, page: res.page });
    } catch (err) {
      update({ status: "error", error: err?.code === "timeout" ? "timeout" : "error" });
    } finally {
      busy.current = false;
    }
  }, []);

  /** An earlier answer (history, or a stored turn whose page did not fit in sessionStorage). */
  const reopen = useCallback(async (key, id) => {
    const set = (fields) => setChat((c) => ({ ...c, turns: c.turns.map((t) => (t.key === key ? { ...t, ...fields } : t)) }));
    try {
      const res = await api.getAssistantPage(id);
      if (!res?.page) throw new Error("missing");
      set({ status: "ok", page: res.page, fetching: false });
    } catch (err) {
      set({ status: "error", error: err?.status === 404 ? "missing" : "error", fetching: false });
    }
  }, []);

  const handle = useCallback((d) => {
    if (!d) return;
    setTimeout(() => box.current?.focus(), 40);
    if (d.answer?.page) {
      const a = d.answer;
      setChat((c) => ({ ...c, open: true, turns: [...c.turns, { key: newKey(), q: a.question || a.page.query || "", status: "ok", id: a.id, page: a.page }].slice(-MAX_TURNS) }));
    } else if (d.send && d.text) {
      setChat((c) => ({ ...c, open: true }));
      send(d.text, { standalone: true });
    } else {
      // a page's own question replaces what was in the box and is asked on its own
      setChat((c) => ({ ...c, open: true, ...(d.text ? { draft: d.text, followUp: false } : {}) }));
    }
  }, [send]);

  useEffect(() => {
    handle(takePendingAskAi());
    const on = (e) => { takePendingAskAi(); handle(e.detail); };
    window.addEventListener(ASK_AI_EVENT, on);
    return () => window.removeEventListener(ASK_AI_EVENT, on);
  }, [handle]);

  // answers saved without their page (storage quota) are fetched again when shown
  useEffect(() => {
    if (!open) return;
    turns.filter((t) => t.status === "ok" && t.id && !t.page && !t.fetching).forEach((t) => {
      setChat((c) => ({ ...c, turns: c.turns.map((x) => (x.key === t.key ? { ...x, fetching: true } : x)) }));
      reopen(t.key, t.id);
    });
  }, [open, turns, reopen]);

  const close = useCallback(() => patch({ open: false }), [patch]);
  const toggle = () => patch((c) => {
    if (c.open) return { open: false };
    // an empty chat starts with the page's own question (the search, the compared products)
    const prefill = !c.draft && !c.turns.length && fromPage;
    return prefill ? { open: true, draft: fromPage, followUp: false } : { open: true };
  });

  // focus: into the box when opening, back to the bubble when closing
  useEffect(() => {
    if (open && !wasOpen.current) setTimeout(() => box.current?.focus(), 30);
    if (!open && wasOpen.current) robot.current?.focus();
    wasOpen.current = open;
  }, [open]);

  // Escape closes (pop-ups above take it first: they listen in the capture phase); Tab wraps inside the window
  useEffect(() => {
    if (!open) return undefined;
    const onKey = (e) => {
      if (e.key === "Escape") { close(); return; }
      if (e.key !== "Tab" || !panel.current) return;
      const items = [...panel.current.querySelectorAll('a[href], button:not([disabled]), textarea:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])')];
      if (!items.length) return;
      const first = items[0];
      const last = items[items.length - 1];
      if (!panel.current.contains(document.activeElement)) {
        // a pop-up opened over the chat (CO₂ book, teardown) keeps its own focus; on the desktop the
        // page beside the panel stays usable, so only the full-screen phone sheet pulls Tab back in
        if (isPhone() && !document.querySelector('[aria-modal="true"]:not([aria-labelledby="ask-ai-title"])')) { e.preventDefault(); first.focus(); }
      }
      else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    };
    window.addEventListener("keydown", onKey);
    // the phone sheet covers the page: the page behind must not scroll
    const phone = isPhone();
    const prev = document.body.style.overflow;
    if (phone) document.body.style.overflow = "hidden";
    return () => { window.removeEventListener("keydown", onKey); if (phone) document.body.style.overflow = prev; };
  }, [open, close]);

  // a new turn scrolls into view
  const count = turns.length;
  useEffect(() => {
    if (!open || !count) return;
    const el = scroller.current?.querySelector(`[data-turn="${count - 1}"]`);
    if (el && typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "start", behavior: "smooth" });
  }, [open, count]);

  // a link inside the chat (a product, Compare…) opens its page; the phone sheet steps aside to show it
  const onClickCapture = (e) => {
    const a = e.target.closest?.("a[href]");
    if (a && a.getAttribute("href")?.startsWith("/") && isPhone()) close();
  };

  const newConversation = () => { clearChat(); setChat({ open: true, turns: [], draft: "", followUp: true }); setTimeout(() => box.current?.focus(), 30); };
  const submit = (e) => { e?.preventDefault(); if (!loading) send(draft, { standalone: !followUp }); };
  const setDraft = (text, extra = {}) => patch({ draft: text, ...extra });
  const errText = (code) => (code === "timeout" ? X.askTimeout : code === "missing" ? L3("Không còn câu trả lời này.", "This answer is no longer available.")
    : code === "interrupted" ? L3("Câu hỏi bị ngắt khi tải lại trang. Hỏi lại?", "The question was interrupted when the page reloaded. Ask again?") : X.askError);

  return (
    <>
      {open && (
        <div ref={panel} role="dialog" aria-modal={isPhone() ? "true" : "false"} aria-labelledby="ask-ai-title" onClickCapture={onClickCapture}
             className="fixed z-50 inset-0 flex flex-col overflow-hidden bg-[#FBFAF5] min-[640px]:inset-auto min-[640px]:right-4 min-[640px]:bottom-[164px] min-[900px]:bottom-[104px] min-[640px]:w-[min(460px,calc(100vw-32px))] min-[640px]:h-[min(720px,calc(100dvh-180px))] min-[900px]:h-[min(720px,calc(100dvh-120px))] min-[640px]:rounded-[22px] min-[640px]:border min-[640px]:border-[#E6E2D6] min-[640px]:shadow-[0_24px_60px_-20px_rgba(20,40,28,.45)]">
          <header className="flex shrink-0 items-center gap-2 border-b border-[#ECE8DC] bg-white px-4 py-3">
            <span className="grid h-9 w-9 shrink-0 place-items-center rounded-full bg-[#1B4332]"><Robot size={26} /></span>
            <div className="min-w-0 flex-1">
              <p id="ask-ai-title" className="font-display text-[19px] font-semibold leading-tight text-[#1E2B22]">{L3("Hỏi AI", "Ask AI")}</p>
              <p className="truncate text-[12.5px] text-[#6B7468]">{L3("Tìm trong dữ liệu thật · AI không tự viết số", "Searches the real catalogue · the AI never writes numbers")}</p>
            </div>
            {turns.length > 0 && (
              <button type="button" onClick={newConversation} disabled={loading}
                      className="shrink-0 rounded-full border border-[#E1DCCD] px-3 py-1.5 text-[13px] font-semibold text-[#1E2B22] hover:border-[#2E7D4F] disabled:opacity-50">
                {L3("Cuộc trò chuyện mới", "New conversation")}
              </button>
            )}
            <button type="button" onClick={close} aria-label={L3("Đóng", "Close")}
                    className="grid h-9 w-9 shrink-0 place-items-center rounded-full text-[#55604F] hover:bg-[#F3F1EA]"><Icon name="close" size={18} /></button>
          </header>

          <div ref={scroller} className="min-h-0 flex-1 overflow-y-auto overscroll-contain px-3.5 py-3">
            {turns.length === 0 ? (
              <Starters lang={lang} onPick={(text) => { setDraft(text, { followUp: false }); box.current?.focus(); }}
                        onHistory={(h) => { const key = newKey(); patch((c) => ({ turns: [...c.turns, { key, q: h.query, status: "loading", id: h.id }] })); reopen(key, h.id); }} />
            ) : (
              <ol className="flex flex-col gap-4" aria-live="polite">
                {turns.map((t, i) => (
                  <li key={t.key} data-turn={i} className="flex scroll-mt-2 flex-col gap-2">
                    <p className="ml-auto max-w-[85%] whitespace-pre-line rounded-2xl rounded-br-md bg-[#1B4332] px-3.5 py-2 text-[15px] text-white" data-testid="chat-question">
                      {t.parentId && <span className="mb-0.5 block text-[11.5px] uppercase tracking-wide text-white/60">{L3("Hỏi tiếp", "Follow-up")}</span>}
                      {t.q}
                    </p>
                    {t.status === "loading" && (
                      <div className="rounded-2xl rounded-tl-md bg-white px-3.5 py-3 text-[14px] text-[#4B554A]" role="status">
                        <InlineSpinner label={L3("Đang tìm…", "Searching…")} />
                        <p className="mt-1">{X.askPending}</p>
                      </div>
                    )}
                    {t.status === "error" && (
                      <div role="alert" className="rounded-2xl rounded-tl-md border border-[#F4C7C3] bg-[#FEF3F2] px-3.5 py-3 text-[14px] text-[#b42318]">
                        <p>{errText(t.error)}</p>
                        {t.error !== "missing" && (
                          <button type="button" disabled={loading} className="mt-2 rounded-full border border-[#b42318] px-3 py-1 text-[13px] font-semibold disabled:opacity-50"
                                  onClick={() => { patch((c) => ({ turns: c.turns.filter((x) => x.key !== t.key) })); send(t.q, { standalone: !t.parentId }); }}>
                            {L3("Thử lại", "Try again")}
                          </button>
                        )}
                      </div>
                    )}
                    {t.status === "ok" && t.page && (
                      <ChatAnswer turn={t} busy={loading} onAsk={(q) => send(q, { standalone: true })}
                                  onEdit={(q) => { setDraft(q, { followUp: false }); box.current?.focus(); }} />
                    )}
                    {t.status === "ok" && !t.page && <InlineSpinner label={L3("Đang tải…", "Loading…")} />}
                  </li>
                ))}
              </ol>
            )}
          </div>

          <form onSubmit={submit} aria-busy={loading} className="shrink-0 border-t border-[#ECE8DC] bg-white px-3.5 pt-2.5 pb-[max(10px,env(safe-area-inset-bottom))]">
            {fromPage && fromPage !== draft && turns.length > 0 && !turns.some((t) => t.q === fromPage) && (
              <button type="button" onClick={() => { setDraft(fromPage, { followUp: false }); box.current?.focus(); }}
                      className="mb-2 block max-w-full truncate rounded-full border border-[#CFE6D5] bg-[#F7FBF6] px-3 py-1 text-left text-[13px] text-[#1F5D3A]">
                {L3("Hỏi về trang này: ", "Ask about this page: ")}{fromPage}
              </button>
            )}
            {parent && followUp && (
              <p className="mb-1.5 flex items-center gap-1.5 text-[12.5px] text-[#55604F]">
                <span className="min-w-0 truncate">{L3("Hỏi tiếp câu: ", "Follow-up to: ")}“{parent.q}”</span>
                <button type="button" onClick={() => patch({ followUp: false })} className="shrink-0 rounded-full px-1.5 text-[#1F5D3A] underline"
                        aria-label={L3("Hỏi câu mới, không nối câu trước", "Ask a new question, not a follow-up")}>{L3("Câu mới", "New question")}</button>
              </p>
            )}
            <label htmlFor="ask-ai-text" className="sr-only">{L3("Câu hỏi", "Your question")}</label>
            <div className="flex items-end gap-2">
              <textarea id="ask-ai-text" ref={box} rows={2} value={draft}
                        onChange={(e) => setDraft(e.target.value)}
                        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(); } }}
                        placeholder={parent && followUp ? L3("Hỏi tiếp, VD: có máy nào rẻ hơn không?", "Ask a follow-up, e.g. anything cheaper?") : X.askPh}
                        className="min-w-0 flex-1 resize-none rounded-[14px] border border-[#E1DCCD] bg-[#FBFAF5] px-3 py-2.5 text-[15.5px] text-[#1E2B22] placeholder:text-[#8A9186] focus:border-[#2E7D4F] focus:outline-none" />
              <div className="max-w-[120px] shrink-0 text-[12.5px] [&_.btn-secondary]:px-3 [&_.btn-secondary-active]:px-3 [&_p]:text-[12px] [&_span]:text-[12px]">
                <VoiceInput disabled={loading} onTranscript={(v) => setDraft(draft ? `${draft} ${v}` : v)} />
              </div>
              <button type="submit" disabled={loading || !draft.trim()} aria-label={L3("Gửi", "Send")}
                      className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-[#1B4332] text-white hover:bg-[#143D26] disabled:cursor-not-allowed disabled:opacity-50">
                <Icon name="sparkles" size={18} />
              </button>
            </div>
          </form>
        </div>
      )}
      <button ref={robot} type="button" onClick={toggle} aria-expanded={open} aria-haspopup="dialog"
              aria-label={L3("Hỏi AI", "Ask AI")} title={L3("Hỏi AI", "Ask AI")}
              className={`fixed z-50 right-4 bottom-[80px] min-[900px]:bottom-5 h-[68px] w-[68px] place-items-center rounded-full bg-[#1B4332] shadow-[0_16px_36px_-12px_rgba(20,40,28,.8)] hover:bg-[#143D26] transition focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#2E7D4F]/40 ${open ? "hidden min-[640px]:grid" : "grid"}`}>
        <Robot size={44} />
      </button>
    </>
  );
}

/** What the empty chat offers: example questions, the four-tap request builder, earlier questions. */
function Starters({ lang, onPick, onHistory }) {
  const L3 = tri(lang);
  const X = explore(lang);
  const [selection, setSelection] = useState({});
  const [taps, setTaps] = useState(false);
  const history = dedupe(getHistory()).slice(0, 5);
  const sentence = composeQuery(selection, lang);
  return (
    <div className="flex flex-col gap-4">
      <p className="rounded-2xl rounded-tl-md bg-white px-3.5 py-3 text-[14.5px] leading-relaxed text-[#374151]">
        {L3("Nói nhu cầu, ngân sách và điều bạn quan tâm. AI tìm trong dữ liệu thật và giải thích vì sao nên chọn; bạn có thể hỏi tiếp ngay bên dưới.",
            "Say what you need, your budget and what matters. The AI searches the real catalogue and explains its choice; you can ask follow-ups right here.")}
      </p>
      <section aria-label={L3("Thử một ví dụ", "Try an example")}>
        <h3 className="mb-1.5 text-[13.5px] font-semibold text-[#55604F]">{L3("Thử một ví dụ", "Try an example")}</h3>
        <div className="flex flex-col items-start gap-1.5">
          {X.examples.map((ex) => (
            <button key={ex} type="button" onClick={() => onPick(ex)}
                    className="rounded-2xl border border-[#E1DCCD] bg-white px-3 py-1.5 text-left text-[14px] text-[#1E2B22] hover:border-[#2E7D4F]">{ex}</button>
          ))}
        </div>
      </section>
      <section className="rounded-2xl border border-[#E6E2D6] bg-white">
        <button type="button" aria-expanded={taps} onClick={() => setTaps((v) => !v)}
                className="flex w-full items-center justify-between px-3.5 py-2.5 text-left text-[14px] font-semibold text-[#1F5D3A]">
          {L3("Hoặc chọn nhanh bằng vài lần chạm", "Or build the request in a few taps")}<span aria-hidden="true">{taps ? "▴" : "▾"}</span>
        </button>
        {taps && (
          <div className="border-t border-[#EFEBDF] p-3">
            <NeedPicker compact lang={lang} selection={selection} onChange={(k, v) => setSelection((s) => ({ ...s, [k]: v }))} />
            <button type="button" disabled={!sentence} onClick={() => onPick(sentence)}
                    className="mt-3 w-full rounded-[12px] bg-[#1B4332] px-3 py-2 text-[14px] font-semibold text-white disabled:opacity-50">
              {sentence ? L3(`Dùng câu: “${sentence}”`, `Use: “${sentence}”`) : X.askDisabledEmpty}
            </button>
          </div>
        )}
      </section>
      {history.length > 0 && (
        <section aria-label={X.historyTitle}>
          <h3 className="mb-1.5 text-[13.5px] font-semibold text-[#55604F]">{X.historyTitle}</h3>
          <ul className="flex flex-col gap-1">
            {history.map((h) => (
              <li key={h.id}>
                <button type="button" onClick={() => onHistory(h)} className="w-full truncate rounded-xl px-2.5 py-1.5 text-left text-[14px] text-[#1F5D3A] hover:bg-white hover:underline">
                  ↺ {h.query}
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

/** Newest first, one row per distinct question (case and spacing ignored). */
function dedupe(list) {
  const seen = new Set();
  return list.filter((h) => {
    const k = String(h?.query || "").trim().toLowerCase().replace(/\s+/g, " ");
    if (!k || !h.id || seen.has(k)) return false;
    seen.add(k);
    return true;
  });
}
