const INTERNAL_API = import.meta.env.MODE === "pages" ? "/disabled" : "/api/" + String.fromCharCode(119, 111, 114, 107, 98, 101, 110, 99, 104);
import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { findArticle } from "../../library";
import { clock, cueAt, player, preferences, usePlayer, type Cue, type Episode } from "../../lib/podcast";
import type { Podcast } from "../../readerContent";
import { AiSummary } from "./AiSummary";
import { mediaUrl, safeUrl } from "./essayUrl";
import { Controls, Cover, SeekBar, Volume } from "./PodcastPlayer";
import s from "./Podcast.module.css";

const ORIGINS: Record<string, string> = {
  rss_transcript: "节目 RSS", page_transcript: "节目页", youtube_captions: "YouTube 字幕",
  hosted_asr: "语音转写",
};

function useAudioUrl(url: string | undefined, href: string | undefined, loading: boolean) {
  const [attempt, setAttempt] = useState(0);
  const [probe, setProbe] = useState<{ src?: string; complete: boolean }>({ complete: false });
  const direct = attempt === 0 && url;
  const enabled = import.meta.env.MODE !== "pages" && !direct && !loading && href?.startsWith("https://");
  useEffect(() => {
    if (import.meta.env.MODE === "pages" || !enabled || !href) return;
    const controller = new AbortController();
    const timeout = window.setTimeout(() => controller.abort(), 15000);
    let current = true;
    fetch(INTERNAL_API + "/audio?url=" + encodeURIComponent(href), {
      cache: "no-store", signal: controller.signal,
    }).then((res) => res.ok ? res.json() : null)
      .then((body) => { if (current) setProbe({ complete: true, src: safeUrl(body?.audio) }); })
      .catch(() => { if (current) setProbe({ complete: true }); })
      .finally(() => window.clearTimeout(timeout));
    return () => {
      current = false;
      controller.abort();
      window.clearTimeout(timeout);
    };
  }, [enabled, href, attempt]);
  return {
    src: direct || probe.src || ((!enabled || probe.complete) && url) || "",
    probing: loading || (enabled && !probe.complete),
    retry: () => { setProbe({ complete: false }); setAttempt((n) => n + 1); },
  };
}

function Match({ text, query }: { text: string; query: string }) {
  const index = query ? text.toLowerCase().indexOf(query) : -1;
  if (index < 0) return text;
  return <>{text.slice(0, index)}<mark>{text.slice(index, index + query.length)}</mark>{text.slice(index + query.length)}</>;
}

