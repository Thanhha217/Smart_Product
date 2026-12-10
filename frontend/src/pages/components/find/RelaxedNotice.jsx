// Find page: db-search widened the typed words by itself because too few products contain them all
// (GET /api/search?relax=true -> understood.relaxed). Say what was shown instead and which words were
// not found; the "Remove …" buttons of the exact search stay available next to it.
import Icon from "../ui/Icon";

const quote = (words) => (words || []).map((w) => `“${w}”`).join(", ");

/** The sentences of the notice (keys of i18n/shop.js with their variables), or [] when nothing was widened. */
export function relaxedNoticeLines(relaxed, { q, scope, ignored } = {}) {
  if (!relaxed || !relaxed.rule) return [];
  const lines = [];
  if (relaxed.exact_total === 1) lines.push(["search.relaxed.fewExactOne", { q }]);
  else if (relaxed.exact_total > 0) lines.push(["search.relaxed.fewExact", { n: relaxed.exact_total, q }]);
  else lines.push(["search.relaxed.noExact", { q }]);
  if (relaxed.rule === "no_words") {
    lines.push(["search.relaxed.noWords", { scope }]);
  } else if (relaxed.spec_row && !(relaxed.matched_in_name || []).length) {
    lines.push(["search.relaxed.specRow", { scope, words: quote(relaxed.matched) }]);
  } else {
    lines.push(["search.relaxed.someWords", { scope }]);
    if ((relaxed.matched_in_name || relaxed.matched || []).length) {
      lines.push(["search.relaxed.found", { words: quote(relaxed.matched_in_name || relaxed.matched) }]);
    }
  }
  if ((relaxed.unmatched || []).length) lines.push(["search.relaxed.notFound", { words: quote(relaxed.unmatched) }]);
  if ((ignored || []).length) lines.push(["search.relaxed.ignored", { words: quote(ignored) }]);
  return lines;
}

export default function RelaxedNotice({ relaxed, q, scope, ignored, st, children }) {
  const lines = relaxedNoticeLines(relaxed, { q, scope: scope || st("search.relaxed.scopeAll"), ignored });
  if (!lines.length) return null;
  return (
    <div role="status" data-testid="relaxed-notice"
         className="mt-4 flex flex-col gap-2 rounded-[14px] border border-[#E8DFC4] bg-[#FBF7EA] px-4 py-3 text-[14.5px] text-[#4A4630]">
      <p className="flex items-start gap-2">
        <Icon name="info" size={16} className="mt-0.5 shrink-0 text-[#8A7A3C]" />
        <span>{lines.map(([key, vars]) => st(key, vars)).join(" ")}</span>
      </p>
      {children ? <div className="flex flex-wrap gap-2">{children}</div> : null}
    </div>
  );
}
