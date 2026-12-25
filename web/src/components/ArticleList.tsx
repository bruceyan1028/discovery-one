import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
  type PointerEvent as ReactPointerEvent,
} from "react";
import { ARTICLES, CATS, DEFAULT_PLATFORM, relTime, zhTitle, type CatId } from "../articles";
import { CHANNEL_ARTICLES, channelArticles, type Channel } from "../channels";
import type { Article } from "../articles";
import { eIO } from "../lib/math";
import { buildView } from "../readerContent";
import { ChannelIcon } from "./ChannelIcon";
import { SourceLogo } from "./SourceLogo";
import s from "./ArticleList.module.css";

/** Clicking anywhere in the list asks the sidebar to narrow to its rail (interactive.ts listens for this) */
export const COLLAPSE_EVENT = "discovery-one-collapse";

/** the time windows for older news: all, a day, a week, a month */
const WINDOWS = [
  { h: 0, label: "全部" },
  { h: 24, label: "24 小时" },
  { h: 168, label: "7 天" },
  { h: 720, label: "30 天" },
];

/** the column can be dragged between these widths; it opens at the floor and follows the sidebar's state */
const MIN_W = 300;
const MAX_W = 480;

/** the two read-state keys: an empty circle (unread only) and a circle with a tick (mark all read) */
function StatusIcon({ check }: { check?: boolean }) {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.4"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <circle cx="10" cy="10" r="7" />
      {check && <path d="M6.7 10.2l2.3 2.3 4.4-4.8" />}
    </svg>
  );
}

