const INTERNAL_API = import.meta.env.MODE === "pages" ? "/disabled" : "/api/" + String.fromCharCode(119, 111, 114, 107, 98, 101, 110, 99, 104);
import { Suspense, lazy, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { CATS, DEFAULT_PLATFORM, type Article, type CatId } from "../articles";
import { CHANNELS } from "../channels";
import { INSIGHTS_PAGES, type InsightsPage } from "../content";
import { createInteractive } from "../lib/interactive";
import { findArticle, refreshViews, registerArticles, registerViews } from "../library";
import { apiPost } from "../lib/api";

import {
  completeFeeds,
  loadSnapshot,
  toArticles,
  toChannels,
  toGroups,
  toIntros,
  type Snapshot,
} from "../data/snapshot";
import { CHANNEL_INTROS, SOURCE_GROUPS } from "../sources";
import { ArticleList } from "./ArticleList";
import { Backdrop } from "./Backdrop";
import { BoardPlaceholder } from "./BoardPlaceholder";
import { DailyBoard } from "./DailyBoard";
import { useResearchView as useHostedResearchView } from "../lib/researchView";
import { Sidebar } from "./Sidebar";
import { MiniPodcast } from "./reader/PodcastPlayer";
import { Tip } from "./Tip";
import s from "./DiscoveryOneApp.module.css";

// first paint is the daily board; the reader (and its math renderer) and the
// secondary boards load on demand so their code stays off the critical path
const useResearchView: typeof useHostedResearchView = import.meta.env.MODE === "pages"
  ? () => ({ view: "closed", navigate: () => {}, overlay: false })
  : useHostedResearchView;
const Reader = lazy(() => import("./Reader").then((m) => ({ default: m.Reader })));
const InsightsBoard = lazy(() => import("./InsightsBoard").then((m) => ({ default: m.InsightsBoard })));
const ResearchPanel = import.meta.env.MODE === "pages" ? () => null : lazy(() => import("./ResearchPanel").then((m) => ({ default: m.ResearchPanel })));
const PushBoard = import.meta.env.MODE === "pages" ? () => null : lazy(() => import("./PushBoard").then((m) => ({ default: m.PushBoard })));
const SettingsBoard = import.meta.env.MODE === "pages" ? () => null : lazy(() => import("./SettingsBoard").then((m) => ({ default: m.SettingsBoard })));
const SourcesBoard = import.meta.env.MODE === "pages" ? () => null : lazy(() => import("./SourcesBoard").then((m) => ({ default: m.SourcesBoard })));

/** The app: the sidebar on the left; 日报, 平台聚合 and 频道 are its live boards */

export function DiscoveryOneApp() {
  const { view, navigate, overlay } = useResearchView();
  const [dailyId, setDailyId] = useState<string | null>(null);
  const root = useRef<HTMLDivElement>(null);
  const navigation = useRef<ReturnType<typeof createInteractive> | null>(null);
  // nothing is open until a real story is clicked: the reading column stays blank
  const [sel, setSel] = useState("");
  const [compact, setCompact] = useState(() => matchMedia("(max-width: 760px)").matches);
  const [reading, setReading] = useState(false);
  const [mcpRequested, setMcpRequested] = useState(false);
  const [board, setBoard] = useState("daily");
  const [insightsPage, setInsightsPage] = useState<InsightsPage>("models");
  const [channelId, setChannelId] = useState<string>(CHANNELS[0].id);
  const [platformId, setPlatformId] = useState<CatId>(DEFAULT_PLATFORM);
  // what the 订阅 board switches on lives here: the boards and the sidebar's folds all read it
  const [groups, setGroups] = useState(SOURCE_GROUPS);
  const [intros, setIntros] = useState(CHANNEL_INTROS);

  // the live snapshot, when the page is served (or built) with one
  const [data, setData] = useState<Snapshot | null>(null);
  const dataRef = useRef<Snapshot | null>(null);
  // dev serves the collection database over /api/pipeline/live; when present
  // the sidebar's pipeline card follows a running job without a rebuild
  const [live, setLive] = useState<{
    signals: number;
    signals_today: number;
    sources: number;
    last_write: string | null;
    running: boolean;
  } | null>(null);
  const arts = useMemo<Article[] | null>(() => {
    if (!data) return null;
    const blocked = new Set(groups.flatMap(g => g.items.filter(x => !x.on).flatMap(x => [x.id,x.name])));
    return toArticles({...data, articles:data.articles.filter(a => !blocked.has(a.source_id ?? "") && !blocked.has(a.source))});
  }, [data,groups]);
  const chans = useMemo(() => (data ? toChannels(data) : CHANNELS), [data]);

  useEffect(() => {
    if (import.meta.env.MODE === "pages") return;
    let alive = true;
    const tick = async () => {
      try {
        const res = await fetch(INTERNAL_API + "/pipeline/live", { cache: "no-store" });
        if (!res.ok) return;
        const payload = await res.json();
        if (alive && payload && payload.live) setLive(payload);
      } catch {
        // static deployments have no API: keep the snapshot figures
      }
    };
    void tick();
    const timer = setInterval(tick, 15000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);

  // The collector runs independently of this tab. Keep the subscribed channel,
  // source switches and current reader in place when a newer snapshot arrives.
  useEffect(() => {
    let alive = true;
    let busy = false;
    let checked = 0;
    let retry = 0;
    const install = (snap: Snapshot) => {
      const initial = !dataRef.current;
      registerArticles(toArticles(snap));
      if (initial) registerViews(snap.articles);
      else refreshViews(snap.articles);
      dataRef.current = snap;
      setData(snap);
      if (initial) {
        setGroups(toGroups(snap));
        setIntros(toIntros(snap));
        if (snap.channels[0]) setChannelId(snap.channels[0].id);
      } else {
        setGroups((old) => {
          const switches = new Map(old.flatMap(g => g.items.map(x => [x.id, x.on] as const)));
          return toGroups(snap).map(g => ({
            ...g, items: g.items.map(x => ({ ...x, on: switches.get(x.id) ?? x.on })),
          }));
        });
        setIntros((old) => toIntros(snap).map((c) => ({
          ...c, on: old.find((row) => row.id === c.id)?.on ?? c.on,
        })));
      }
    };
    const refresh = async () => {
      if (busy || document.hidden || Date.now() - checked < 5_000) return;
      busy = true;
      window.clearTimeout(retry);
      checked = Date.now();
      try {
        const snap = await loadSnapshot();
        if (!alive) return;
        if (!snap) {
          // A brief service restart can affect the index before any platform
          // feed is fetched. Keep the active archive and retry as for a failed feed.
          retry = window.setTimeout(refresh, 20_000);
          return;
        }
        const prev = dataRef.current;
        if (prev && (Date.parse(snap.generated_at) < Date.parse(prev.generated_at) ||
            (!prev.partial && snap.generated_at === prev.generated_at) ||
            (!snap.articles.length && prev.articles.length))) return;
        if (!prev && snap.partial) install(snap);
        const full = await completeFeeds(snap, (partial) => {
          const current = dataRef.current;
          if (alive && current?.partial && partial.articles.length > current.articles.length) install(partial);
        });
        if (alive && full) install(full);
        if (alive && !full) retry = window.setTimeout(refresh, 20_000);
      } finally {
        busy = false;
      }
    };
    void refresh();
    const timer = window.setInterval(refresh, 120_000);
    window.addEventListener("focus", refresh);
    document.addEventListener("visibilitychange", refresh);
    window.addEventListener("discovery-one-channel", refresh);
    window.addEventListener("discovery-one-nav", refresh);
    return () => {
      alive = false;
      window.clearTimeout(retry);
      window.clearInterval(timer);
      window.removeEventListener("focus", refresh);
      document.removeEventListener("visibilitychange", refresh);
      window.removeEventListener("discovery-one-channel", refresh);
      window.removeEventListener("discovery-one-nav", refresh);
    };
  }, []);

  const [saveError, setSaveError] = useState("");
  const [saving, setSaving] = useState(false);
  async function save(path: string, values: object, update: () => void) {
    if (saving) return;
    setSaving(true);
    try {
      await apiPost(path, values);
      update();
      setSaveError("");
    } catch {
      setSaveError("订阅未保存，请重试。");
    } finally {
      setSaving(false);
    }
  }

  const toggleSource = (cat: CatId, id: string) => {
    const item = groups.flatMap((g) => g.items).find((x) => x.id === id);
    const next = !item?.on;
    void save(`/api/sources/${encodeURIComponent(id)}/toggle`, { enabled: next }, () =>
      setGroups(gs => gs.map(g => g.cat === cat
        ? { ...g, items: g.items.map(x => x.id === id ? { ...x, on: next } : x) } : g)));
  };
  const toggleGroup = (cat: CatId) => {
    const on = !groups.find(g => g.cat === cat)?.items.every(x => x.on);
    void save("/api/sources/bulk", { enabled: on, platform: cat }, () =>
      setGroups(gs => gs.map(g => g.cat === cat
        ? { ...g, items: g.items.map(x => ({ ...x, on })) } : g)));
  };
  const subscribe = (id: string) => {
    const next = !intros.find(c => c.id === id)?.on;
    void save(`/api/channels/${encodeURIComponent(id)}/subscribe`, { enabled: next }, () =>
      setIntros(cs => cs.map(c => c.id === id ? { ...c, on: next } : c)));
  };

  // only subscribed channels exist for 频道; 平台聚合 always keeps all eight platforms, subscribed or not
  const currentId = board === "daily" ? dailyId
    : (board === "ch" || board === "ov") && (!compact || reading) ? sel : "";
  const current = currentId ? findArticle(currentId) : undefined;
  const archive = useMemo(() => {
    const articles = arts ?? [];
    return current && !articles.some(a => a.id === current.id) ? [current, ...articles] : articles;
  }, [current, arts]);
  const subChannels = chans.filter((c) => intros.some((i) => i.id === c.id && i.on));
  const chEff = subChannels.some((c) => c.id === channelId) ? channelId : (subChannels[0]?.id ?? "");
  const platEff = CATS.some((c) => c.id === platformId) ? platformId : DEFAULT_PLATFORM;

  useLayoutEffect(() => {
    if (!root.current) return;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const media = matchMedia("(max-width: 760px)");
    const e = createInteractive(root.current, { reduced, collapsed: media.matches });
    navigation.current = e;
    const resize = () => {
      setCompact(media.matches);
      if (media.matches) window.dispatchEvent(new Event("discovery-one-collapse"));
    };
    resize();
    media.addEventListener("change", resize);
    return () => {
      media.removeEventListener("change", resize);
      navigation.current = null;
      e.dispose();
    };
  }, []);

  useLayoutEffect(() => {
    navigation.current?.setResearchPage(view === "page");
    if (compact && view === "page") window.dispatchEvent(new Event("discovery-one-collapse"));
  }, [view, compact]);

  // the sidebar's rows pick the board; the reader follows to that board's first story
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ id: string }>).detail;
      if (!d?.id) return;
      setMcpRequested(false);
      setBoard(d.id);
      if (compact && d.id !== "ch") window.dispatchEvent(new Event("discovery-one-collapse"));
      setReading(false);
      if (d.id === "ov") {
        setPlatformId(DEFAULT_PLATFORM);
        // Let the filtered, sorted list select its first visible story (also on late loads).
        setSel("");
      } else if (d.id === "ch") {
        setChannelId(chans[0]?.id ?? CHANNELS[0].id);
        setSel("");
      }
    };
    addEventListener("discovery-one-nav", on);
    return () => removeEventListener("discovery-one-nav", on);
  }, [chans, compact]);

  // a channel picked in the sidebar opens 频道 on that channel
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ id: string }>).detail;
      const c = chans.find((x) => x.id === d?.id);
      if (!c) return;
      setBoard("ch");
      if (compact) window.dispatchEvent(new Event("discovery-one-collapse"));
      setReading(false);
      setChannelId(c.id);
      setSel("");
    };
    addEventListener("discovery-one-channel", on);
    return () => removeEventListener("discovery-one-channel", on);
  }, [chans, compact]);

  // a page picked under 数据看板 opens the board on that page
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ key: InsightsPage }>).detail;
      if (!d?.key) return;
      setInsightsPage(d.key);
      setBoard("insights");
      if (compact) window.dispatchEvent(new Event("discovery-one-collapse"));
    };
    addEventListener("discovery-one-insights", on);
    return () => removeEventListener("discovery-one-insights", on);
  }, [compact]);

  const podcastOpen = current?.cat === "podcast" && (board === "ov" || board === "ch") && view !== "page";
  useLayoutEffect(() => {
    if (!podcastOpen) return;
    const medium = matchMedia("(min-width: 761px) and (max-width: 1120px)");
    const fit = () => {
      if (medium.matches) window.dispatchEvent(new Event("discovery-one-collapse"));
    };
    fit();
    medium.addEventListener("change", fit);
    return () => medium.removeEventListener("change", fit);
  }, [podcastOpen]);

  // a platform picked under 平台聚合 opens that board on that platform
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ id: CatId }>).detail;
      if (!d?.id) return;
      setBoard("ov");
      setReading(false);
      setPlatformId(d.id);
      setSel("");
    };
    addEventListener("discovery-one-platform", on);
    return () => removeEventListener("discovery-one-platform", on);
  }, []);

  return (
    <div className={s.app} ref={root} data-ins-page={insightsPage}
      data-board={view === "page" ? "ai" : board}
      data-podcast={podcastOpen || undefined}
      data-docked={(view === "copilot" && !overlay) || undefined}>
      <Backdrop />
      <div className={s.workspace} inert={overlay}>
        <Sidebar
          channels={subChannels}
          pipeline={
            data
              ? {
                  signals: live?.signals ?? data.counts.signals,
                  sources: live?.sources ?? data.counts.sources,
                  channels: data.counts.channels,
                  generatedAt: data.generated_at,
                  today: live?.signals_today,
                  running: live?.running,
                  lastWrite: live?.last_write ?? null,
                }
              : null
          }
        />
        {view === "page" && (
          <button className={s.dismissAI} type="button" aria-label="关闭导航菜单"
            onClick={() => window.dispatchEvent(new Event("discovery-one-collapse"))} />
        )}
        <div className={s.boards} hidden={view === "page"}>
          {compact && board === "insights" && (
            <>
              <nav className={s.boardMenu} aria-label="数据看板页面">
                <button type="button" aria-label="打开导航菜单"
                  onClick={() => window.dispatchEvent(new Event("discovery-one-expand"))}>
                  <svg viewBox="0 0 20 20" width="18" height="18" stroke="currentColor" strokeWidth="1.6" aria-hidden>
                    <path d="M2 4h16M2 10h16M2 16h16" />
                  </svg>
                </button>
                {INSIGHTS_PAGES.map(({ key, label }) => (
                  <button key={key} type="button" aria-current={insightsPage === key ? "page" : undefined}
                    onClick={() => navigation.current?.selectInsight(key)}>{label}</button>
                ))}
              </nav>
              <button className={s.dismissMenu} type="button" aria-label="关闭导航菜单"
                onClick={() => window.dispatchEvent(new Event("discovery-one-collapse"))} />
            </>
          )}
          {saveError && <span role="alert">{saveError}</span>}
          <Suspense fallback={null}>
            {!data ? (
              <main role="status" style={{margin:"auto",color:"var(--ink)"}}>
                正在同步工作台内容… <button onClick={() => location.reload()}>重新加载</button>
              </main>
            ) : board === "daily" ? (
              <DailyBoard onRead={setDailyId} daily={data?.daily ?? null} stocks={data?.stocks} />
            ) : import.meta.env.MODE !== "pages" && board === "src" ? (
              <SourcesBoard
                groups={groups}
                intros={intros}
                onToggle={toggleSource}
                onToggleGroup={toggleGroup}
                onSubscribe={subscribe}
                saving={saving}
                onApply={plan => void save("/api/subscriptions/apply", plan, () => {
                  setGroups(old => old.map(g => ({...g, items:g.items.map(x => ({...x, on:plan.sources.includes(x.id)}))})));
                  setIntros(old => old.map(c => ({...c,on:plan.channels.includes(c.id)})));
                })}
              />
            ) : board === "push" ? (
              <PushBoard snap={data} focusMcp={mcpRequested && view === "closed"} onMcpFocus={() => setMcpRequested(false)} />
            ) : board === "insights" ? (
              <InsightsBoard page={insightsPage} />
            ) : board === "settings" ? (
              <SettingsBoard />
            ) : board === "ov" || board === "ch" ? (
              <>
                <ArticleList
                  key={board}
                  channels={board === "ch" ? subChannels : undefined}
                  channelId={board === "ch" ? chEff : undefined}
                  cats={board === "ov" ? CATS : undefined}
                  platform={board === "ov" ? platEff : undefined}
                  onPlatformChange={setPlatformId}
                  articles={arts ?? undefined}
                  selected={sel}
                  onOpen={(id, picked) => {
                    setSel(id);
                    setReading(!!picked);
                  }}
                />
                {compact && !reading ? null : sel ? (
                  <Suspense fallback={<div className={s.emptyReader} role="region" aria-label="阅读视图加载中" />}>
                    <Reader
                      id={sel}
                      back={compact ? { label: "返回列表", onClick: () => setReading(false) } : undefined}
                    />
                  </Suspense>
                ) : (
                  <div className={s.emptyReader} role="region" aria-label="阅读视图（尚未选择条目）" />
                )}
              </>
            ) : (
              <BoardPlaceholder id={board} />
            )}
          </Suspense>
        </div>
        <Tip />
      </div>
      <MiniPodcast currentId={view === "page" || overlay ? null : currentId}
        onReturn={(id) => {
          if (overlay) navigate("closed");
          const channel = subChannels.find((c) => c.items.includes(id));
          const a = findArticle(id);
          if (channel && (a.channelOnly || a.dedicated?.length)) {
            navigation.current?.selectBoard("ch");
            setChannelId(channel.id);
          } else {
            navigation.current?.selectBoard("ov");
            setPlatformId("podcast");
          }
          setSel(id);
          setReading(true);
        }} />
      {import.meta.env.MODE !== "pages" && data && <ResearchPanel view={view} navigate={navigate} articles={archive} demo={false}
        onMcp={() => {
          if (view === "copilot") navigate("closed");
          navigation.current?.selectBoard("push");
          setMcpRequested(true);
        }}
        current={current && { signal_id: current.id, title: current.title }} />}
    </div>
  );
}