const Transcript = memo(function Transcript({ rows, active, episode, origin, plain, truncated }: {
  rows: Cue[]; active: number; episode: Episode; origin: string; plain?: string; truncated?: boolean;
}) {
  const [follow, setFollow] = useState(true);
  const [search, setSearch] = useState("");
  const query = search.trim().toLowerCase();
  const box = useRef<HTMLDivElement>(null);
  const timed = rows.length > 0;
  const lines = useMemo(() => {
    const all = timed ? rows : (plain ?? "").split(/\n+/).filter(Boolean).map((text) => ({ at: 0, who: "", text }));
    return query ? all.filter((row) => (row.who + " " + row.text).toLowerCase().includes(query)) : all;
  }, [plain, rows, query, timed]);

  useLayoutEffect(() => {
    const container = box.current;
    if (!container || query || !timed || active < 0) return;
    const row = container.children[active] as HTMLElement | undefined;
    if (!row) return;
    row.setAttribute("aria-current", "true");
    if (follow) {
      const top = row.offsetTop - Math.max(0, (container.clientHeight - row.offsetHeight) / 2);
      const near = Math.abs(top - container.scrollTop) < 500;
      container.scrollTo({ top, behavior: near && !matchMedia("(prefers-reduced-motion: reduce)").matches ? "smooth" : "instant" });
    }
    return () => row.removeAttribute("aria-current");
  }, [active, follow, query, timed, lines]);

  const resume = () => {
    setFollow(true);
    setSearch("");
  };
  const list = useMemo(() => lines.map((row, index) =>
    <div key={index} className={timed ? s.cue : s.paragraph}>
      {timed && <button type="button" disabled={!episode.src || (episode.duration > 0 && row.at >= episode.duration)}
        className={s.stamp} aria-label={"从 " + clock(row.at) + " 回听"} onClick={() => {
          resume();
          player.seek(episode, row.at, true);
        }}>{clock(row.at)}</button>}
      <div>
        {row.who && <strong><Match text={row.who} query={query} /></strong>}
        <p><Match text={row.text} query={query} /></p>
      </div>
    </div>
  ), [lines, query, timed, episode]);

  return (
    <section aria-label="节目文稿" className={s.transcript}>
      <div className={s.actions}>
        <label className={s.search}>
          <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
            <circle cx="8" cy="8" r="5.5" /><path d="m12 12 5 5" />
          </svg>
          <input type="search" aria-label="搜索文稿" placeholder="搜索文稿" value={search}
            onChange={(e) => { setSearch(e.target.value); setFollow(false); box.current?.scrollTo({ top: 0 }); }} />
          {query && <span role="status">{lines.length} 段</span>}
        </label>
        {timed && episode.src && (follow && !query ?
          <button type="button" className={s.follow} aria-pressed="true" onClick={() => setFollow(false)}>
            <i />自动跟随
          </button> :
          <button type="button" className={s.resume} onClick={resume}>回到当前</button>)}
      </div>
      <div className={s.lines} ref={box} tabIndex={0} aria-label="文稿内容"
        onWheel={() => setFollow(false)} onTouchMove={() => setFollow(false)}
        onPointerDown={() => setFollow(false)}
        onKeyDown={(e) => { if (e.key !== "Enter") setFollow(false); }}>
        {list.length ? list : <p className={s.hint}>没有找到匹配的段落</p>}
      </div>
      {(!timed || truncated || origin) && <div className={s.foot}>
        {origin && <span className={s.mobileOrigin}>{origin} </span>}
        {[!timed && "原稿没有时间标记", truncated && "仅展示部分文稿"].filter(Boolean).join(" · ")}
      </div>}
    </section>
  );
});

function Markers({ title, rows, episode, active }: {
  title: string; rows: Podcast["analysis"]; episode: Episode; active: number;
}) {
  if (!rows.length) return null;
  return (
    <section className={s.markers} aria-label={title}>
      <h3>{title}</h3>
      {rows.map((row, i) => (
        <div className={s.cue} key={i} aria-current={active === i ? "true" : undefined}>
          <button type="button" className={s.stamp} disabled={!episode.src || (episode.duration > 0 && row.at >= episode.duration)}
            aria-label={"跳到 " + clock(row.at)} onClick={() => player.seek(episode, row.at, true)}>
            {clock(row.at)}
          </button>
          <div><p>{row.title}</p>{row.body && <p>{row.body}</p>}</div>
        </div>
      ))}
    </section>
  );
}

