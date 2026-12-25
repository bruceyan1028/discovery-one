import { useEffect, useRef, useState, type CSSProperties } from "react";
import { clamp } from "../../lib/math";
import { clock, player, RATES, usePlayer, type Episode } from "../../lib/podcast";
import s from "./Podcast.module.css";

export function Cover({ src }: { src?: string }) {
  const [failed, setFailed] = useState("");
  return (
    <span className={s.cover} aria-hidden>
      {src && failed !== src ? <img src={src} alt="" referrerPolicy="no-referrer" onError={() => setFailed(src)} /> :
        <svg viewBox="0 0 80 80" fill="none" stroke="currentColor" strokeWidth="3" strokeLinecap="round">
          {[5, 11, 8, 18, 28, 12, 21, 15, 8, 4].map((h, i) =>
            <path key={i} d={"M" + (13 + i * 6) + " " + (40 - h) + "v" + h * 2} />)}
        </svg>}
    </span>
  );
}

export function Controls({ episode, time, rate, onRate }: {
  episode: Episode; time: number; rate: number; onRate?: (value: number) => void;
}) {
  const state = usePlayer();
  const active = state.episode?.id === episode.id;
  const playing = active && state.playing;
  const busy = active && state.busy;
  const disabled = !episode.src;
  return (
    <div className={s.controls}>
      <button type="button" className={s.skip} aria-label="后退 15 秒" disabled={disabled}
        onClick={() => player.seek(episode, time - 15)}>
        <svg viewBox="0 0 32 32" aria-hidden><path d="M11 2 6 7l5 5M7 7h10a11 11 0 1 1-11 11" /></svg>15
      </button>
      <button type="button" className={s.play} aria-label={playing ? "暂停" : state.error && active ? "重试播放" : "播放"}
        disabled={disabled} onClick={() => player.toggle(episode)}>
        {busy && <span className={s.spin} />}
        <svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor" aria-hidden>
          {playing ? <path d="M6 5h4v14H6zM14 5h4v14h-4z" /> : <path d="M7 4v16l13-8z" />}
        </svg>
      </button>
      <button type="button" className={s.skip} aria-label="前进 30 秒" disabled={disabled}
        onClick={() => player.seek(episode, time + 30)}>
        <svg viewBox="0 0 32 32" aria-hidden><path d="M21 2l5 5-5 5M25 7H15a11 11 0 1 0 11 11" /></svg>30
      </button>
      <select className={s.speed} value={rate} aria-label="播放速度" disabled={disabled}
        onChange={(e) => {
          const next = Number(e.target.value);
          onRate?.(next);
          player.setRate(episode.show, next);
        }}>
        {RATES.map((n) => <option key={n} value={n}>{n}×</option>)}
      </select>
    </div>
  );
}

export function Volume() {
  const { volume, muted } = usePlayer();
  const silent = muted || !volume;
  return (
    <div className={s.volume}>
      <button type="button" aria-label={silent ? "取消静音" : "静音"} onClick={() => player.volume(volume || 1, !silent)}>
        <svg width="18" height="18" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth="1.7"
          strokeLinecap="round" strokeLinejoin="round" aria-hidden>
          <path d="M3 9h4l5-4v14l-5-4H3z" />
          <path d={silent ? "m16 10 5 5m0-5-5 5" : "M15 9q3 3 0 6M18 6q6 6 0 12"} />
        </svg>
      </button>
      <input type="range" aria-label="音量" min="0" max="1" step="0.05" value={muted ? 0 : volume}
        onChange={(e) => player.volume(Number(e.target.value))} />
    </div>
  );
}

export function SeekBar({ episode, time, duration, onPreview, markers = [] }: {
  episode: Episode; time: number; duration: number; onPreview?: (time: number | null) => void;
  markers?: { at: number }[];
}) {
  const state = usePlayer();
  const drag = useRef(false);
  const [preview, setPreview] = useState<number | null>(null);
  const show = (value: number | null) => {
    setPreview(value);
    onPreview?.(value);
  };
  const buffered = state.episode?.id === episode.id ? state.buffered : 0;
  const percent = (v: number) => (duration ? clamp(v / duration) * 100 : 0) + "%";
  const now = preview ?? time;
  return (
    <div className={s.seekRow}>
      <span>{clock(now)}</span>
      <div className={s.seek} style={{ "--played": percent(now), "--buffered": percent(buffered) } as CSSProperties}>
        {markers.map(({ at }, i) => at > 0 && at < duration &&
          <i key={i} style={{ left: percent(at) }} />)}
        <input type="range" min="0" max={duration || 1} step="0.1" aria-label="播放进度" aria-valuetext={clock(now)}
          disabled={!duration || !episode.src} value={now}
          onPointerDown={(e) => { drag.current = true; e.currentTarget.setPointerCapture(e.pointerId); }}
          onChange={(e) => {
            const next = Number(e.target.value);
            if (drag.current) show(next);
            else player.seek(episode, next);
          }}
          onPointerUp={(e) => {
            if (drag.current) player.seek(episode, Number(e.currentTarget.value));
            drag.current = false;
            show(null);
          }}
          onLostPointerCapture={() => { drag.current = false; show(null); }}
        />
      </div>
      <span>{duration ? clock(duration) : "--:--"}</span>
    </div>
  );
}

export function MiniPodcast({ currentId, onReturn }: {
  currentId?: string | null; onReturn: (id: string) => void;
}) {
  const { episode, time, duration, rate, error } = usePlayer();
  useEffect(() => {
    const save = () => { if (document.hidden) player.save(); };
    window.addEventListener("pagehide", player.save);
    document.addEventListener("visibilitychange", save);
    return () => {
      window.removeEventListener("pagehide", player.save);
      document.removeEventListener("visibilitychange", save);
    };
  }, []);
  if (!episode || episode.id === currentId) return null;
  return (
    <aside className={s.mini} aria-label="迷你播放器">
      <div className={s.miniRow}>
        <button type="button" className={s.restore} aria-label="返回播客阅读" onClick={() => onReturn(episode.id)}>
          <Cover src={episode.cover} />
          <span>{error || episode.title}</span>
        </button>
        <Controls episode={episode} time={time} rate={rate} />
        <button type="button" className={s.close} aria-label="关闭播放器" onClick={player.close}>×</button>
      </div>
      <SeekBar episode={episode} time={time} duration={duration} />
    </aside>
  );
}
