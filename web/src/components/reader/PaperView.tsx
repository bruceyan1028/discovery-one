import type { Paper, PaperBlock } from "../../readerContent";
import type { ReaderLang } from "../../lib/readerLang";
import { MathBlock, RichText } from "./MathTex";
import r from "../Reader.module.css";
import { AiSummary } from "./AiSummary";
import s from "./ReaderViews.module.css";

/** one block of the paper, in whatever order the original had it */
function Block({ b, lang }: { b: PaperBlock; lang: ReaderLang }) {
  switch (b.t) {
    case "p":
      return (
        <p className={s.pp}>
          {lang === "orig" || !b.text_zh ? (
            <RichText text={b.text} />
          ) : lang === "zh" ? (
            b.text_zh
          ) : (
            <>
              {b.text_zh}
              <span className={r.zhSource}>
                <RichText text={b.text} />
              </span>
            </>
          )}
        </p>
      );
    case "h":
      return b.sub ? (
        <h3 className={s.pSub}>
          {b.num && <em>{b.num}</em>}
          {lang !== "orig" && b.title_zh ? b.title_zh : b.title}
        </h3>
      ) : (
        <h2 id={b.id} className={`${r.h2} ${s.pH2}`}>
          {b.num && <span className={r.num}>{b.num}</span>}
          {lang !== "orig" && b.title_zh ? b.title_zh : b.title}
        </h2>
      );
    case "img":
      return (
        <figure className={s.pFig}>
          <img className={s.pImg} src={b.src} alt="" referrerPolicy="no-referrer" />
          {b.caption && <figcaption>{b.caption}</figcaption>}
        </figure>
      );
    case "eq":
      return <MathBlock tex={b.text} />;
    case "fig":
      return (
        <figure className={s.pFig}>
          <div className={s.pFigImg} style={{ background: b.bg }} role="img" aria-label={b.caption} />
          <figcaption>{b.caption}</figcaption>
        </figure>
      );
    case "table":
      return (
        <figure className={s.pTable}>
          <div className={s.pTableScroll}>
            <table>
              <thead>
                <tr>
                  {b.head.map((h) => (
                    <th key={h}><RichText text={h} /></th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {b.rows.map((row, i) => (
                  <tr key={i}>
                    {row.map((c, j) => (
                      <td key={j}>{c}</td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <figcaption>{b.caption}</figcaption>
        </figure>
      );
    case "list":
      return (
        <ul className={s.pList}>
          {b.items.map((x) => (
            <li key={x}>{x}</li>
          ))}
        </ul>
      );
  }
}

/** The paper view: venue, authors, abstract; the AI summary; then the paper's own body, block by block */
export function PaperView({ v, lang }: { v: Paper; lang: ReaderLang }) {
  return (
    <>
      <div className={r.kicker}>{v.venue}</div>
      <h1 className={`${r.title} ${s.paperTitle}`}>{v.titleZh || v.title}</h1>
      {v.titleZh && v.titleZh !== v.title && <p className={r.subtitle}>{v.title}</p>}
      {v.authors && <div className={s.authors}>{v.authors}</div>}
      {(v.acceptedNote || (v.citations ?? 0) > 0) && (
        <div className={s.paperMeta}>
          {v.acceptedNote && <span>录用 · {v.acceptedNote}</span>}
          {(v.citations ?? 0) > 0 && <span>被引 {v.citations}</span>}
        </div>
      )}
      {v.affil && <div className={s.affil}>{v.affil}</div>}
      {v.note && <p className={r.deckNote}>{v.note}</p>}

      <AiSummary ai={v.ai} />

      <div className={s.abstract}>
        <span>Abstract</span>
        {v.abstractZh ? (
          <>
            <p>{v.abstractZh}</p>
            {v.abstractZh !== v.abstract && (
              <p className={s.abstractEn}>
                <RichText text={v.abstract} />
              </p>
            )}
          </>
        ) : (
          <p>{v.abstract}</p>
        )}
        {v.keywords && (
          <div className={s.kw}>
            <b>Keywords</b>
            <span>{v.keywords.join(" · ")}</span>
          </div>
        )}
      </div>

      <div className={s.paperBody}>
        {v.body.map((b, i) => (
          <Block key={i} b={b} lang={lang} />
        ))}
      </div>

      {v.refs.length > 0 && (
        <div className={s.refs}>
          <h3>References</h3>
          <ol>
            {v.refs.map((x) => (
              <li key={x}>{x}</li>
            ))}
          </ol>
        </div>
      )}
    </>
  );
}
