import { readingEdition } from "./hosting";
import { useCallback, useEffect, useState } from "react";

export type ResearchView = "closed" | "copilot" | "page";
const aiPage = () => !readingEdition && location.hash === "#/ai";
const small = "(max-width: 960px)";

// A page visit creates one history entry. Docking changes only the surrounding
// workbench and never replaces the research component or its active stream.
export function useResearchView() {
  const [view, setView] = useState<ResearchView>(() => (aiPage() ? "page" : "closed"));
  const [narrow, setNarrow] = useState(() => matchMedia(small).matches);

  const navigate = useCallback(
    (next: ResearchView) => {
      if (next === "page" && !aiPage()) {
        history.replaceState({ ...history.state, docked: view === "copilot" }, "");
        history.pushState({ discoveryAI: true }, "", "#/ai");
      } else if (next !== "page" && aiPage()) {
        if (history.state?.discoveryAI) {
          // Restore the previous fragment, even on a project site under /repo/app/.
          const restore = () => {
            history.replaceState({ ...history.state, docked: next === "copilot" }, "");
            setView(next);
          };
          window.addEventListener("popstate", restore, { once: true });
          history.back();
          return;
        }
        history.replaceState({ docked: next === "copilot" }, "", location.pathname + location.search);
      } else if (next !== "page") {
        history.replaceState({ ...history.state, docked: next === "copilot" }, "");
      }
      setView(next);
    },
    [view],
  );

  useEffect(() => {
    if (readingEdition) return;
    const open = () => navigate("page");
    const sync = () => setView(aiPage() ? "page" : history.state?.docked ? "copilot" : "closed");
    const media = matchMedia(small);
    const resize = () => setNarrow(media.matches);
    window.addEventListener("discovery-one-ai", open);
    window.addEventListener("hashchange", sync);
    window.addEventListener("popstate", sync);
    media.addEventListener("change", resize);
    return () => {
      window.removeEventListener("discovery-one-ai", open);
      window.removeEventListener("hashchange", sync);
      window.removeEventListener("popstate", sync);
      media.removeEventListener("change", resize);
    };
  }, [navigate]);

  // A workbench selection replaces the chat page. The reading companion stays
  // available while the user browses other boards.
  useEffect(() => {
    if (view !== "page") return;
    const leave = () => navigate("closed");
    const events = ["nav", "insights", "channel", "platform"].map((name) => "discovery-one-" + name);
    events.forEach((event) => window.addEventListener(event, leave));
    return () => events.forEach((event) => window.removeEventListener(event, leave));
  }, [view, navigate]);

  useEffect(() => {
    if (view === "copilot" && !narrow && window.innerWidth < 1500) {
      window.dispatchEvent(new Event("discovery-one-collapse"));
    }
  }, [view, narrow]);

  return { view, navigate, overlay: view === "copilot" && narrow };
}
