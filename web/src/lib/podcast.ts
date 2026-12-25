import { useSyncExternalStore } from "react";
import { accountKey } from "./account";
import { clamp } from "./math";

export type Cue = { at: number; end?: number; who: string; text: string };
export type Episode = { id: string; show: string; title: string; src: string; duration: number; cover?: string };
export const RATES = [0.75, 1, 1.25, 1.5, 1.75, 2];

export function clock(time: number) {
  const n = Math.floor(Number.isFinite(time) ? Math.max(0, time) : 0);
  const parts = [Math.floor(n / 60) % 60, n % 60];
  if (n >= 3600) parts.unshift(Math.floor(n / 3600));
  return parts.map((v) => String(v).padStart(2, "0")).join(":");
}

/** Latest started cue wins. Explicit ends leave real silence between sentences. */
export function cueAt(rows: { at: number; end?: number }[], time: number) {
  let lo = 0;
  let hi = rows.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (rows[mid].at <= time) lo = mid + 1;
    else hi = mid;
  }
  const end = rows[lo - 1]?.end;
  return end != null && time >= end ? -1 : lo - 1;
}

function read(key: string) {
  try {
    const value = Number(localStorage.getItem(accountKey("podcast:" + key)));
    return Number.isFinite(value) && value > 0 ? value : 0;
  } catch {
    return 0;
  }
}

function write(key: string, value: number) {
  try {
    const name = accountKey("podcast:" + key);
    if (value > 0) localStorage.setItem(name, String(value));
    else localStorage.removeItem(name);
  } catch {
    // Storage may be unavailable in a private tab. Playback still works.
  }
}

export function preferences(episode: Pick<Episode, "id" | "show" | "duration">) {
  const rate = read("rate:" + episode.show);
  const time = read("time:" + episode.id);
  return { rate: RATES.includes(rate) ? rate : 1, time: episode.duration > 0 && time >= episode.duration ? 0 : time };
}

type State = {
  episode: Episode | null;
  time: number;
  duration: number;
  buffered: number;
  playing: boolean;
  busy: boolean;
  error: string;
  rate: number;
  volume: number;
  muted: boolean;
};
const initial: State = {
  episode: null, time: 0, duration: 0, buffered: 0, playing: false, busy: false, error: "",
  rate: 1, volume: 1, muted: false,
};

/** A single media session lives outside the reader. Navigation only swaps controls. */
export class PodcastPlayer {
  private audio?: HTMLAudioElement;
  private lastSaved = 0;
  private pending?: number;
  private state = initial;
  private listeners = new Set<() => void>();

  snapshot = () => this.state;
  subscribe = (fn: () => void) => {
    this.listeners.add(fn);
    return () => { this.listeners.delete(fn); };
  };

  private update(changes: Partial<State>) {
    this.state = { ...this.state, ...changes };
    this.listeners.forEach((fn) => fn());
  }

  save = () => {
    const { episode, time } = this.state;
    if (!episode) return;
    this.lastSaved = this.audio?.ended ? 0 : (this.pending ?? this.audio?.currentTime ?? time);
    write("time:" + episode.id, this.lastSaved);
  };

  close = () => {
    const old = this.audio;
    if (!old) return;
    this.save();
    this.audio = undefined;
    this.pending = undefined;
    old.pause();
    old.removeAttribute("src");
    old.load();
    this.update({ ...initial, volume: this.state.volume, muted: this.state.muted });
  };

  private connect(episode: Episode) {
    if (this.audio && this.state.episode?.id === episode.id && !this.state.error) return this.audio;
    this.close();
    const el = new Audio();
    this.audio = el;
    const { rate, time } = preferences(episode);
    this.lastSaved = this.pending = time;
    this.update({ episode, rate, time, duration: episode.duration });
    el.preload = "metadata";
    el.volume = this.state.volume;
    el.muted = this.state.muted;
    el.defaultPlaybackRate = el.playbackRate = rate;
    const on = (name: string, fn: () => void) =>
      el.addEventListener(name, () => { if (this.audio === el) fn(); });
    const duration = () => {
      if (Number.isFinite(el.duration) && el.duration > 0) this.update({ duration: el.duration });
    };
    on("durationchange", duration);
    on("loadedmetadata", () => {
      duration();
      el.playbackRate = this.state.rate;
      const start = this.pending ?? 0;
      this.pending = undefined;
      if (start) el.currentTime = this.state.duration && start >= this.state.duration ? 0 : start;
      this.update({ time: el.currentTime });
    });
    on("timeupdate", () => {
      if (this.pending != null) return;
      this.update({ time: el.currentTime });
      if (Math.abs(el.currentTime - this.lastSaved) >= 10) this.save();
    });
    on("progress", () => {
      for (let i = 0; i < el.buffered.length; i++) {
        if (el.buffered.start(i) <= el.currentTime && el.currentTime <= el.buffered.end(i)) {
          this.update({ buffered: el.buffered.end(i) });
          break;
        }
      }
    });
    on("play", () => this.update({ playing: true, error: "" }));
    on("playing", () => this.update({ playing: true, busy: false }));
    on("waiting", () => this.update({ busy: !el.paused }));
    on("pause", () => {
      this.update({ playing: false, busy: false });
      this.save();
    });
    on("ended", () => {
      this.update({ playing: false, busy: false, time: 0 });
      write("time:" + episode.id, 0);
    });
    on("error", () => this.update({ error: "音频无法加载", playing: false, busy: false }));
    el.src = episode.src;
    return el;
  }

  private play(el: HTMLAudioElement) {
    this.update({ busy: true });
    void el.play().catch((err) => {
      if (el !== this.audio || err?.name === "AbortError" || this.state.error) return;
      this.update({ playing: false, busy: false, error: "播放失败，请重试" });
    });
  }

  toggle(episode: Episode) {
    const el = this.connect(episode);
    if (el.paused) this.play(el);
    else el.pause();
  }

  seek(episode: Episode, target: number, play = false) {
    const el = this.connect(episode);
    const time = clamp(target, 0, this.state.duration || Infinity);
    if (el.readyState < 1) this.pending = time;
    else el.currentTime = time;
    this.update({ time });
    this.save();
    if (play && el.paused) this.play(el);
  }

  setRate(show: string, rate: number) {
    if (!RATES.includes(rate)) return;
    write("rate:" + show, rate);
    if (this.audio && this.state.episode?.show === show) {
      this.audio.playbackRate = rate;
      this.update({ rate });
    }
  }

  volume(volume: number, muted = false) {
    if (this.audio) {
      this.audio.volume = volume;
      this.audio.muted = muted;
    }
    this.update({ volume, muted });
  }
}

export const player = new PodcastPlayer();
export const usePlayer = () => useSyncExternalStore(player.subscribe, player.snapshot);
