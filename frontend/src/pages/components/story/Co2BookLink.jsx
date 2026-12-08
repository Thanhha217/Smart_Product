// Every "CO₂ book" entry point of the site opens the book as a pop-up over the current page
// (Co2BookModal), the way the Find cards do, instead of moving to the old full-page /story/:id.
// /story/:id itself still works for a shared link.
import { useCallback, useState } from "react";
import { useI18n } from "../../../i18n/LanguageContext";
import Co2BookModal from "./Co2BookModal";

/** A button that opens the CO₂ book of `product` ({product_id, name?, display_name?}) in a pop-up. */
export default function Co2BookLink({ product, className, children, ...rest }) {
  const { lang } = useI18n();
  const [open, setOpen] = useState(false);
  // stable, so a re-render of the page behind does not re-run the pop-up's focus/scroll effect
  const close = useCallback(() => setOpen(false), []);
  if (!product || product.product_id === undefined || product.product_id === null) return null;
  return (
    <>
      <button type="button" aria-haspopup="dialog" className={className} onClick={() => setOpen(true)} {...rest}>
        {children}
      </button>
      {open && <Co2BookModal product={product} lang={lang} onClose={close} />}
    </>
  );
}