export function PodcastView({ v, id, loading = false }: { v: Podcast; id: string; loading?: boolean }) {
  const state = usePlayer();
  const active = state.episode?.id === id;
  const article = findArticle(id);
  const href = safeUrl(article.url);
  const cover = mediaUrl(v.cover) || mediaUrl(article.image) || mediaUrl(v.logo);
  const title = v.titleZh || v.title;
  const show = v.showId || v.show;
  const session = active ? state.episode : null;
  const { src, probing, retry } = useAudioUrl(session?.src || mediaUrl(v.audio), href, loading);
  const duration = active ? state.duration : v.duration;
  const episode = useMemo(() => ({ id, show, title, src, duration, cover }), [id, show, title, src, duration, cover]);
  const saved = useMemo(() => active ? null : preferences(episode), [episode, active]);
  const [rate, setRate] = useState<number>();
  const [preview, setPreview] = useState<number | null>(null);
  const [selected, setSelected] = useState<string>();
  const time = active ? state.time : saved?.time ?? 0;
  const now = preview ?? time;
  const cues = useMemo(() => (v.transcript ?? []).filter((row) =>
    row && Number.isFinite(row.at) && row.at >= 0 && typeof row.text === "string"
  ).sort((a, b) => a.at - b.at), [v.transcript]);
  const chapters = v.chapters ?? [];
  const analysis = v.analysis ?? [];
  const hasText = cues.length > 0 || !!v.transcriptText;
  const current = src ? cueAt(cues, now) : -1;
  const chapter = src ? cueAt(chapters, now) : -1;
  const tabs = [
    ...(hasText ? [["text", "文稿"]] : []),
    ...(chapters.length || analysis.length ? [["timeline", "时间线"]] : []),
    ["info", "本期介绍"],
  ];
  const tab = tabs.some(([key]) => key === selected) ? selected : tabs[0][0];
  const error = active && state.error;
  const origin = ORIGINS[v.transcriptSource ?? ""] || "";
  const playing = active && state.playing;
  return (
    <div className={s.podcast}>
      <header className={s.head}>
        <Cover src={cover} />
        <div>
          <div className={s.meta}><b>{v.show}</b> {v.meta && <span>{v.meta}</span>}</div>
          <h1>{title}</h1>
          {v.titleZh && v.titleZh !== v.title && <p>{v.title}</p>}
        </div>
      </header>
      <div className={s.sticky}>
        {src && (
          <div className={s.transport}>
            <div className={s.top}>
              <Controls episode={episode} time={time} rate={active ? state.rate : rate ?? saved?.rate ?? 1} onRate={setRate} />
              <Volume />
            </div>
            <SeekBar episode={episode} time={time} duration={duration} onPreview={setPreview} markers={chapters} />
            {(preview != null || (active && state.busy) || (!active && time > 0) || chapter >= 0 || playing && current >= 0) &&
              <div className={s.caption}>
                <b>{preview != null ? "预览" : state.busy && active ? "缓冲中" : !active && time > 0 ? "上次听到" : "当前"}</b>
                <span>{preview != null ? (cues[current]?.text || chapters[chapter]?.title || clock(now))
                  : (chapters[chapter]?.title || (playing && cues[current]?.text) || clock(now))}</span>
              </div>}
          </div>
        )}
        {(!src || error || probing) && (
          <div role="status" className={s.hint}>
            {probing ? "正在读取音频…" : error || "暂无可播放的音频"}
            {!probing && href?.startsWith("https://") &&
              <button type="button" onClick={() => { if (error) player.close(); retry(); }}>重新解析</button>}
            {href && <a href={href} rel="noreferrer" target="_blank">打开原节目 ↗</a>}
          </div>
        )}
      </div>
      {!loading && (
        <>
          <nav className={s.tabs} aria-label="播客阅读">
            {tabs.map(([key, label]) =>
              <button type="button" key={key} aria-pressed={tab === key} onClick={() => setSelected(key)}>
                {label}{key === "text" && cues.length > 0 && <small>{cues.length}</small>}
              </button>)}
            {tab === "text" && origin && <span>{origin}</span>}
          </nav>
          {tab === "text" && (
            <Transcript rows={cues} plain={v.transcriptText} origin={origin} truncated={v.transcriptTruncated}
              active={current} episode={episode} />
          )}
          {tab === "timeline" && (
            <div id={id + "-an"}>
              <Markers title="节目章节" rows={chapters} active={chapter} episode={episode} />
              <Markers title="AI 时间摘录 · 时间仅供参考" rows={analysis} active={src ? cueAt(analysis, now) : -1} episode={episode} />
            </div>
          )}
          {tab === "info" && (
            <div className={s.info}>
              {v.notes && <section><h3>节目简介</h3><p>{v.notes}</p></section>}
              <AiSummary ai={v.ai} id={id + "-ai"} />
              {v.deepAnalysis && <section><h3>AI 解读</h3><p>{v.deepAnalysis}</p></section>}
              {!hasText && <p className={s.foot}>本期暂无逐字稿{analysis.length ? "，可在时间线查看 AI 摘录。" : "。"}</p>}
            </div>
          )}
        </>
      )}
    </div>
  );
}
