// /assistant — the old Ask AI page. Ask AI is now the chat bubble on every page
// (components/find/AskAiDock.jsx), so this address only forwards: it opens Find products with the
// chat window open, the question of `?q=` typed in, and sent at once when the link had `&go=1`
// (the links the home page and the CO₂ book used to make). Shared answer pages /assistant/:id
// still render in full (AssistantPage.jsx).
import { useEffect, useRef } from "react";
import { Navigate, useSearchParams } from "react-router-dom";
import { openAskAi } from "../lib/askAi";

export default function Assistant() {
  const [params] = useSearchParams();
  const done = useRef(false);
  const q = params.get("q") || "";
  const go = params.get("go") === "1";
  useEffect(() => {
    if (done.current) return;
    done.current = true;
    openAskAi(q, { send: go });
  }, [q, go]);
  return <Navigate to="/search" replace />;
}
