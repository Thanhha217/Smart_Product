// The pop-up that holds the "Inside the machine" book: Escape closes it, so does a click on the
// backdrop or the X. While it is open the page behind cannot scroll, and when it closes the
// focus goes back to the button that opened it, so a keyboard never loses its place.
//
// The rows are loaded from GET /api/products/{id}/specs when the pop-up opens. A laptop is shown
// on the shared isometric drawing (one drawing for every laptop: nothing is measured on one
// product's photo); every other product as a book.
import { useEffect, useRef, useState } from "react";
import { api } from "../../../api/client";
import { tri } from "../../../i18n/LanguageContext";
import { formatDate } from "../../../lib/data";
import Icon from "../ui/Icon";
import TeardownBook, { Rows } from "./TeardownBook";
import MachineExplorer from "./MachineExplorer";

function host(url) {
  try { return new URL(url).hostname.replace(/^www\./, ""); } catch { return url; }
}

export default function TeardownModal({ product, lang, onClose, load = api.getProductSpecs }) {
  const L3 = tri(lang);
  const panel = useRef(null);
  const opener = useRef(typeof document !== "undefined" ? document.activeElement : null);
  const [state, setState] = useState({ status: "loading", data: null });

  useEffect(() => {
    let live = true;
    setState({ status: "loading", data: null });
    Promise.resolve()
      .then(() => load(product.product_id))
      .then((data) => { if (live) setState({ status: data?.count ? "ready" : "empty", data }); })
      .catch(() => { if (live) setState({ status: "error", data: null }); });
    return () => { live = false; };
  }, [product.product_id, load]);

  useEffect(() => {
    const onKey = (e) => { if (e.key === "Escape") { e.stopPropagation(); onClose(); } };
    window.addEventListener("keydown", onKey, true);
    // the page behind must not scroll while the book is open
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

  const name = product.display_name || product.name;
  const { status, data } = state;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-6">
      <button type="button" aria-label={L3("Đóng", "Close", "Fermer")} onClick={onClose}
              className="absolute inset-0 cursor-default bg-[#1E2B22]/55 backdrop-blur-[2px]" />
      <div ref={panel} tabIndex={-1} role="dialog" aria-modal="true" aria-label={name}
           className="relative flex max-h-full w-full max-w-[920px] flex-col overflow-hidden rounded-[24px] bg-[#FBF7EC] p-4 shadow-2xl outline-none sm:p-5">
        <div className="mb-3 flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-[12px] font-bold uppercase tracking-[0.16em] text-[#2E7D4F]">
              {L3("Bên trong máy", "Inside the machine", "Dans la machine")}
            </p>
            <h2 className="truncate font-display text-[21px] font-semibold text-[#1E2B22]">{name}</h2>
          </div>
          <button type="button" onClick={onClose} aria-label={L3("Đóng", "Close", "Fermer")}
                  className="grid h-9 w-9 shrink-0 place-items-center rounded-full border border-[#DCD6C6] bg-white text-[#1E2B22] transition hover:border-[#2E7D4F]">
            <Icon name="close" size={17} />
          </button>
        </div>

        {status === "loading" && (
          <p className="py-16 text-center text-[15px] text-[#6b6354]" role="status">
            {L3("Đang tải thông số…", "Loading the specs…", "Chargement des caractéristiques…")}
          </p>
        )}
        {status === "error" && (
          <p className="py-16 text-center text-[15px] text-[#9A3B2E]" role="alert">
            {L3("Không tải được thông số. Thử lại sau.", "Could not load the specs. Try again later.",
                "Impossible de charger les caractéristiques. Réessayez plus tard.")}
          </p>
        )}
        {status === "empty" && (
          <p className="py-16 text-center text-[15px] text-[#6b6354]">
            {L3("Trang của sàn chưa có bảng thông số cho sản phẩm này.", "The shop's page has no spec table for this product yet.",
                "La page du magasin n'a pas encore de fiche technique pour ce produit.")}
          </p>
        )}
        {status === "ready" && (
          <>
            {product.category === "laptops"
              ? <MachineExplorer parts={data.parts} normalized={data.normalized} lang={lang} height={420}
                                 renderRows={(rows) => <Rows rows={rows} />} />
              : <TeardownBook product={product} data={data} lang={lang} height={420} />}
            <p className="mt-3 text-[13px] leading-snug text-[#6b6354]">
              {L3("Thông số chép nguyên văn từ trang của sàn", "Specs copied word for word from the shop's page",
                  "Caractéristiques recopiées mot pour mot depuis la page du magasin")}
              {data.source_url && <>{" "}(<a href={data.source_url} target="_blank" rel="noreferrer"
                                            className="font-semibold text-[#1F5D3A] underline">{host(data.source_url)}</a>)</>}
              {data.scraped_at && <>, {L3("lấy ngày", "read on", "lues le")} {formatDate(data.scraped_at, lang)}</>}
              {". "}
              {L3("Không chia CO₂ theo từng bộ phận: không hãng nào công bố con số đó.",
                  "The CO₂ is not split across parts: no manufacturer publishes such a number.",
                  "Le CO₂ n'est pas réparti par pièce : aucun fabricant ne publie ce chiffre.")}
            </p>
          </>
        )}
      </div>
    </div>
  );
}
