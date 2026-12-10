import { useEffect, useRef, useState, type CSSProperties, type MouseEvent } from "react";
import { mmss } from "../../lib/math";
import type { Video } from "../../readerContent";
import r from "../Reader.module.css";
import { AiSummary } from "./AiSummary";
import s from "./ReaderViews.module.css";

const RATES = [0.75, 1, 1.25, 1.5, 2];

function PlayGlyph({ playing, size = 20 }: { playing: boolean; size?: number }) {
  return playing ? (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden>
      <rect x="6" y="4" width="4" height="16" rx="1" />
      <rect x="14" y="4" width="4" height="16" rx="1" />
    </svg>
  ) : (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="currentColor" aria-hidden>
      <path d="M8 4.8v14.4a1 1 0 0 0 1.5.87l11-7.2a1 1 0 0 0 0-1.74l-11-7.2A1 1 0 0 0 8 4.8z" />
    </svg>
  );
}

/** The video view: a YouTube-style player (seek, volume, speed, fullscreen, a floating mini player), then the AI parts */
export function VideoView({ v, id }: { v: Video; id: string }) {
  const [playing, setPlaying] = useState(false);
  const [time, setTime] = useState(0);
  const [rate, setRate] = useState(1);
  const [muted, setMuted] = useState(false);
  const [vol, setVol] = useState(0.8);
  const [speedOpen, setSpeedOpen] = useState(false);
  const [full, setFull] = useState(false);
  const [miniOn, setMiniOn] = useState(false);
  const [miniBox, setMiniBox] = useState({ left: 0, top: 0, width: 420 });
  // where the embed starts when a timestamp is picked before playback
  const [startAt, setStartAt] = useState(0);
  const playerRef = useRef<HTMLDivElement>(null);
  const frameRef = useRef<HTMLIFrameElement>(null);
  const playingRef = useRef(false);
  const startedRef = useRef(false);
  // a YouTube id means the official player is embedded; the simulated player
  // below is the fallback for demo items that have no real video behind them
  const embedded = Boolean(v.videoId);
  const posterStyle: CSSProperties = /^(?:https?:|\/|url\()/.test(v.poster)
    ? { backgroundImage: `url("${v.poster}")`, backgroundSize: "cover", backgroundPosition: "center" }
    : { background: v.poster };

  useEffect(() => {
    playingRef.current = playing;
  }, [playing]);

  // the inline player leaving the reader's viewport starts the floating mini player (if the video has started)
  useEffect(() => {
    const box = playerRef.current;
    // an embed keeps playing when scrolled away; a floating copy would restart it
    if (!box || embedded) return;
    let el: HTMLElement | null = box.parentElement;
    while (el) {
      const cs = getComputedStyle(el);
      if ((cs.overflowY === "auto" || cs.overflowY === "scroll") && el.scrollHeight > el.clientHeight) break;
      el = el.parentElement;
    }
    const io = new IntersectionObserver(
      ([e]) => {
        if (e.isIntersecting) setMiniOn(false);
        else if (playingRef.current || startedRef.current) setMiniOn(true);
      },
      { root: el ?? undefined, threshold: 0.01 },
    );
    io.observe(box);
    return () => io.disconnect();
  }, [embedded]);

  useEffect(() => {
    // the embed reports its own clock; this interval only drives the simulated player
    if (!playing || embedded) return;
    const h = setInterval(() => {
      setTime((t) => {
        const n = t + 0.25 * rate;
        if (n >= v.duration) {
          setPlaying(false);
          return v.duration;
        }
        return n;
      });
    }, 250);
    return () => clearInterval(h);
  }, [playing, rate, v.duration, embedded]);

  useEffect(() => {
    const on = () => setFull(document.fullscreenElement === playerRef.current);
    document.addEventListener("fullscreenchange", on);
    return () => document.removeEventListener("fullscreenchange", on);
  }, []);

  // the mini player is centred on the reader card, not on the window: follow the card as it resizes
  useEffect(() => {
    if (!miniOn) return;
    const reader = playerRef.current?.closest('[aria-label="Article reader"]') as HTMLElement | null;
    if (!reader) return;
    const place = () => {
      const r = reader.getBoundingClientRect();
      const width = Math.min(420, Math.max(240, r.width - 24));
      setMiniBox({
        left: Math.round(r.left + (r.width - width) / 2),
        top: Math.round(r.top),
        width,
      });
    };
    const raf = requestAnimationFrame(place);
    const ro = new ResizeObserver(place);
    ro.observe(reader);
    addEventListener("resize", place);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      removeEventListener("resize", place);
    };
  }, [miniOn]);

  const k = v.duration > 0 ? Math.min(1, time / v.duration) : 0;
  const togglePlay = () => {
    startedRef.current = true;
    setPlaying((p) => !p);
  };
  /** timeline jumps drive the embed through YouTube's postMessage API */
  const seek = (to: number) => {
    const next = Math.max(0, to);
    if (!embedded) {
      setTime(Math.min(v.duration, next));
      return;
    }
    setTime(next);
    if (playing) {
      frameRef.current?.contentWindow?.postMessage(
        JSON.stringify({ event: "command", func: "seekTo", args: [next, true] }),
        "*",
      );
    } else {
      setStartAt(next);
      startedRef.current = true;
      setPlaying(true);
    }
  };
  const seekTo = (e: MouseEvent<HTMLDivElement>) => {
    const b = e.currentTarget.getBoundingClientRect();
    seek(((e.clientX - b.left) / b.width) * v.duration);
  };
  const toggleFull = () => {
    if (document.fullscreenElement) {
      void document.exitFullscreen().catch(() => undefined);
    } else {
      const p = playerRef.current?.requestFullscreen?.();
      if (p && typeof p.catch === "function") p.catch(() => undefined);
    }
  };
  const backToPlayer = () => {
    setMiniOn(false);
    playerRef.current?.scrollIntoView({ behavior: "smooth", block: "center" });
  };

  return (
    <>
      <div>
        <div className={s.player} ref={playerRef}>
          {embedded ? (
            playing ? (
              <iframe
                ref={frameRef}
                className={s.embed}
                src={`https://www.youtube-nocookie.com/embed/${v.videoId}?autoplay=1&rel=0&modestbranding=1&playsinline=1&enablejsapi=1${startAt ? `&start=${Math.floor(startAt)}` : ""}`}
                title={v.titleZh || v.title}
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share"
                allowFullScreen
              />
            ) : (
              <>
                <div className={s.poster} style={posterStyle} aria-hidden />
                <div className={s.posterGrain} aria-hidden />
                <button type="button" className={s.playZone} aria-label="播放" onClick={togglePlay}>
                  <span className={s.playBtn}>
                    <PlayGlyph playing={false} size={22} />
                  </span>
                </button>
                <span className={s.ytBadge}>YouTube</span>
              </>
            )
          ) : (
            <>
          <div className={s.poster} style={posterStyle} aria-hidden />
          <div className={s.posterGrain} aria-hidden />
          <button
            type="button"
            className={s.playZone}
            aria-label={playing ? "暂停" : "播放"}
            onClick={togglePlay}
          >
            <span className={s.playBtn}>
              <PlayGlyph playing={playing} size={22} />
            </span>
          </button>

          <div className={s.vbar}>
            <button
              type="button"
              className={s.ctl}
              aria-label={playing ? "暂停" : "播放"}
              onClick={togglePlay}
            >
              <PlayGlyph playing={playing} size={16} />
            </button>
            <span className={s.vtime}>{mmss(time)}</span>
            <div className={s.track} onClick={seekTo} role="presentation">
              <div className={s.fill} style={{ width: (k * 100).toFixed(2) + "%" }} />
            </div>
            <span className={s.vtime}>{mmss(v.duration)}</span>

            <button
              type="button"
              className={s.ctl}
              aria-label={muted ? "取消静音" : "静音"}
              onClick={() => setMuted((m) => !m)}
            >
              {muted || vol === 0 ? (
                <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden>
                  <path d="M3.5 8v4h3l4 3.5v-11L6.5 8zM14 8.5l-3.5 3M10.5 8.5l3.5 3" />
                </svg>
              ) : (
                <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" aria-hidden>
                  <path d="M3.5 8v4h3l4 3.5v-11L6.5 8zM13 7.5a3.5 3.5 0 0 1 0 5M15.5 5a7 7 0 0 1 0 10" />
                </svg>
              )}
            </button>
            <input
              className={s.vol}
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={muted ? 0 : vol}
              aria-label="音量"
              onChange={(e) => {
                const x = Number(e.target.value);
                setVol(x);
                setMuted(x === 0);
              }}
            />

            <div className={s.speedWrap}>
              <button
                type="button"
                className={s.ctlWide}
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

            <button
              type="button"
              className={s.ctl}
              aria-label={full ? "退出全屏" : "全屏"}
              onClick={toggleFull}
            >
              {full ? (
                <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden>
                  <path d="M7.5 3.5v4h-4M12.5 3.5v4h4M7.5 16.5v-4h-4M12.5 16.5v-4h4" />
                </svg>
              ) : (
                <svg width="16" height="16" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden>
                  <path d="M3.5 7.5v-4h4M16.5 7.5v-4h-4M3.5 12.5v4h4M16.5 12.5v4h-4" />
                </svg>
              )}
            </button>
          </div>
            </>
          )}
        </div>
        {embedded && (
          <div className={s.embedNote}>
            <a href={`https://www.youtube.com/watch?v=${v.videoId}`} target="_blank" rel="noreferrer">
              无法播放？在 YouTube 打开
            </a>
          </div>
        )}
      </div>

      <div className={s.sourceRow}>
        <span className={v.logo ? `${s.channelChip} ${s.channelChipLogo}` : s.channelChip}>
          {v.logo ? <img src={v.logo} alt="" /> : v.channel.slice(0, 1)}
        </span>
        <div>
          <div className={s.sourceName}>{v.channel}</div>
          <div className={s.sourceMeta}>{v.meta}</div>
        </div>
      </div>
      <h1 className={`${r.title} ${s.paperTitle}`}>{v.titleZh || v.title}</h1>
      {v.titleZh && v.titleZh !== v.title && <p className={r.subtitle}>{v.title}</p>}

      {v.desc && (
        <div className={s.notes}>
          <div className={s.notesHead}>
            <i className={s.aiDot} aria-hidden />
            简介
          </div>
          <p className={s.notesBody}>{v.desc}</p>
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

      {miniOn && !embedded && (
        <div
          className={s.mini}
          role="complementary"
          aria-label="悬浮播放器"
          style={{ left: miniBox.left, top: miniBox.top, width: miniBox.width }}
        >
          <div className={s.miniPoster} style={posterStyle} onClick={backToPlayer} role="presentation" title="回到视频">
            <span className={s.miniTime}>{mmss(time)}</span>
          </div>
          <div className={s.miniBar}>
            <button type="button" className={s.miniBtn} aria-label={playing ? "暂停" : "播放"} onClick={togglePlay}>
              <PlayGlyph playing={playing} size={14} />
            </button>
            <div className={s.miniTrack} onClick={seekTo} role="presentation">
              <div className={s.miniFill} style={{ width: (k * 100).toFixed(2) + "%" }} />
            </div>
            <button
              type="button"
              className={s.miniBtn}
              aria-label="关闭悬浮播放"
              onClick={() => {
                setMiniOn(false);
                setPlaying(false);
              }}
            >
              <svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" aria-hidden>
                <path d="M5 5l10 10M15 5 5 15" />
              </svg>
            </button>
          </div>
        </div>
      )}
    </>
  );
}
