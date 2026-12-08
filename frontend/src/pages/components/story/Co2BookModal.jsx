// The CO₂ book of a Find card, opened over the Find page instead of moving to /story/:id, so the
// search, its filters and the scroll position stay where they were. It behaves like the
// "Inside the machine" pop-up: Escape, a click on the backdrop or the X closes it, the page
// behind cannot scroll while it is open, and the focus goes back to the button that opened it.
//
// The book itself is the one of the Story page (StoryBook, same API calls, same pages). Opening
// another product's book from inside (greener alternative, related bars) swaps the book in place;
// "Full page" still leads to /story/:id for a link to share.
//
// z-[60]: above the Find page's floating AI button and its panel (z-50), which would cover the book.
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { tri } from "../../../i18n/LanguageContext";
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
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    panel.current?.focus();
    const back = opener.current;
    return () => {
      window.removeEventListener("keydown", onKey, true);
      document.body.style.overflow = prev;
      if (back && typeof back.focus === "function") back.focus();
    };
  }, [onClose]);

  // the first book is the card's product; after a swap the header no longer knows the name
  const name = productId === product.product_id ? (product.display_name || product.name) : null;

  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-2 sm:p-4">
      <button type="button" aria-label={L3("Đóng", "Close", "Fermer")} onClick={onClose}
              className="absolute inset-0 cursor-default bg-[#1E2B22]/55 backdrop-blur-[2px]" />
      <div ref={panel} tabIndex={-1} role="dialog" aria-modal="true" aria-label={name || "CO₂ book"}
           className="relative flex max-h-full w-full max-w-[1180px] flex-col overflow-hidden rounded-[24px] p-3 shadow-2xl outline-none sm:p-4"
           style={{ background: "radial-gradient(circle at 20% 0%, #e6f6ee, #f3efe4 60%)" }}>
        <StoryStyles />
        <div className="mb-2 flex items-start justify-between gap-3 px-1">
          <div className="min-w-0">
            <p className="text-[12px] font-bold uppercase tracking-[0.16em] text-[#2E7D4F]">CO₂ book</p>
            {name && <h2 className="truncate font-display text-[19px] font-semibold text-[#1E2B22]">{name}</h2>}
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Link to={`/story/${productId}`}
                  className="rounded-full border border-[#DCD6C6] bg-white px-3 py-1.5 text-[13.5px] font-semibold text-[#1F5D3A] transition hover:border-[#2E7D4F]">
              {L3("Mở trang đầy đủ", "Full page", "Page complète")}
            </Link>
            <button type="button" onClick={onClose} aria-label={L3("Đóng", "Close", "Fermer")}
                    className="grid h-9 w-9 place-items-center rounded-full border border-[#DCD6C6] bg-white text-[#1E2B22] transition hover:border-[#2E7D4F]">
              <Icon name="close" size={17} />
            </button>
          </div>
        </div>
        <div className="min-h-0 overflow-y-auto overflow-x-hidden">
          <StoryBook key={productId} productId={productId} embedded onOpenBook={setProductId} />
        </div>
      </div>
    </div>
  );
}
