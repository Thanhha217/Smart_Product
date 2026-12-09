// The CO₂ book of a Find card, opened over the Find page instead of moving to /story/:id, so the
// search, its filters and the scroll position stay where they were. It behaves like the
// "Inside the machine" pop-up: Escape, a click on the backdrop or the X closes it, the page
// behind cannot scroll while it is open, and the focus goes back to the button that opened it.
//
// The book itself is the one of the Story page (StoryBook, same API calls, same pages). It fits the
// window with its Previous / Next controls, so nothing needs scrolling, and turns its pages by itself
// from the start. Opening another product's book from inside (greener alternative, related bars)
// swaps the book in place.
//
// z-[60]: above the floating AI bubble and its chat window (z-50), which would cover the book.
// Asking the AI from inside the book (its last page) closes the book first, so the chat window
// opens over the page and Escape goes to the chat, not to a book hidden behind it.
import { useEffect, useRef, useState } from "react";
import { tri } from "../../../i18n/LanguageContext";
import { ASK_AI_EVENT } from "../../../lib/askAi";
import { StoryBook } from "../../Story";
import { StoryStyles } from "./Illustrations";
import Icon from "../ui/Icon";

export default function Co2BookModal({ product, lang, onClose }) {
  const L3 = tri(lang);
  const panel = useRef(null);
  const opener = useRef(typeof document !== "undefined" ? document.activeElement : null);
  const [productId, setProductId] = useState(product.product_id);

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); } };
    window.addEventListener("keydown", onKey, true);
    window.addEventListener(ASK_AI_EVENT, onClose);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    panel.current?.focus();
    const back = opener.current;
    return () => {
      window.removeEventListener("keydown", onKey, true);
      window.removeEventListener(ASK_AI_EVENT, onClose);
      document.body.style.overflow = prev;
      if (back && typeof back.focus === "function") back.focus();
    };
  }, [onClose]);

  // the first book is the card's product; after a swap the header no longer knows the name
  const name = productId === product.product_id ? (product.display_name || product.name) : null;

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-1.5 sm:p-3">
      <button type="button" aria-label={L3("Đóng", "Close")} onClick={onClose}
              className="absolute inset-0 cursor-default bg-[#1E2B22]/55 backdrop-blur-[2px]" />
      <div ref={panel} tabIndex={-1} role="dialog" aria-modal="true" aria-label={name || "CO₂ book"}
           className="relative flex max-h-full w-full max-w-[1600px] flex-col overflow-hidden rounded-[22px] p-2 shadow-2xl outline-none sm:p-3"
           style={{ background: "radial-gradient(circle at 20% 0%, #e6f6ee, #f3efe4 60%)" }}>
        <StoryStyles />
        {/* one short line, so the book gets the height */}
        <div className="mb-2 flex items-center justify-between gap-3 px-1">
          <h2 className="flex min-w-0 items-baseline gap-2">
            <span className="shrink-0 text-[12px] font-bold uppercase tracking-[0.16em] text-[#2E7D4F]">CO₂ book</span>
            {name && <span className="truncate font-display text-[17px] font-semibold text-[#1E2B22]">{name}</span>}
          </h2>
          <button type="button" onClick={onClose} aria-label={L3("Đóng", "Close")}
                  className="grid h-9 w-9 shrink-0 place-items-center rounded-full border border-[#DCD6C6] bg-white text-[#1E2B22] transition hover:border-[#2E7D4F]">
            <Icon name="close" size={17} />
          </button>
        </div>
        <div className="min-h-0 overflow-y-auto overflow-x-hidden">
          <StoryBook key={productId} productId={productId} embedded onOpenBook={setProductId} />
        </div>
      </div>
    </div>
  );
}
