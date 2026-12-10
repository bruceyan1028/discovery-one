import { useEffect, useState } from "react";
import { mmss } from "../../lib/math";
import type { Note } from "../../readerContent";
import r from "../Reader.module.css";
import { AiSummary } from "./AiSummary";
import s from "./ReaderViews.module.css";

/** demo notes carry a gradient string; a real note carries a baked or remote image URL */
const fill = (value: string) =>
  value.includes("gradient(")
    ? { background: value }
    : { backgroundImage: `url("${value}")`, backgroundSize: "cover", backgroundPosition: "center" };

/** The 小红书 note: author, the AI summary first, then either the image set or the video, the caption and tags */
export function NoteView({ v }: { v: Note }) {
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);

  useEffect(() => {
    if (!playing || !v.video) return;
    const h = setInterval(() => {
      setTime((t) => {
        const n = t + 0.25;
        if (n >= v.video!.duration) {
          setPlaying(false);
          return v.video!.duration;
        }
        return n;
      });
    }, 250);
    return () => clearInterval(h);
  }, [playing, v.video]);

  const dur = v.video?.duration ?? 0;
  const k = dur ? Math.min(1, time / dur) : 0;

  return (
    <>
      <div className={r.kicker}>小红书 · {v.video ? "视频笔记" : "图文笔记"}</div>
      <div className={s.bylineRow}>
        <span className={s.bigAvatar}>{v.author.slice(0, 1)}</span>
        <div>
          <div className={s.sourceName}>{v.author}</div>
          <div className={s.sourceMeta}>{v.ago}</div>
        </div>
      </div>

      <AiSummary ai={v.ai} />

      {v.video ? (
        <div className={s.noteVideo}>
          <div className={s.nvPoster} style={fill(v.video.poster)} role="img" aria-label={v.caption.slice(0, 40)}>
            <button type="button" className={s.nvPlay} aria-label={playing ? "暂停" : "播放"} onClick={() => setPlaying((p) => !p)}>
              {playing ? (
                <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
                  <rect x="6" y="4" width="4" height="16" rx="1" />
                  <rect x="14" y="4" width="4" height="16" rx="1" />
                </svg>
              ) : (
                <svg width="20" height="20" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
                  <path d="M8 4.8v14.4a1 1 0 0 0 1.5.87l11-7.2a1 1 0 0 0 0-1.74l-11-7.2A1 1 0 0 0 8 4.8z" />
                </svg>
              )}
            </button>
            <span className={s.nvDur}>{mmss(dur)}</span>
            <div className={s.nvBar}>
              <div className={s.nvTrack}>
                <div className={s.nvFill} style={{ width: (k * 100).toFixed(2) + "%" }} />
              </div>
              <span className={s.nvTime}>
                {mmss(time)} / {mmss(dur)}
              </span>
            </div>
          </div>
        </div>
      ) : (
        <div className={s.gallery}>
          {(v.images ?? []).map((g, i) => (
            <div key={i} className={s.shot}>
              <div className={s.shotImg} style={fill(g)} />
              <span className={s.shotNo}>
                {i + 1}/{(v.images ?? []).length}
              </span>
            </div>
          ))}
        </div>
      )}

      <p className={s.caption}>{v.caption}</p>
      <div className={s.tags}>
        {v.tags.map((t) => (
          <i key={t}>#{t}</i>
        ))}
      </div>
      <div className={s.stats}>
        <span>
          <b>{v.likes}</b> 赞
          <span className={s.statsSep} />
          <b>{v.saves}</b> 收藏
        </span>
      </div>
    </>
  );
}
