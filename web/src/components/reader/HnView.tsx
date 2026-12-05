import type { Hn } from "../../readerContent";
import r from "../Reader.module.css";
import { AiSummary } from "./AiSummary";
import s from "./ReaderViews.module.css";

/** The Hacker News item: the submission as posted — title, meta, the author's own text — then AI summary and picks */
export function HnView({ v, id }: { v: Hn; id: string }) {
  return (
    <>
      <div className={s.hnHead}>
        <span className={s.hnMark}>Y</span>
        <div>
          <div className={s.sourceMeta}>
            {v.points} · by {v.by} · {v.when}
          </div>
          {v.link && <div className={s.hnLink}>{v.link}</div>}
        </div>
      </div>
      <h1 className={`${r.title} ${s.hnTitle}`}>{v.titleZh || v.ask}</h1>
      {v.titleZh && v.titleZh !== v.ask && <p className={r.subtitle}>{v.ask}</p>}

      <AiSummary ai={v.ai} id={`${id}-ai`} />

      <div className={r.rule} />

      <div className={s.hnBody}>
        {v.body.map((p, i) => (
          <p key={i}>{p}</p>
        ))}
      </div>
      <div className={s.hnFoot}>— 原文来自 {v.by} · {v.comments}</div>

      <div className={s.picks} id={`${id}-picks`}>
        <div className={s.anHead}>
          <i className={s.aiDot} aria-hidden />
          <span>讨论精选</span>
          <em>高赞评论摘要</em>
        </div>
        {v.picks.map((p) => (
          <div key={p.who} className={s.pick}>
            <div className={s.pickWho}>
              {p.who} <em>{p.ago}</em>
            </div>
            <p>{p.text}</p>
          </div>
        ))}
      </div>
    </>
  );
}
