import { Fragment, useEffect, useRef, useState, type ReactNode } from "react";
import type { Block, Essay, Inline } from "../../readerContent";
import type { ReaderLang } from "../../lib/readerLang";
import r from "../Reader.module.css";
import { AiSummary } from "./AiSummary";
import { ArticleImage, ArticleVideo } from "./EssayMedia";
import { mediaUrl, safeUrl } from "./essayUrl";
import { MathBlock, RichText } from "./MathTex";
import s from "./EssayView.module.css";
import views from "./ReaderViews.module.css";

const plain = (value: unknown) => typeof value === "string" ? value : "";

/** A closing $ must touch the formula and must not introduce another price. */
function inlineMath(text: string) {
  if (!text.includes("$")) return text;
  const parts = text.split(/((?<!\\)\$(?![\s$])[^$\n]+?(?<![\s\\])\$(?!\d))/g);
  return parts.map((part, i) => i % 2 ? <RichText key={i} text={part} /> : part);
}

function original(text: string, inlines?: Inline[]) {
  if (!inlines?.length) return inlineMath(text);
  return inlines.map((span, i) => {
    let child: ReactNode = span.code ? <code className={s.inlineCode}>{span.text}</code> : inlineMath(span.text);
    if (span.italic) child = <em>{child}</em>;
    if (span.bold) child = <strong>{child}</strong>;
    const href = safeUrl(span.href);
    return href ? (
      <a key={i} href={href} target="_blank" rel="noopener noreferrer">{child}</a>
    ) : (
      <Fragment key={i}>{child}</Fragment>
    );
  });
}

function prose(lang: ReaderLang, text: string, zh?: string, inlines?: Inline[]) {
  if (typeof text !== "string" || !text.trim()) return inlineMath(plain(zh));
  // Stale formatting must never replace a newer paragraph with a partial copy.
  const spans = Array.isArray(inlines) && inlines.every((span) => typeof span?.text === "string")
    && inlines.map((span) => span.text).join("") === text ? inlines : [];
  if (lang === "orig" || typeof zh !== "string" || !zh.trim() || zh === text) return original(text, spans);
  const links = new Map<string, string>();
  if (lang === "zh") {
    for (const span of spans) {
      const href = safeUrl(span.href);
      if (href) links.set(href, (links.get(href) ?? "") + span.text);
    }
  }
  return (
    <>
      {inlineMath(zh)}
      {lang === "both" && <span className={r.zhSource}>{original(text, spans)}</span>}
      {links.size > 0 && (
        <span className={s.sourceLinks}>
          {Array.from(links, ([href, label]) => (
            <a key={href} href={href} target="_blank" rel="noopener noreferrer">{label.trim() || href} ↗</a>
          ))}
        </span>
      )}
    </>
  );
}

function CodeBlock({ text, language }: { text: string; language?: string }) {
  const [result, setResult] = useState("");
  const code = useRef<HTMLElement>(null);
  const timer = useRef<number | undefined>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setResult("已复制");
    } catch {
      if (!code.current) return;
      const range = document.createRange();
      range.selectNodeContents(code.current);
      const selection = window.getSelection();
      selection?.removeAllRanges();
      selection?.addRange(range);
      setResult("请手动复制");
    }
    clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setResult(""), 2400);
  };
  return (
    <figure className={s.code}>
      <figcaption>
        {plain(language) || "代码"}
        <button type="button" onClick={copy} aria-live="polite">{result || "复制代码"}</button>
      </figcaption>
      <pre tabIndex={0}><code ref={code}>{text}</code></pre>
    </figure>
  );
}

