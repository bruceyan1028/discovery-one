import { useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import { findArticle, originalHref } from "../../library";
import { mmss } from "../../lib/math";
import type { Podcast } from "../../readerContent";
import r from "../Reader.module.css";
import { AiSummary } from "./AiSummary";
import s from "./ReaderViews.module.css";

/** a small waveform drawn once, as bars; the played fraction is tinted by the fill layer */
function bars(n: number) {
  const out: number[] = [];
  let seed = 7;
  for (let i = 0; i < n; i++) {
    seed = (seed * 16807) % 2147483647;
    const rnd = seed / 2147483647;
    const env = 0.55 + 0.45 * Math.sin(i / 9);
    out.push(0.18 + Math.abs(rnd - 0.5) * 1.7 * env);
  }
  return out;
}
const BARS = bars(96);
const RATES = [0.75, 1, 1.25, 1.5, 2];

/** The podcast view: a transport playing the real enclosure, the AI summary, then the transcript that follows the playhead */
export function PodcastView({ v, id }: { v: Podcast; id: string }) {
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [rate, setRate] = useState(1);
  const [speedOpen, setSpeedOpen] = useState(false);
  const [follow, setFollow] = useState(true);
  // the episode's audio file: the feed enclosure first, then a server probe
  const [src, setSrc] = useState<string | null>(v.audio ?? null);
  const [probed, setProbed] = useState(Boolean(v.audio));
  const [duration, setDuration] = useState(v.duration);
  const audio = useRef<HTMLAudioElement>(null);
  const article = findArticle(id);
  const href = originalHref(article);
  const rowRefs = useRef<Array<HTMLDivElement | null>>([]);
  const scroller = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (v.audio) {
      setSrc(v.audio);
      setProbed(true);
      return;
    }
    if (!href) {
      setProbed(true);
      return;
    }
    let alive = true;
    fetch(`/api/audio?url=${encodeURIComponent(href)}`, { cache: "no-store" })
      .then((res) => (res.ok ? res.json() : null))
      .then((data: { audio?: string | null } | null) => {
        if (!alive) return;
        setSrc(data?.audio ?? null);
        setProbed(true);
      })
      .catch(() => {
        if (alive) setProbed(true);
      });
    return () => {
      alive = false;
    };
  }, [href, v.audio]);

  // the demo transcripts keep their own clock; a real file drives the playhead
  useEffect(() => {
    if (playing || src) return;
    const h = setInterval(() => {
      setTime((t) => {
        const n = t + 0.5 * rate;
        if (n >= duration) {
          setPlaying(false);
          return duration;
        }
        return n;
      });
    }, 500);
    return () => clearInterval(h);
  }, [playing, rate, duration, src]);

  const play = () => {
    const el = audio.current;
    if (src && el) {
      if (playing) el.pause();
      else void el.play().catch(() => setPlaying(false));
      return;
    }
    setPlaying((p) => !p);
  };
  const onLoaded = () => {
    const el = audio.current;
    if (el && Number.isFinite(el.duration) && el.duration > 0) setDuration(el.duration);
  };
  const onTick = () => {
    const el = audio.current;
    if (el) setTime(el.currentTime);
  };
  useEffect(() => {
    const el = audio.current;
    if (el) el.playbackRate = rate;
  }, [rate, src]);

  // the line being spoken: the last cue that has started
  const active = useMemo(() => {
    let idx = 0;
    for (let i = 0; i < v.transcript.length; i++) if (v.transcript[i].at <= time + 0.5) idx = i;
    return idx;
  }, [time, v.transcript]);

  // follow the playhead: keep the active line in the middle of the list; glide for a line or two, jump for a seek
  useEffect(() => {
    if (!follow) return;
    const row = rowRefs.current[active];
    const box = scroller.current;
    if (!row || !box) return;
    const top = row.offsetTop - box.clientHeight / 2 + row.clientHeight / 2;
    const target = Math.max(0, Math.min(box.scrollHeight - box.clientHeight, top));
    const far = Math.abs(target - box.scrollTop) > 600;
    box.scrollTo({ top: target, behavior: far ? "auto" : "smooth" });
  }, [active, follow]);

  const k = duration > 0 ? Math.min(1, time / duration) : 0;
  const seek = (to: number) => {
    const next = Math.min(duration, Math.max(0, to));
    setTime(next);
    if (src && audio.current) audio.current.currentTime = next;
    setFollow(true);
  };
  const step = (d: number) => seek(time + d);
  const seekFromWave = (e: MouseEvent<HTMLDivElement>) => {
    const b = e.currentTarget.getBoundingClientRect();
    setFollow(true);
    seek(((e.clientX - b.left) / b.width) * duration);
  };

  return (
    <>
      <div className={r.kicker}>{v.show} · Podcast</div>
      <h1 className={`${r.title} ${s.paperTitle}`}>{v.titleZh || v.title}</h1>
      {v.titleZh && v.titleZh !== v.title && <p className={r.subtitle}>{v.title}</p>}
      <div className={s.sourceMeta}>{v.meta}</div>

      {/* the transport */}
      <div className={s.cast}>
        <button type="button" className={s.skip} aria-label="后退 15 秒" onClick={() => step(-15)}>
          <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden>
            <path d="M9 5 4 10l5 5M15 5l-5 5 5 5" />
          </svg>
          15
        </button>
        <button type="button" className={s.playBig} aria-label={playing ? "暂停" : "播放"} onClick={play}>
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
        <button type="button" className={s.skip} aria-label="前进 15 秒" onClick={() => step(15)}>
          15
          <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden>
            <path d="M11 5l5 5-5 5M5 5l5 5-5 5" />
          </svg>
        </button>
        <span className={s.castTime}>
          {mmss(time)} <em>/ {duration > 0 ? mmss(duration) : "--:--"}</em>
        </span>
        <div className={s.speedWrap}>
          <button
            type="button"
            className={s.rateBtn}
            aria-label="播放速度"
            aria-haspopup="menu"
            aria-expanded={speedOpen}
            onClick={() => setSpeedOpen((o) => !o)}
          >
            {rate}×
          </button>
          {speedOpen && (
            <div className={s.speedMenu} role="menu">
              {RATES.map((x) => (
                <button
                  key={x}
                  type="button"
                  role="menuitemradio"
                  aria-checked={x === rate}
                  className={x === rate ? `${s.speedItem} ${s.speedOn}` : s.speedItem}
                  onClick={() => {
                    setRate(x);
                    setSpeedOpen(false);
                  }}
                >
                  {x}×
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
      <div className={s.wave} onClick={seekFromWave} role="presentation" aria-hidden>
        {BARS.map((h, i) => (
          <i key={i} style={{ height: `${Math.round(h * 100)}%`, opacity: i / BARS.length <= k ? 1 : 0.28 }} />
        ))}
      </div>
      {src ? (
        <audio
          ref={audio}
          src={src}
          preload="metadata"
          onLoadedMetadata={onLoaded}
          onTimeUpdate={onTick}
          onPlay={() => setPlaying(true)}
          onPause={() => setPlaying(false)}
          onEnded={() => setPlaying(false)}
          onError={() => {
            // the enclosure resolved but will not stream here: offer the original episode instead
            setSrc(null);
            setPlaying(false);
          }}
          className={s.audio}
        />
      ) : probed ? (
        <p className={s.castHint}>
          未能解析到音频文件。
          {href && (
            <>
              {" "}
              <a href={href} target="_blank" rel="noreferrer">
                打开原节目收听
              </a>
            </>
          )}
        </p>
      ) : (
        <p className={s.castHint}>正在解析音频…</p>
      )}

      {v.notes && (
        <div className={s.notes}>
          <div className={s.notesHead}>
            <i className={s.aiDot} aria-hidden />
            节目简介
          </div>
          <p className={s.notesBody}>{v.notes}</p>
        </div>
      )}

      <AiSummary ai={v.ai} id={`${id}-ai`} />

      <div className={s.an} id={`${id}-an`}>
        <div className={s.anHead}>
          <i className={s.aiDot} aria-hidden />
          <span>AI 分析</span>
          <em>由模型生成 · 点击时间跳转</em>
        </div>
        {v.analysis.map((a) => (
          <div className={s.anItem} key={a.label}>
            <button type="button" className={s.anWhen} onClick={() => seek(a.at)} aria-label={`跳到 ${a.label}`}>
              {a.label}
            </button>
            <div>
              <div className={s.anTitle}>{a.title}</div>
              <div className={s.anBody}>{a.body}</div>
            </div>
          </div>
        ))}
      </div>

      <div className={s.trHead} id={`${id}-tr`}>
        <span className={s.trTitle}>转录</span>
        <label className={s.follow}>
          <input type="checkbox" checked={follow} onChange={(e) => setFollow(e.target.checked)} />
          随播放滚动
        </label>
      </div>
      <div
        className={s.tr}
        ref={scroller}
        onWheel={() => setFollow(false)}
        onTouchMove={() => setFollow(false)}
      >
        {v.transcript.map((cue, i) => (
          <div
            key={cue.at}
            ref={(el) => {
              rowRefs.current[i] = el;
            }}
            className={i === active ? `${s.cue} ${s.cueOn}` : s.cue}
          >
            <button type="button" className={s.cueAt} onClick={() => seek(cue.at)} aria-label={`跳到 ${mmss(cue.at)}`}>
              {mmss(cue.at)}
            </button>
            <div className={s.cueBody}>
              <span className={s.cueWho}>{cue.who}</span>
              <p>{cue.text}</p>
            </div>
          </div>
        ))}
      </div>
    </>
  );
}
