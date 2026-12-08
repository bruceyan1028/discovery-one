import { mmss } from "../../lib/math";
import type { Thread, TweetMedia } from "../../readerContent";
import r from "../Reader.module.css";
import { AiSummary } from "./AiSummary";
import s from "./ReaderViews.module.css";

const ICONS = {
  reply: "M8.5 3.5 4 8l4.5 4.5M4 8h6.5c3 0 5 1.8 5 4.5 0 1-.2 1.8-.6 2.5",
  repost: "M5.5 7.5 8 5l2.5 2.5M8 5v8M14.5 12.5 12 15l-2.5-2.5M12 15V7",
  like: "M10 16.4S3.8 12.7 3.8 8.6A3.2 3.2 0 0 1 10 7a3.2 3.2 0 0 1 6.2 1.6c0 4.1-6.2 7.8-6.2 7.8z",
  views: "M2.8 14V6.2M7.2 14V9.6M11.6 14V4.4M16 14v-3",
  bookmark: "M6 3.6h8v12.8l-4-2.9-4 2.9z",
  share: "M10 3.2v9.3M6.8 6.4 10 3.2l3.2 3.2M4.4 12.4v4.4h11.2v-4.4",
};

function Icon({ d }: { d: string }) {
  return (
    <svg width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
      <path d={d} />
    </svg>
  );
}

function Media({ m }: { m: TweetMedia }) {
  if (m.kind === "image") {
    if (m.url) return <img className={s.xMediaImg} src={m.url} alt={m.alt} loading="lazy" />;
    return <div className={s.xMediaImg} style={{ background: m.bg }} role="img" aria-label={m.alt} />;
  }
  if (m.url) {
    return (
      <div className={s.xMediaVid}>
        <video controls playsInline preload="metadata" src={m.url} poster={m.poster || undefined} aria-label={m.alt} />
        {m.duration > 0 && <span className={s.xDur}>{mmss(m.duration)}</span>}
      </div>
    );
  }
  return (
    <div className={s.xMediaVid} style={{ background: m.bg }} role="img" aria-label={m.alt}>
      <span className={s.xPlay}>
        <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
          <path d="M8 4.8v14.4a1 1 0 0 0 1.5.87l11-7.2a1 1 0 0 0 0-1.74l-11-7.2A1 1 0 0 0 8 4.8z" />
        </svg>
      </span>
      <span className={s.xDur}>{mmss(m.duration)}</span>
    </div>
  );
}

/** The X view: the summary, then the thread in the platform's own form — media, quotes and the action row */
export function ThreadView({ v }: { v: Thread }) {
  return (
    <>
      <div className={r.kicker}>X · @{v.handle.replace(/^@/, "")}</div>
      {v.titleZh && <h1 className={`${r.title} ${s.paperTitle}`}>{v.titleZh}</h1>}
      {v.titleZh && v.title && v.titleZh !== v.title && <p className={r.subtitle}>{v.title}</p>}
      <AiSummary ai={v.ai} />

      <div className={s.xList}>
        {v.tweets.map((t, i) => (
          <article key={i} className={s.xTweet}>
            <div className={s.xRail}>
              <span className={v.logo ? `${s.xAvatar} ${s.xAvatarLogo}` : s.xAvatar} style={v.logo ? undefined : { background: v.tone }}>
                {v.logo ? <img src={v.logo} alt="" /> : v.name.slice(0, 1)}
              </span>
              {i < v.tweets.length - 1 && <span className={s.xLine} />}
            </div>
            <div className={s.xBody}>
              <header className={s.xHead}>
                <b className={s.xName}>{v.name}</b>
                {v.verified && (
                  <span className={s.xCheck} aria-label="已认证">
                    <svg width="14" height="14" viewBox="0 0 20 20" aria-hidden>
                      <path
                        fill="currentColor"
                        d="M10 1.6l2.1 1.6 2.6-.3 1.1 2.4 2.3 1.3-.5 2.6.9 2.5-2 1.7-.7 2.6-2.6.2-2 1.7-2.3-1.2-2.6.4-1.1-2.4-2.3-1.3.5-2.5-.9-2.6 2-1.7.7-2.5 2.6-.3z"
                      />
                      <path d="M6.6 10.2l2.3 2.3 4.5-4.9" fill="none" stroke="#fff" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  </span>
                )}
                <span className={s.xHandle}>{v.handle}</span>
                <span className={s.xDot}>·</span>
                <span className={s.xAgo}>{v.ago}</span>
                <button type="button" className={s.xMore} aria-label="更多">
                  ···
                </button>
              </header>

              <div className={s.xText}>{t.text}</div>

              {t.media && (
                <div className={t.media.length > 1 ? `${s.xMedia} ${s.xMediaGrid}` : s.xMedia}>
                  {t.media.map((m, j) => (
                    <Media key={j} m={m} />
                  ))}
                </div>
              )}

              {t.quote && (
                <div className={s.xQuote}>
                  <div className={s.xQuoteHead}>
                    <span className={s.xQAvatar}>{t.quote.name.slice(0, 1)}</span>
                    <b>{t.quote.name}</b>
                    <span className={s.xHandle}>{t.quote.handle}</span>
                    <span className={s.xDot}>·</span>
                    <span className={s.xAgo}>{t.quote.ago}</span>
                  </div>
                  <p className={s.xQuoteText}>{t.quote.text}</p>
                </div>
              )}

              <div className={s.xActions}>
                <button type="button" className={s.xAct} aria-label={`${t.stats.replies} 条回复`}>
                  <Icon d={ICONS.reply} />
                  <span>{t.stats.replies}</span>
                </button>
                <button type="button" className={`${s.xAct} ${s.xRepost}`} aria-label={`${t.stats.reposts} 次转载`}>
                  <Icon d={ICONS.repost} />
                  <span>{t.stats.reposts}</span>
                </button>
                <button type="button" className={`${s.xAct} ${s.xLike}`} aria-label={`${t.stats.likes} 次喜欢`}>
                  <Icon d={ICONS.like} />
                  <span>{t.stats.likes}</span>
                </button>
                <button type="button" className={s.xAct} aria-label={`${t.stats.views} 次查看`}>
                  <Icon d={ICONS.views} />
                  <span>{t.stats.views}</span>
                </button>
                <span className={s.xSpacer} />
                <button type="button" className={s.xAct} aria-label="书签">
                  <Icon d={ICONS.bookmark} />
                </button>
                <button type="button" className={s.xAct} aria-label="分享">
                  <Icon d={ICONS.share} />
                </button>
              </div>
            </div>
          </article>
        ))}
      </div>
    </>
  );
}