function ArticleTable({ block }: { block: Extract<Block, { t: "table" }> }) {
  const head = Array.isArray(block.head) ? block.head : [];
  const rows = Array.isArray(block.rows) ? block.rows.filter(Array.isArray) : [];
  if (!head.length && !rows.length) return null;
  const caption = plain(block.caption);
  const cellText = (cell: unknown) => typeof cell === "number" ? cell : inlineMath(plain(cell));
  return (
    <figure className={views.pTable}>
      <div className={`${views.pTableScroll} ${s.table}`} tabIndex={0} role="region" aria-label={caption || "表格"}>
        <table>
          {head.length > 0 && (
            <thead>
              <tr>{head.map((cell, i) => <th scope="col" key={i}>{cellText(cell)}</th>)}</tr>
            </thead>
          )}
          <tbody>
            {rows.map((row, i) => (
              <tr key={i}>{row.map((cell, j) => <td key={j}>{cellText(cell)}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
      {caption && <figcaption>{caption}</figcaption>}
    </figure>
  );
}

/** A single active player per article. Changing language leaves it mounted. */
function EssayBody({ blocks, lang, href }: { blocks: Block[]; lang: ReaderLang; href?: string }) {
  const [activeVideo, setActiveVideo] = useState<string | null>(null);
  const firstP = blocks.findIndex((b) => b?.t === "p" && !/^(作者|编辑|撰文|译者)\s*[｜|：:]/.test(plain(b.text)));
  const videos = blocks.flatMap((b, i) => b?.t === "video" ? [i] : []);
  return (
    <div className={`${r.body} ${s.body}`}>
      {blocks.map((b, i) => {
        switch (b?.t) {
          case "p":
            return <p key={i} className={i === firstP ? r.lede : undefined}>{prose(lang, b.text, b.text_zh, b.inlines)}</p>;
          case "quote":
            return <blockquote key={i} className={r.pull}>{prose(lang, b.text, b.text_zh, b.inlines)}</blockquote>;
          case "h": {
            if (!plain(b.title) && !plain(b.title_zh)) return null;
            const level = typeof b.level === "number" ? b.level : 2;
            const Heading = (["h2", "h3", "h4", "h5", "h6"] as const)[level - 2] ?? "h2";
            const num = plain(b.num);
            return (
              <Heading key={i} id={plain(b.id) || undefined} className={r.h2}>
                {num && <span className={r.num}>{num}</span>}
                <span>{prose(lang, b.title, b.title_zh)}</span>
              </Heading>
            );
          }
          case "list": {
            if (!Array.isArray(b.items)) return null;
            const translations = Array.isArray(b.items_zh) ? b.items_zh : [];
            const List = b.ordered ? "ol" : "ul";
            return (
              <List key={i} className={views.pList}>
                {b.items.map((item, j) => <li key={j}>{prose(lang, item, translations[j], b.itemInlines?.[j])}</li>)}
              </List>
            );
          }
          case "code":
            return typeof b.text === "string" && <CodeBlock key={i} text={b.text} language={b.language} />;
          case "table":
            return <ArticleTable key={i} block={b} />;
          case "eq":
            return typeof b.text === "string" && <MathBlock key={i} tex={b.text} />;
          case "img":
            return <ArticleImage key={"image-" + plain(b.src)} block={b} href={href} />;
          case "video": {
            const videoKey = [b.provider, b.videoId || b.src, b.page].join("-");
            return (
              <ArticleVideo
                key={videoKey}
                block={b}
                position={videos.length > 1 ? `${videos.indexOf(i) + 1} / ${videos.length}` : ""}
                href={href}
                active={activeVideo === videoKey}
                activate={(on) => setActiveVideo(on ? videoKey : null)}
              />
            );
          }
          case "sheet": {
            if (!Array.isArray(b.frames)) return null;
            const frames = b.frames.filter((f) =>
              Number.isFinite(f?.n) && /^(linear|radial)-gradient\([#a-z0-9., %+-]+\)$/i.test(plain(f.bg)));
            if (!frames.length) return null;
            return (
              <figure key={i} className={r.sheet}>
                <div className={r.film}>
                  {frames.map((f) => (
                    <div className={r.cell} key={f.n}>
                      <div className={r.frame} style={{ backgroundImage: f.bg }} />
                      <span className={r.frameNo}>{f.n}</span>
                    </div>
                  ))}
                </div>
                <figcaption>{plain(b.caption)}</figcaption>
              </figure>
            );
          }
          default:
            return null;
        }
      })}
    </div>
  );
}

/** 文章 and 公众号 use the same title, byline, AI summary and structured body. */
export function EssayView({ v, lang, href, commentary }: {
  v: Essay; lang: ReaderLang; href?: string | null; commentary?: Block[];
}) {
  const source = safeUrl(href);
  const logo = mediaUrl(v.logo);
  const title = plain(v.title);
  const titleZh = plain(v.titleZh);
  const author = plain(v.author);
  const deck = plain(v.deck);
  const note = plain(v.note);
  const filed = Array.isArray(v.filed) ? v.filed.filter(plain) : [];
  const points = Array.isArray(v.ai?.points) ? v.ai.points.filter(plain) : [];
  const metaParts = plain(v.meta).split(" · ");
  const readPart = metaParts.find((p) => /min read|^(?:阅读)?(?:约\s*)?\d+\s*分钟$/i.test(p));
  const rest = metaParts.filter((p) => p !== readPart).join(" · ");
  const readLabel = readPart?.replace(/(\d+)\s*min read/i, "阅读约 $1 分钟");
  const byline = (
    <>
      <span className={logo ? `${r.avatar} ${r.avatarLogo}` : r.avatar}>
        {logo ? <img src={logo} alt="" /> : plain(v.initials)}
      </span>
      <div>
        <div className={r.byName}>{author}</div>
        <div className={r.byMetaLine}>
          <span className={r.byMeta}>{rest}</span>
          {readLabel && <span className={r.readTime}>{readLabel}</span>}
        </div>
      </div>
    </>
  );
  return (
    <>
      <div className={r.kicker}>{plain(v.kicker)}</div>
      <h1 className={`${r.title} ${s.title}`}>{titleZh || title}</h1>
      {title && titleZh && titleZh !== title && <p className={r.subtitle}>{title}</p>}
      {deck && <p className={r.deck}>{deck}</p>}
      {note && (
        <p className={s.note} role="status">
          {source && !note.startsWith("正在加载") ? <a href={source} target="_blank" rel="noopener noreferrer">{note}</a> : note}
        </p>
      )}
      <div className={r.byline}>
        {source ? (
          <a className={r.bylineLink} href={source} target="_blank" rel="noreferrer noopener" title={`打开 ${author} 原文`}>
            {byline}
          </a>
        ) : byline}
      </div>
      <div className={r.rule} />

      <AiSummary ai={{ points, foot: plain(v.ai?.foot) || undefined }} />
      {!!commentary?.length && (
        <details className={s.commentary}>
          <summary>AI 解读</summary>
          <EssayBody blocks={commentary} lang="zh" href={source} />
        </details>
      )}
      <EssayBody blocks={Array.isArray(v.blocks) ? v.blocks : []} lang={lang} href={source} />

      {filed.length > 0 && (
        <div className={`${r.filed} ${s.tags}`}>
          <span>Filed under</span>
          {filed.map((f, i) => <i key={i}>{f}</i>)}
        </div>
      )}

      <div className={r.end}>
        <i />
        Discovery One Journal
      </div>
    </>
  );
}
