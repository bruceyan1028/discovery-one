import katex from "katex";
import "katex/dist/katex.min.css";
import s from "./ReaderViews.module.css";

/** strip the $…$ / \[…\] wrappers the extractor keeps around inline TeX */
const strip = (tex: string) =>
  tex
    .trim()
    .replace(/^\$+/, "")
    .replace(/\$+$/, "")
    .replace(/^\\\[/, "")
    .replace(/\\\]$/, "")
    .trim();

const render = (tex: string, display: boolean): string => {
  try {
    return katex.renderToString(strip(tex), { displayMode: display, throwOnError: false, strict: false });
  } catch {
    return "";
  }
};

/** A display equation from the paper's LaTeX. LaTeXML sometimes joins several
    equations into one cell — each `$…$` segment gets its own line. Falls back
    to the raw TeX when a segment cannot be typeset. */
export function MathBlock({ tex }: { tex: string }) {
  const segments = tex.match(/\$[^$]+\$/g);
  const list = segments && segments.length > 1 ? segments : [tex];
  const rendered = list.map((segment) => render(segment, true));
  if (rendered.every((html) => !html)) {
    return <div className={s.mathBlock}>{list.map((segment) => strip(segment)).join("  ·  ")}</div>;
  }
  return (
    <div className={s.mathBlock}>
      {rendered.map((html, i) =>
        html ? (
          <div key={i} dangerouslySetInnerHTML={{ __html: html }} />
        ) : (
          <div key={i} className={s.mathRaw}>
            {strip(list[i])}
          </div>
        ),
      )}
    </div>
  );
}

/** Prose with inline `$…$` math typeset; plain text passes through untouched. */
export function RichText({ text }: { text: string }) {
  if (!text.includes("$")) return <>{text}</>;
  const parts = text.split(/(\$[^$]+\$)/g);
  return (
    <>
      {parts.map((part, i) => {
        if (part.startsWith("$") && part.endsWith("$") && part.length > 2) {
          const html = render(part, false);
          if (html) return <span key={i} className={s.mathInline} dangerouslySetInnerHTML={{ __html: html }} />;
        }
        return <span key={i}>{part}</span>;
      })}
    </>
  );
}