/** The middle column: the source tabs (or a channel's buttons), a time filter, two read-state keys, one row per article */
export function ArticleList({
  onOpen,
  selected,
  channels,
  channelId,
  cats = CATS,
  platform,
  onPlatformChange,
  articles,
}: {
  onOpen?: (id: string, picked?: boolean) => void;
  selected?: string;
  /** when given, the top strip becomes channel buttons over their own stories */
  channels?: Channel[];
  /** the channel the board asked for, kept in step with the buttons */
  channelId?: string;
  /** the platforms the board allows: only ones with a connected feed */
  cats?: typeof CATS;
  /** the platform the sidebar's fold asked for: the column opens on it */
  platform?: CatId;
  onPlatformChange?: (id: CatId) => void;
  /** stories from the live snapshot; the demo modules stay the fallback */
  articles?: Article[];
}) {
  const [localCat, setLocalCat] = useState<CatId>(platform ?? DEFAULT_PLATFORM);
  const cat = platform && onPlatformChange ? platform : localCat;
  const [chLocal, setChLocal] = useState(channels?.[0]?.id ?? "");
  const ch = channelId ?? chLocal;
  const [read, setRead] = useState<Record<string, boolean>>({});
  const [unreadOnly, setUnreadOnly] = useState(false);
  const [win, setWin] = useState(0);

  // the column's width: the page opens at the floor, it can be dragged, and it follows the sidebar's state
  const [w, setW] = useState(MIN_W);

  // the channel strip follows the column's width: three to a row at the floor, four after the auto widen, five at
  // the top of the drag range
  const chCols = w >= 440 ? 5 : w >= 340 ? 4 : 3;
  const chTabsRef = useRef<HTMLDivElement>(null);
  const prevTabRects = useRef<{ key: string; left: number; top: number }[]>([]);
  const prevCols = useRef(chCols);
  // crossing a breakpoint re-wraps the row: the moved buttons glide to their new places instead of jumping
  useLayoutEffect(() => {
    const box = chTabsRef.current;
    if (!box) return;
    const els = [...box.querySelectorAll<HTMLElement>("[data-chtab]")];
    const cur = els.map((e) => {
      const r = e.getBoundingClientRect();
      return { key: e.dataset.chtab ?? "", left: r.left, top: r.top };
    });
    if (prevCols.current !== chCols && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
      const old = new Map(prevTabRects.current.map((r) => [r.key, r]));
      els.forEach((e, i) => {
        const p = old.get(cur[i].key);
        if (!p) return;
        const dx = p.left - cur[i].left;
        const dy = p.top - cur[i].top;
        if (Math.abs(dx) < 1 && Math.abs(dy) < 1) return;
        e.animate(
          [{ transform: `translate(${dx.toFixed(1)}px, ${dy.toFixed(1)}px)` }, { transform: "none" }],
          { duration: 280, easing: "cubic-bezier(0.22, 1, 0.36, 1)" },
        );
      });
    }
    prevTabRects.current = cur;
    prevCols.current = chCols;
  }, [chCols, channels?.length]);

  // the sidebar folding away widens the column to the middle of its range; unfolding shrinks it to the floor —
  // both on the same 0.7 s cubic in-out the sidebar's own width uses
  const wNow = useRef(w);
  useEffect(() => {
    wNow.current = w;
  }, [w]);
  const widthRaf = useRef(0);
  useEffect(() => {
    const on = (e: Event) => {
      const d = (e as CustomEvent<{ collapsed: boolean }>).detail;
      if (!d) return;
      const to = d.collapsed ? Math.round((MIN_W + MAX_W) / 2) : MIN_W;
      cancelAnimationFrame(widthRaf.current);
      const from = wNow.current;
      if (from === to) {
        setW(to);
        return;
      }
      if (matchMedia("(prefers-reduced-motion: reduce)").matches) {
        setW(to);
        return;
      }
      const start = performance.now();
      const step = (now: number) => {
        const k = eIO((now - start) / 700);
        const v = Math.round(from + (to - from) * k);
        wNow.current = v;
        setW(v);
        if (k < 1) widthRaf.current = requestAnimationFrame(step);
      };
      widthRaf.current = requestAnimationFrame(step);
    };
    addEventListener("discovery-one-workbench", on);
    return () => {
      removeEventListener("discovery-one-workbench", on);
      cancelAnimationFrame(widthRaf.current);
    };
  }, []);
  const drag = useRef<{ x: number; w: number } | null>(null);
  const resizeDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    e.stopPropagation(); // a resize is not a click on the list: leave the sidebar as it is
    cancelAnimationFrame(widthRaf.current); // a drag takes over from the settle animation
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      /* synthetic pointer: the drag still works while over the grip */
    }
    drag.current = { x: e.clientX, w };
    document.body.style.userSelect = "none";
  };
  const resizeMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (!drag.current) return;
    setW(Math.round(Math.min(MAX_W, Math.max(MIN_W, drag.current.w + e.clientX - drag.current.x))));
  };
  const resizeUp = () => {
    if (!drag.current) return;
    drag.current = null;
    document.body.style.userSelect = "";
  };
  const resizeKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    const d = e.key === "ArrowLeft" ? -16 : 16;
    setW((v) => Math.min(MAX_W, Math.max(MIN_W, v + d)));
  };

  const inWin = (age: number) => win === 0 || age <= win;
  const channel = channels?.find((x) => x.id === ch);
  const channelMode = channels !== undefined;

  // the pool the list draws from: one channel's stories, or one source's platform stories
  const feed = articles ?? (channelMode ? CHANNEL_ARTICLES : ARTICLES);
  const pool = channelMode
    ? channel
      ? channelArticles(channel, feed)
      : []
    : cats.length
      ? feed.filter((a) => a.cat === cat && !a.dedicated?.length && !a.channelOnly)
      : [];
  const label = channelMode ? (channel?.label ?? "频道") : (cats.find((c) => c.id === cat)?.label ?? "平台聚合");
  // the time bar's rim takes the source's colour: blue for 文章, green for 公众号, the channel's own tone otherwise
  const catColor = channelMode ? (channel?.tone ?? "var(--accent)") : (cats.find((c) => c.id === cat)?.color ?? "var(--accent)");
  const rows = pool.filter((a) => inWin(a.age) && (!unreadOnly || (a.unread && !read[a.id])));
  // The archive already orders stories more precisely than their display ages.
  if (!channelMode || !articles) rows.sort((a, b) => a.age - b.age);
  const emptyText = channelMode
    ? channels.length === 0
      ? import.meta.env.MODE === "pages" ? "暂无频道" : "还没有订阅任何频道，在「订阅」里订阅后会出现在这里"
      : unreadOnly ? "这里已经全部读完了" : win ? "该时间段没有新文章" : "这个频道暂时没有文章"
    : cats.length === 0
      ? import.meta.env.MODE === "pages" ? "暂无平台内容" : "还没有接入任何平台，在「订阅」里接入信号源后会出现在这里"
      : "这里已经全部读完了";
  const winIdx = Math.max(0, WINDOWS.findIndex((w) => w.h === win));

  // the selection highlight slides between rows like the sidebar's pill; it jumps when the source changes
  const rowsBox = useRef<HTMLDivElement>(null);
  const firstId = rows[0]?.id;
  const hasSelection = !!selected && pool.some((row) => row.id === selected);
  useEffect(() => {
    if (firstId && !hasSelection) {
      rowsBox.current?.scrollTo({ top: 0 });
      onOpen?.(firstId);
    }
  }, [firstId, hasSelection, onOpen]);
  const [hl, setHl] = useState<{ y: number; h: number } | null>(null);
  const [instant, setInstant] = useState(false);
  const prevCat = useRef<CatId>(cat);

  useLayoutEffect(() => {
    const box = rowsBox.current;
    if (!box) return;
    const row = box.querySelector<HTMLElement>('button[data-on="true"]');
    // Docking Copilot changes the available width even when the drag width
    // stays unchanged. Measure again after the hidden board becomes visible.
    const measure = () => {
      if (row && !row.offsetHeight) return;
      const next = row ? { y: row.offsetTop + 3, h: row.offsetHeight - 6 } : null;
      setHl((prev) => prev?.y === next?.y && prev?.h === next?.h ? prev : next);
    };
    measure();
    const page = channels ? ch : cat;
    if (prevCat.current !== page) {
      prevCat.current = page as CatId;
      setInstant(true);
    }
    if (!row) return;
    const size = new ResizeObserver(measure);
    size.observe(box);
    size.observe(row);
    return () => size.disconnect();
  }, [cat, ch, channels, selected, rows.length, w, unreadOnly, win]);

  useEffect(() => {
    if (!instant) return;
    let raf2 = 0;
    const raf1 = requestAnimationFrame(() => {
      raf2 = requestAnimationFrame(() => setInstant(false));
    });
    return () => {
      cancelAnimationFrame(raf1);
      cancelAnimationFrame(raf2);
    };
  }, [instant]);

  const pick = (id: string) => {
    setRead((r) => ({ ...r, [id]: true }));
    onOpen?.(id, true);
  };

  const markAll = () => {
    setRead((r) => {
      const next = { ...r };
      for (const a of pool) if (inWin(a.age)) next[a.id] = true;
      return next;
    });
  };

  // switching a platform or a channel opens its first real story in the reader
  const switchCat = (id: CatId) => {
    if (onPlatformChange) onPlatformChange(id);
    else setLocalCat(id);
    rowsBox.current?.scrollTo({ top: 0 });
    onOpen?.("");
  };
  const switchChannel = (c: Channel) => {
    setChLocal(c.id);
    if (channelId !== undefined) window.dispatchEvent(new CustomEvent("discovery-one-channel", { detail: { id: c.id } }));
    rowsBox.current?.scrollTo({ top: 0 });
    onOpen?.("");
  };

  // U toggles unread-only, ⌘A marks the visible list as read — only while the keyboard is inside this column
  const onKey = (e: KeyboardEvent<HTMLElement>) => {
    if ((e.metaKey || e.ctrlKey) && (e.key === "a" || e.key === "A")) {
      e.preventDefault();
      markAll();
    } else if (!e.metaKey && !e.ctrlKey && !e.altKey && (e.key === "u" || e.key === "U")) {
      e.preventDefault();
      setUnreadOnly((v) => !v);
    }
  };

  return (
    <section
      className={s.col}
      data-part="article-list"
      aria-label={label}
      style={{ width: w }}
      onKeyDown={onKey}
      onPointerDown={() => window.dispatchEvent(new Event(COLLAPSE_EVENT))}
    >
      <header className={s.head}>
        <div className={s.titleRow}>
          <h2>{label}</h2>
          <span className={s.total}>{rows.length}</span>
        </div>
        <div className={s.actions}>
          <button
            type="button"
            className={unreadOnly ? `${s.act} ${s.actOn}` : s.act}
            aria-pressed={unreadOnly}
            aria-label="Show unread only"
            onClick={() => setUnreadOnly((v) => !v)}
          >
            <StatusIcon />
            <span className={s.tip} role="tooltip">
              <span>Show unread only</span>
              <kbd>U</kbd>
            </span>
          </button>
          <button type="button" className={s.act} aria-label="Mark all as read" onClick={markAll}>
            <StatusIcon check />
            <span className={s.tip} role="tooltip">
              <span>Mark all as read</span>
              <kbd>⌘A</kbd>
            </span>
          </button>
        </div>
      </header>

      {channels ? (
        <div className={s.chTabs} role="tablist" aria-label="频道" ref={chTabsRef}>
          {channels.map((c) => (
            <button
              key={c.id}
              type="button"
              role="tab"
              data-chtab={c.id}
              aria-selected={c.id === ch}
              className={c.id === ch ? `${s.chTab} ${s.chTabOn}` : s.chTab}
              style={{ width: `calc((100% - ${(chCols - 1) * 6}px) / ${chCols})` }}
              onClick={() => switchChannel(c)}
            >
              <ChannelIcon id={c.id} className={s.chIcon} />
              <span className={s.chTabLabel}>{c.label}</span>
            </button>
          ))}
        </div>
      ) : (
        <div className={s.tabs} role="tablist" aria-label="Sources">
          {cats.map((c) => (
            <button
              key={c.id}
              type="button"
              role="tab"
              aria-selected={c.id === cat}
              aria-label={c.label}
              title={c.label}
              className={c.id === cat ? `${s.tab} ${s.tabOn}` : s.tab}
              onClick={() => switchCat(c.id)}
            >
              <i className={s.logo}>
                <SourceLogo id={c.id} />
              </i>
            </button>
          ))}
        </div>
      )}

      <div
        className={s.time}
        role="group"
        aria-label="Time window"
        style={{ "--cat": catColor } as CSSProperties}
      >
        <span className={s.thumb} style={{ transform: `translateX(${winIdx * 100}%)` }} aria-hidden />
        {WINDOWS.map((wv) => (
          <button
            key={wv.h}
            type="button"
            className={wv.h === win ? `${s.win} ${s.winOn}` : s.win}
            aria-pressed={wv.h === win}
            onClick={() => setWin(wv.h)}
          >
            {wv.label}
          </button>
        ))}
      </div>

      <div className={s.rows} ref={rowsBox}>
        {hl && (
          <span
            className={instant ? `${s.hl} ${s.hlNoAnim}` : s.hl}
            style={{ transform: `translateY(${hl.y}px)`, height: hl.h }}
            aria-hidden
          />
        )}
        {rows.map((a) => {
          const on = a.id === selected;
          const readDone = !a.unread || !!read[a.id];
          const zh = zhTitle(a.id);
          // the line under the title is the AI summary the reader shows, not the publisher's blurb
          const aiLine = buildView(a).ai.points.join(" ");
          return (
            <button
              key={a.id}
              type="button"
              data-on={on ? "true" : undefined}
              className={[s.row, on && s.rowOn, readDone && !on && s.read].filter(Boolean).join(" ")}
              onClick={() => pick(a.id)}
            >
              {a.unread && !read[a.id] && <b className={s.unread} />}
              <i className={a.logo ? `${s.avatar} ${s.avatarImg}` : s.avatar} style={a.logo ? undefined : { background: a.tone }}>
                {a.logo ? <img src={a.logo} alt="" /> : a.mark}
              </i>
              <span className={s.body}>
                <span className={s.meta}>
                  <span className={s.source}>{a.source}</span>
                  <span className={s.ago}>{relTime(a.age)}</span>
                </span>
                <span className={s.title}>{zh ?? a.title}</span>
                {zh && <span className={s.subtitle}>{a.title}</span>}
                <span className={s.sum}>{aiLine}</span>
              </span>
            </button>
          );
        })}
        {rows.length === 0 && <p className={s.empty}>{emptyText}</p>}
      </div>

      <div
        className={s.resizer}
        role="separator"
        aria-label="Resize article column"
        aria-orientation="vertical"
        aria-valuemin={MIN_W}
        aria-valuemax={MAX_W}
        aria-valuenow={w}
        tabIndex={0}
        onPointerDown={resizeDown}
        onPointerMove={resizeMove}
        onPointerUp={resizeUp}
        onPointerCancel={resizeUp}
        onKeyDown={resizeKey}
      >
        <i />
      </div>
    </section>
  );
}
