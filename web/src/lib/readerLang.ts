/** How the reader shows a translated body: translated, side-by-side, original only. */

export type ReaderLang = "both" | "zh" | "orig";

const KEY = "discovery-one-reader-lang";
const storageKey = (scope?: "hn") => scope === "hn" ? KEY + "-hn" : KEY;

export const loadReaderLang = (fallback: ReaderLang = "both", scope?: "hn"): ReaderLang => {
  try {
    const value = localStorage.getItem(storageKey(scope));
    if (value === "both" || value === "zh" || value === "orig") return value;
  } catch {
    /* storage blocked: keep the default */
  }
  return fallback;
};

export const saveReaderLang = (value: ReaderLang, scope?: "hn") => {
  try {
    localStorage.setItem(storageKey(scope), value);
  } catch {
    /* storage blocked: the choice lasts for this session only */
  }
};

export const LANG_LABEL: Record<ReaderLang, string> = {
  both: "对照",
  zh: "译文",
  orig: "原文",
};
