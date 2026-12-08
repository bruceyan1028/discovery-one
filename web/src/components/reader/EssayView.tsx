import type { Essay } from "../../readerContent";
import type { ReaderLang } from "../../lib/readerLang";
import r from "../Reader.module.css";
import { AiSummary } from "./AiSummary";

/** The default reading view: 文章 and 公众号 share it — kicker, title, byline, AI summary, then the essay */
export function EssayView({ v, lang, href }: { v: Essay; lang: ReaderLang; href?: string | null }) {
  // the first paragraph takes the drop cap
  const firstP = v.blocks.findIndex((b) => b.t === "p");
  // published time and reading time are separate figures, never one string
  const metaParts = v.meta.split(" · ");
  const readPart = metaParts.find((p) => /min read/i.test(p));
  const rest = metaParts.filter((p) => p !== readPart).join(" · ");
  const readLabel = readPart?.replace(/(\d+)\s*min read/i, "阅读约 $1 分钟");
  return (
    <>
      <div className={r.kicker}>{v.kicker}</div>
      <h1 className={r.title}>{v.titleZh || v.title}</h1>
      {v.titleZh && v.titleZh !== v.title && <p className={r.subtitle}>{v.title}</p>}
      <p className={r.deck}>{v.deck}</p>
      {v.note && <p className={r.deckNote}>{v.note}</p>}
      <div className={r.byline}>
        {(() => {
          const avatar = (
            <span className={v.logo ? `${r.avatar} ${r.avatarLogo}` : r.avatar}>
              {v.logo ? <img src={v.logo} alt="" /> : v.initials}
            </span>
          );
          const text = (
            <div>
              <div className={r.byName}>{v.author}</div>
              <div className={r.byMetaLine}>
                <span className={r.byMeta}>{rest}</span>
                {readLabel && <span className={r.readTime}>{readLabel}</span>}
              </div>
            </div>
          );
          return href ? (
            <a className={r.bylineLink} href={href} target="_blank" rel="noreferrer noopener" title={`打开 ${v.author} 原文`}>
              {avatar}
              {text}
            </a>
          ) : (
            <>
              {avatar}
              {text}
            </>
          );
        })()}
      </div>
      <div className={r.rule} />

      <AiSummary ai={v.ai} />

      <div className={r.body}>
        {v.blocks.map((b, i) => {
          if (b.t === "p") {
            return (
              <p key={`p${i}`} className={i === firstP ? r.lede : undefined}>
                {lang === "orig" || !b.text_zh
                  ? b.text
                  : lang === "zh"
                    ? b.text_zh
                    : (
                        <>
                          {b.text_zh}
                          <span className={r.zhSource}>{b.text}</span>
                        </>
                      )}
              </p>
            );
          }
          if (b.t === "h") {
            return (
              <h2 key={b.id} id={b.id} className={r.h2}>
                <span className={r.num}>{b.num}</span>
                {lang !== "orig" && b.title_zh ? b.title_zh : b.title}
              </h2>
            );
          }
          if (b.t === "quote") {
            return (
              <blockquote key={`q${i}`} className={r.pull}>
                {lang !== "orig" && b.text_zh ? b.text_zh : b.text}
              </blockquote>
            );
          }
          if (b.t === "img") {
            if (!/^https?:\/\//i.test(b.src)) return null;
            return (
              <figure key={`i${i}`} className={r.docFigure}>
                <img src={b.src} alt={b.alt ?? ""} referrerPolicy="no-referrer" />
                {b.caption && <figcaption>{b.caption}</figcaption>}
              </figure>
            );
          }
          return (
            <figure key={`f${i}`} className={r.sheet}>
              <div className={r.film}>
                {b.frames.map((f) => (
                  <div className={r.cell} key={f.n}>
                    <div className={r.frame} style={{ backgroundImage: f.bg }} />
                    <span className={r.frameNo}>{f.n}</span>
                  </div>
                ))}
              </div>
              <figcaption>{b.caption}</figcaption>
            </figure>
          );
        })}
      </div>

      <div className={r.filed}>
        <span>Filed under</span>
        {v.filed.map((f) => (
          <i key={f}>{f}</i>
        ))}
      </div>

      {v.note && (
        <div className={r.notes}>
          <p>
            <sup>1</sup>
            {v.note}
          </p>
        </div>
      )}

      <div className={r.end}>
        <i />
        Discovery One Journal · No. 12
      </div>
    </>
  );
}
