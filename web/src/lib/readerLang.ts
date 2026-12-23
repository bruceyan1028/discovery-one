/** How the reader shows a translated body: translated, side-by-side, original only. */

export type ReaderLang = "both" | "zh" | "orig";

const KEY = "discovery-one-reader-lang";

export const loadReaderLang = (fallback: ReaderLang = "both"): ReaderLang => {
  try {
    const value = localStorage.getItem(KEY);
    if (value === "both" || value === "zh" || value === "orig") return value;
  } catch {
    /* storage blocked: keep the default */
  }
  return fallback;
};

export const saveReaderLang = (value: ReaderLang) => {
  try {
    localStorage.setItem(KEY, value);
  } catch {
    /* storage blocked: the choice lasts for this session only */
  }
};

export const LANG_LABEL: Record<ReaderLang, string> = {
  both: "对照",
  zh: "译文",
  orig: "原文",
};
