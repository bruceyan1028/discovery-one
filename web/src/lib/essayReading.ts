import type { Block, Essay, Toc } from "../readerContent";
import type { ReaderLang } from "./readerLang";

type Heading = Extract<Block, { t: "h" }>;
type Reading = { view: Essay; alternate?: "译文" | "AI 解读"; commentary?: Block[] };

const isHeading = (b: Block): b is Heading => b?.t === "h";
const marker = (b: Block, title: string) => isHeading(b) && /^body-\d+$/.test(b.id) && b.title === title;
const isText = (b: Block) => ["h", "p", "quote", "list"].includes(b?.t);
const different = (text: string, zh?: string) => typeof zh === "string" && !!zh.trim() && zh !== text;
function paired(b: Block) {
  if (b?.t === "p" || b?.t === "quote") return different(b.text, b.text_zh);
  if (isHeading(b)) return different(b.title, b.title_zh);
  return b?.t === "list" && Array.isArray(b.items_zh) && b.items_zh.some((zh, i) => different(b.items?.[i], zh));
}

function nativeChinese(source: Block[]) {
  const sample = source.flatMap((b) => {
    if (b?.t === "p" || b?.t === "quote") return [b.text];
    return b?.t === "list" && Array.isArray(b.items) ? b.items : [];
  }).join("").slice(0, 1600);
  const han = sample.match(/\p{Script=Han}/gu)?.length ?? 0;
  return han > 0 && han * 4 >= (sample.match(/\p{Letter}/gu)?.length ?? 0);
}

/** Some older records have a separate translation or a shorter AI commentary.
 * Use shared headings as boundaries. Between them keep every non-prose block at
 * the same relative text boundary. Never fabricate paragraph translation pairs. */
function withFigures(source: Block[], target: Block[], compare: boolean, partial: boolean) {
  const out: Block[] = [];
  const slot = (b: Block) => isText(b) && !(partial && (isHeading(b) || paired(b)));
  const section = (original: Block[], translated: Block[]) => {
    const count = original.filter(slot).length;
    let done = 0;
    let next = 0;
    for (const block of original) {
      if (!slot(block)) {
        out.push(block);
        continue;
      }
      const end = Math.round(++done * translated.length / count);
      while (next < end) out.push(translated[next++]);
      if (compare) out.push(block);
    }
    out.push(...translated.slice(next));
  };

  let start = 0;
  let offset = 0;
  for (const [i, block] of target.entries()) {
    if (!isHeading(block)) continue;
    const match = source.findIndex((b, j) => j >= start && isHeading(b) &&
      (b.title === block.title || (b.title_zh && b.title_zh === (block.title_zh || block.title))));
    if (match < 0) continue;
    section(source.slice(start, match), target.slice(offset, i));
    out.push(block);
    start = match + 1;
    offset = i + 1;
  }
  section(source.slice(start), target.slice(offset));
  return out;
}

/** The cached view remains complete. Only visible headings may appear in the index. */
function visible(view: Essay, blocks: Block[], lang: ReaderLang): Essay {
  const toc: Toc[] = [];
  // essaySections clears wrapper numbers when it preserves the publisher's own numbering.
  const custom = view.blocks?.some((b) => isHeading(b) && !b.num);
  const numbered = blocks.map((b) => {
    if (!isHeading(b) || !b.id) return b;
    const label = lang === "orig" ? b.title : b.title_zh || b.title;
    const num = !custom && b.num && /^\d{2}$/.test(b.num) && /^(body-|sec)\d+$/.test(b.id)
      && Number(b.num) === Number(b.id.replace(/^(body-|sec)/, ""))
      ? String(toc.length + 1).padStart(2, "0") : b.num;
    toc.push({ id: b.id, num, label });
    return { ...b, num };
  });
  return { ...view, blocks: numbered, toc };
}

export function essayReading(view: Essay, lang: ReaderLang): Reading {
  const all = Array.isArray(view.blocks) ? view.blocks : [];
  const analysis = all.findIndex((b) => isHeading(b) && b.id === "analysis");
  const boundary = all.findIndex((b) => isHeading(b) && (
    (b.id === "body-1" && ["原文", "双语正文", "中文译文"].includes(b.title)) ||
    (/^sec\d+$/.test(b.id) && b.title === "Full text")
  ));
  if (analysis >= 0 && boundary < 0) return { view };
  const prefix = boundary < 0 ? [] : all.slice(0, boundary);
  // A cover can precede the synthetic body heading even when there is no commentary.
  const commentary = prefix.filter((b) => isText(b) && !(isHeading(b) && b.id === "analysis"));
  const body = boundary < 0 ? all : [...prefix.filter((b) => !isText(b)), ...all.slice(boundary)];
  const extra = body.findIndex((b) => marker(b, "中文译文") || marker(b, "未对齐的译文"));
  const partial = extra >= 0 && marker(body[extra], "未对齐的译文");
  const source: Block[] = [];
  const translation: Block[] = [];
  for (const [i, block] of body.entries()) {
    if (i === extra || marker(block, "随文媒体") || (boundary >= 0 && block === all[boundary])) continue;
    if (extra >= 0 && i > extra && isText(block)) translation.push(block);
    else source.push(block);
  }

  const hasSource = source.some(isText);
  if (!hasSource && translation.length) {
    const blocks = body.filter((b, i) => i !== extra && !marker(b, "随文媒体"));
    return { view: visible(view, blocks, lang), commentary };
  }
  const hasPairs = source.some(paired);
  const analysisOnly = !translation.length && !hasPairs && commentary.length > 0 &&
    hasSource && !nativeChinese(source) && !view.kicker?.startsWith("公众号");
  const alternate = analysisOnly ? "AI 解读" : hasPairs || (hasSource && translation.length) ? "译文" : undefined;
  const separate = analysisOnly ? commentary : translation;
  const blocks = separate.length && lang !== "orig"
    ? withFigures(source, separate, lang === "both", partial)
    : source;
  return {
    view: visible(view, blocks, lang),
    alternate,
    commentary: analysisOnly ? undefined : commentary,
  };
}
