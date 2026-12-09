import { useEffect, useMemo, useRef, useState } from "react";
import { CATS, type Article, type CatId } from "../articles";
import { CHANNELS } from "../channels";
import type { LiveBrief } from "../daily";
import { createInteractive } from "../lib/interactive";
import { registerArticles, registerViews } from "../library";
import { apiPost } from "../lib/api";
import {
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
import { InsightsBoard } from "./InsightsBoard";
import { PushBoard } from "./PushBoard";
import { SettingsBoard } from "./SettingsBoard";
import { Reader } from "./Reader";
import { Sidebar } from "./Sidebar";
import { SourcesBoard } from "./SourcesBoard";
import { Tip } from "./Tip";
import s from "./DiscoveryOneApp.module.css";

/** The app: the sidebar on the left; 日报, 平台聚合 and 频道 are its live boards */
export function DiscoveryOneApp() {
  const root = useRef<HTMLDivElement>(null);
  // nothing is open until a real story is clicked: the reading column stays blank
  const [sel, setSel] = useState("");
  const [board, setBoard] = useState("daily");
  const [channelId, setChannelId] = useState<string>(CHANNELS[0].id);
  const [platformId, setPlatformId] = useState<CatId>("article");
  // what the 订阅 board switches on lives here: the boards and the sidebar's folds all read it
  const [groups, setGroups] = useState(SOURCE_GROUPS);
  const [intros, setIntros] = useState(CHANNEL_INTROS);

  // the live snapshot, when the page is served (or built) with one
  const [data, setData] = useState<Snapshot | null>(null);
  // dev serves the collection database over /api/pipeline/live; when present
  // the sidebar's pipeline card follows a running job without a rebuild
  const [live, setLive] = useState<{
    signals: number;
    signals_today: number;
    sources: number;
    last_write: string | null;
    running: boolean;
  } | null>(null);
  // dev's daily job writes its brief to MySQL after the image is built; this copy keeps the
  // 日报 board on the newest run without waiting for a new snapshot
  const [liveBrief, setLiveBrief] = useState<LiveBrief | null>(null);
  const arts = useMemo<Article[] | null>(() => (data ? toArticles(data) : null), [data]);
  const chans = useMemo(() => (data ? toChannels(data) : CHANNELS), [data]);

  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const res = await fetch("/api/pipeline/live", { cache: "no-store" });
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

  useEffect(() => {
    let alive = true;
    const tick = async () => {
      try {
        const res = await fetch("/api/daily/latest", { cache: "no-store" });
        if (!res.ok) return;
        const payload = await res.json();
        if (alive && payload && payload.live && payload.date) setLiveBrief(payload);
      } catch {
        // static deployments have no API: the snapshot's brief stays
      }
    };
    void tick();
    const timer = setInterval(tick, 60000);
    return () => {
      alive = false;
      clearInterval(timer);
    };
  }, []);

  useEffect(() => {
    let alive = true;
    void loadSnapshot().then((snap) => {
      if (!alive || !snap) return;
      const items = toArticles(snap);
      registerArticles(items);
      registerViews(snap.articles);
      setData(snap);
      setGroups(toGroups(snap));
      setIntros(toIntros(snap));
      if (snap.channels[0]) setChannelId(snap.channels[0].id);
    });
    return () => {
      alive = false;
    };
  }, []);

  const toggleSource = (cat: CatId, id: string) => {
    const item = groups.flatMap((g) => g.items).find((x) => x.id === id);
    const next = !item?.on;
    setGroups((gs) =>
      gs.map((g) =>
        g.cat === cat ? { ...g, items: g.items.map((x) => (x.id === id ? { ...x, on: next } : x)) } : g,
      ),
    );
    // when the page is served with the API, the switch is persisted server-side;
    // a static build has no /api and keeps the local state
    void apiPost(`/api/sources/${encodeURIComponent(id)}/toggle`, { enabled: next }).catch(() => {});
  };
  const toggleGroup = (cat: CatId) => {
    const group = groups.find((g) => g.cat === cat);
    const on = !group?.items.every((x) => x.on);
    setGroups((gs) =>
      gs.map((g) =>
        g.cat === cat ? { ...g, items: g.items.map((x) => ({ ...x, on })) } : g,
      ),
    );
    void apiPost("/api/sources/bulk", { enabled: on, platform: cat }).catch(() => {});
  };
  const subscribe = (id: string) => {
    const intro = intros.find((c) => c.id === id);
    const next = !intro?.on;
    setIntros((cs) => cs.map((c) => (c.id === id ? { ...c, on: next } : c)));
    void apiPost(`/api/channels/${encodeURIComponent(id)}/subscribe`, { enabled: next }).catch(() => {});
  };

  // only subscribed channels exist for 频道; 平台聚合 always keeps all eight platforms, subscribed or not
  const subChannels = chans.filter((c) => intros.some((i) => i.id === c.id && i.on));
  const chEff = subChannels.some((c) => c.id === channelId) ? channelId : (subChannels[0]?.id ?? "");
  const platEff = CATS.some((c) => c.id === platformId) ? platformId : CATS[0].id;

  useEffect(() => {
    if (!root.current) return;
    const reduced = matchMedia("(prefers-reduced-motion: reduce)").matches;
    const e = createInteractive(root.current, { reduced });
    return () => e.dispose();
  }, []);

  // the sidebar's rows pick the board; the reader follows to that board's first story
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ id: string }>).detail;
      if (!d?.id) return;
      setBoard(d.id);
      if (d.id === "ov" || d.id === "ch") {
        // opening a board lands on its first real story
        const first =
          d.id === "ch"
            ? arts?.find((a) => chans[0]?.items.includes(a.id))
            : arts?.find((a) => a.cat === platformId);
        setSel(d.id === "ch" ? (chans[0] ? (first?.id ?? "") : "") : (first?.id ?? ""));
      }
      if (d.id === "ch") setChannelId(chans[0]?.id ?? CHANNELS[0].id);
    };
    addEventListener("discovery-one-nav", on);
    return () => removeEventListener("discovery-one-nav", on);
  }, [arts, chans]);

  // a channel picked in the sidebar opens 频道 on that channel
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ id: string }>).detail;
      const c = chans.find((x) => x.id === d?.id);
      if (!c) return;
      setBoard("ch");
      setChannelId(c.id);
      setSel(arts?.find((a) => c.items.includes(a.id))?.id ?? "");
    };
    addEventListener("discovery-one-channel", on);
    return () => removeEventListener("discovery-one-channel", on);
  }, [arts, chans]);

  // a platform picked under 平台聚合 opens that board on that platform
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ id: CatId }>).detail;
      if (!d?.id) return;
      setBoard("ov");
      setPlatformId(d.id);
      setSel(arts?.find((a) => a.cat === d.id)?.id ?? "");
    };
    addEventListener("discovery-one-platform", on);
    return () => removeEventListener("discovery-one-platform", on);
  }, [arts]);

  return (
    <div className={s.app} ref={root}>
      <Backdrop />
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
      {board === "daily" ? (
        <DailyBoard daily={data?.daily ?? null} brief={liveBrief} />
      ) : board === "src" ? (
        <SourcesBoard
          groups={groups}
          intros={intros}
          onToggle={toggleSource}
          onToggleGroup={toggleGroup}
          onSubscribe={subscribe}
        />
      ) : board === "push" ? (
        <PushBoard snap={data} />
      ) : board === "insights" ? (
        <InsightsBoard />
      ) : board === "settings" ? (
        <SettingsBoard />
      ) : board === "ov" || board === "ch" ? (
        <>
          <ArticleList
            key={board === "ov" ? `ov-${platEff ?? "none"}` : board}
            channels={board === "ch" ? subChannels : undefined}
            channelId={board === "ch" ? chEff : undefined}
            cats={board === "ov" ? CATS : undefined}
            platform={board === "ov" ? platEff : undefined}
            articles={arts ?? undefined}
            selected={sel}
            onOpen={setSel}
          />
          {sel ? (
            <Reader id={sel} />
          ) : (
            <div className={s.emptyReader} role="region" aria-label="阅读视图（尚未选择条目）" />
          )}
        </>
      ) : (
        <BoardPlaceholder id={board} />
      )}
      <Tip />
    </div>
  );
}
