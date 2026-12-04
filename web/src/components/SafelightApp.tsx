import { useEffect, useMemo, useRef, useState } from "react";
import { ARTICLES, CATS, type Article, type CatId } from "../articles";
import { CHANNELS, CHANNEL_ARTICLES } from "../channels";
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
import { PushBoard } from "./PushBoard";
import { SettingsBoard } from "./SettingsBoard";
import { Reader } from "./Reader";
import { Sidebar } from "./Sidebar";
import { SourcesBoard } from "./SourcesBoard";
import { Tip } from "./Tip";
import s from "./SafelightApp.module.css";

/** the first story of a board, so switching boards lands on something readable */
const FIRST = { ov: "a1", ch: CHANNELS[0].items[0] } as const;

/** The app: the sidebar on the left; 日报, 平台聚合 and 频道 are its live boards */
export function SafelightApp() {
  const root = useRef<HTMLDivElement>(null);
  const [sel, setSel] = useState("a1");
  const [board, setBoard] = useState("daily");
  const [channelId, setChannelId] = useState<string>(CHANNELS[0].id);
  const [platformId, setPlatformId] = useState<CatId>("article");
  // what the 订阅 board switches on lives here: the boards and the sidebar's folds all read it
  const [groups, setGroups] = useState(SOURCE_GROUPS);
  const [intros, setIntros] = useState(CHANNEL_INTROS);

  // the live snapshot, when the page is served (or built) with one
  const [data, setData] = useState<Snapshot | null>(null);
  const arts = useMemo<Article[] | null>(() => (data ? toArticles(data) : null), [data]);
  const chans = useMemo(() => (data ? toChannels(data) : CHANNELS), [data]);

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
      if (items[0]) setSel(items[0].id);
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
  /** a source was pinned to another platform group in 手动分类: move it in the local groups too */
  const reclassify = (id: string, cat: CatId) =>
    setGroups((gs) => {
      const moved = gs.flatMap((g) => g.items).find((x) => x.id === id);
      if (!moved) return gs;
      return gs.map((g) => {
        const items = g.items.filter((x) => x.id !== id);
        return g.cat === cat ? { ...g, items: [...items, moved] } : items.length === g.items.length ? g : { ...g, items };
      });
    });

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
        const src = arts ?? (d.id === "ch" ? CHANNEL_ARTICLES : ARTICLES);
        const first =
          d.id === "ch" ? src.find((a) => chans[0]?.items.includes(a.id)) : src[0];
        setSel(first?.id ?? FIRST[d.id as keyof typeof FIRST]);
      }
      if (d.id === "ch") setChannelId(chans[0]?.id ?? CHANNELS[0].id);
    };
    addEventListener("safelight-nav", on);
    return () => removeEventListener("safelight-nav", on);
  }, [arts, chans]);

  // a channel picked in the sidebar opens 频道 on that channel
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ id: string }>).detail;
      const c = chans.find((x) => x.id === d?.id);
      if (!c) return;
      setBoard("ch");
      setChannelId(c.id);
      const src = arts ?? CHANNEL_ARTICLES;
      const first = src.find((a) => c.items.includes(a.id));
      if (first) setSel(first.id);
    };
    addEventListener("safelight-channel", on);
    return () => removeEventListener("safelight-channel", on);
  }, [arts, chans]);

  // a platform picked under 平台聚合 opens that board on that platform
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ id: CatId }>).detail;
      if (!d?.id) return;
      setBoard("ov");
      setPlatformId(d.id);
      const src = arts ?? ARTICLES;
      const first = src.find((a) => a.cat === d.id);
      if (first) setSel(first.id);
    };
    addEventListener("safelight-platform", on);
    return () => removeEventListener("safelight-platform", on);
  }, [arts]);

  return (
    <div className={s.app} ref={root}>
      <Backdrop />
      <Sidebar channels={subChannels} />
      {board === "daily" ? (
        <DailyBoard daily={data?.daily ?? null} />
      ) : board === "src" ? (
        <SourcesBoard
          groups={groups}
          intros={intros}
          onToggle={toggleSource}
          onToggleGroup={toggleGroup}
          onSubscribe={subscribe}
          onReclassify={reclassify}
        />
      ) : board === "push" ? (
        <PushBoard snap={data} />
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
          <Reader id={sel} />
        </>
      ) : (
        <BoardPlaceholder id={board} />
      )}
      <Tip />
    </div>
  );
}
