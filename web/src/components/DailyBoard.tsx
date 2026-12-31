import {
  Suspense,
  lazy,
  useEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent,
  type PointerEvent as ReactPointerEvent,
} from "react";
import { zhTitle, type Article } from "../articles";
import type { Snapshot } from "../data/snapshot";
import { findArticle, hasLiveArticle, liveView, registerArticle } from "../library";
import { MARKETS, type MarketId } from "../daily";
import { apiGet } from "../lib/api";
import { isGitHubPages } from "../lib/hosting";
import {
  fetchApiMarket, fetchDirectMarket, mergeMarket, normalizeMarket, quoteTime,
  snapshotLabel, TENCENT_SYMBOLS, type TencentMarket,
} from "../lib/tencent";
import { buildView } from "../readerContent";
import { DailyPicks, type Pick } from "./DailyPicks";
import s from "./DailyBoard.module.css";

// the reader (and its math renderer) is only needed once a pick is opened
const Reader = lazy(() => import("./Reader").then((m) => ({ default: m.Reader })));

/** how many days the date axis reaches back */
const DAYS = 30;

function Spark({ data, up }: { data: number[]; up: boolean }) {
  const w = 200;
  const h = 46;
  const pad = 5;
  const base = data[0];
  const lo = Math.min(...data, base);
  const hi = Math.max(...data, base);
  const span = hi - lo || 1;
  const yOf = (v: number) => pad + ((hi - v) / span) * (h - pad * 2);
  const pts = data.map((v, i): [number, number] => [(i / (data.length - 1)) * w, yOf(v)]);
  const baseY = yOf(base);
  const line = pts.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
  // the fill hangs between the line and the previous close, which is the dashed baseline
  const area = `M0,${baseY.toFixed(1)} L${pts.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" L")} L${w},${baseY.toFixed(1)} Z`;
  return (
    <svg viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" className={up ? s.chartUp : s.chartDown} aria-hidden>
      <path d={area} fill="currentColor" opacity="0.1" />
      <line
        x1="0"
        x2={w}
        y1={baseY.toFixed(1)}
        y2={baseY.toFixed(1)}
        stroke="var(--rule-strong)"
        strokeWidth="1"
        strokeDasharray="3 4"
        vectorEffect="non-scaling-stroke"
      />
      <polyline
        points={line}
        fill="none"
        stroke="currentColor"
        strokeWidth="1.6"
        vectorEffect="non-scaling-stroke"
        strokeLinejoin="round"
        strokeLinecap="round"
      />
    </svg>
  );
}

/** 日报: the day's top-scored stories as a swipeable rail of cover cards, AI-related stocks, and the full score list */
const dayKey = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

/** a day's board as the collection database computes it (/api/board) */
type BoardTop = {
  id: string;
  title: string;
  cn: string;
  why: string;
  score: number;
  source: string;
  url: string;
  cover?: string;
  logo?: string | null;
};
type Board = {
  live: true;
  date: string;
  count: number;
  top: BoardTop[];
};
/** one row of the score board, whichever source it came from */
type ScoreRow = {
  id: string;
  title: string;
  why: string;
  score: number;
  ai?: string;
  sources?: { name: string; mark: string; tone: string; logo?: string | null }[];
  url?: string;
};

const TONES = ["#c26b4f", "#6b8fc2", "#c2a04f", "#7a9d6b", "#9d6bc2", "#c26b8a"];

export function DailyBoard({ daily, stocks, onRead }: {
  daily?: Snapshot["daily"] | null;
  stocks?: Snapshot["stocks"];
  onRead?: (id: string | null) => void;
}) {
  const [market, setMarket] = useState<MarketId>("us");
  const [liveBoards, setLiveBoards] = useState<Partial<Record<MarketId, TencentMarket>>>({});
  const [quoteErrors, setQuoteErrors] = useState<Partial<Record<MarketId, boolean>>>({});
  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let loading = false;
    const load = async () => {
      if (document.hidden || loading || signal.aborted) return;
      loading = true;
      try {
        const data = isGitHubPages() ? await fetchDirectMarket(market) : await fetchApiMarket(market, signal).catch((error) => {
          if (signal.aborted) throw error;
          return fetchDirectMarket(market);
        });
        if (signal.aborted) return;
        setLiveBoards((prev) => ({ ...prev, [market]: mergeMarket(data, prev[market]) }));
        setQuoteErrors((prev) => ({ ...prev, [market]: false }));
      } catch {
        if (!signal.aborted) setQuoteErrors((prev) => ({ ...prev, [market]: true }));
      } finally {
        loading = false;
      }
    };
    void load();
    const timer = window.setInterval(load, 60_000);
    document.addEventListener("visibilitychange", load);
    window.addEventListener("focus", load);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", load);
      window.removeEventListener("focus", load);
    };
  }, [market]);
  const [openId, setOpenId] = useState<string | null>(null);
  useEffect(() => {
    onRead?.(openId);
    return () => onRead?.(null);
  }, [openId, onRead]);

  // the date axis: today on the right, thirty days back on the left
  const [offset, setOffset] = useState(0);
  const [dragging, setDragging] = useState(false);
  // a date the reader chose by hand must stay put; only the first landing may jump to the snapshot day
  const userPicked = useRef(false);
  const axisRef = useRef<HTMLDivElement>(null);
  const [today] = useState(() => {
    const d = new Date();
    d.setHours(0, 0, 0, 0);
    return d;
  });
  const days = useMemo(() => {
    const arr: Date[] = [];
    for (let i = DAYS - 1; i >= 0; i--) {
      const d = new Date(today);
      d.setDate(today.getDate() - i);
      arr.push(d);
    }
    return arr;
  }, [today]);
  const selIdx = DAYS - 1 - offset;
  const selDate = days[selIdx];
  const week = ["日", "一", "二", "三", "四", "五", "六"][selDate.getDay()];

  const choose = (o: number) => {
    userPicked.current = true;
    setOffset(o);
    setLens(null);
  };
  const seek = (clientX: number) => {
    const el = axisRef.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const k = Math.min(1, Math.max(0, (clientX - r.left) / r.width));
    choose(DAYS - 1 - Math.round(k * (DAYS - 1)));
  };
  const axisDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    try {
      e.currentTarget.setPointerCapture(e.pointerId);
    } catch {
      /* synthetic pointer: the drag still works while over the axis */
    }
    setDragging(true);
    seek(e.clientX);
  };
  const axisMove = (e: ReactPointerEvent<HTMLDivElement>) => {
    if (dragging) seek(e.clientX);
  };
  const axisUp = () => setDragging(false);
  const axisKey = (e: ReactKeyboardEvent<HTMLDivElement>) => {
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      choose(Math.min(DAYS - 1, offset + 1));
    } else if (e.key === "ArrowRight") {
      e.preventDefault();
      choose(Math.max(0, offset - 1));
    }
  };

  // Only the authenticated snapshot may populate a day when the board query is unavailable.
  const live = daily ?? null;
  // the collection database behind dev keeps today's items; the board is computed there
  // (/api/board) and replaces the baked snapshot's figures whenever the API answers
  const [board, setBoard] = useState<Board | null>(null);
  const [apiState, setApiState] = useState<"loading" | "live" | "empty" | "absent">("loading");
  const [latestDay, setLatestDay] = useState("");
  const snapshotDate = live?.date || "";
  const liveIdx = useMemo(() => {
    if (!snapshotDate) return null;
    const idx = days.findIndex((d) => dayKey(d) === snapshotDate);
    return idx >= 0 ? idx : null;
  }, [snapshotDate, days]);
  // open the board on the newest day with collected items
  useEffect(() => {
    if (import.meta.env.MODE === "pages") return;
    let alive = true;
    apiGet<Board | { live: false }>("/api/board")
      .then((d) => {
        if (!alive) return;
        const b = d as Board;
        if (!b || !b.live) {
          setApiState("absent");
          return;
        }
        setLatestDay(b.date);
        const idx = days.findIndex((x) => dayKey(x) === b.date);
        if (idx >= 0) setOffset(DAYS - 1 - idx);
      })
      .catch(() => {
        if (alive) setApiState("absent");
      });
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  // the selected day's board, straight from the collection database
  useEffect(() => {
    let alive = true;
    const key = dayKey(selDate);
    if (import.meta.env.MODE === "pages") {
      // the static mirror ships past days as data/daily/<date>.json; the snapshot day keeps its baked board
      setBoard(null);
      if (!snapshotDate || key === snapshotDate) {
        setApiState("absent");
        return;
      }
      // an unpublished "today" before the first build of the day falls back to the snapshot day
      const staleToday = !userPicked.current && key === dayKey(today);
      const missing = staleToday ? "absent" : "empty";
      setApiState("loading");
      fetch(`./data/daily/${key}.json`, { cache: "no-cache", signal: AbortSignal.timeout(30_000) })
        .then((res) => (res.ok ? res.json() : null))
        .then((d: Board | null) => {
          if (!alive) return;
          if (!d || !Array.isArray(d.top)) {
            setApiState(missing);
            return;
          }
          setBoard(d);
          setApiState((d.count ?? d.top.length) > 0 ? "live" : "empty");
        })
        .catch(() => {
          if (alive) setApiState(missing);
        });
      return () => {
        alive = false;
      };
    }
    setBoard(null);
    setApiState("loading");
    apiGet<Board | { live: false }>(`/api/board?date=${key}`)
      .then((d) => {
        if (!alive) return;
        const b = d as Board;
        if (!b || !b.live) {
          setApiState("absent");
          return;
        }
        setBoard(b);
        setApiState(b.count > 0 ? "live" : "empty");
      })
      .catch(() => {
        if (alive) setApiState("absent");
      });
    return () => {
      alive = false;
    };
  }, [selDate, snapshotDate, today]);
  // a static build (no collection database) keeps the snapshot's own day open
  useEffect(() => {
    if (apiState !== "absent" || liveIdx == null) return;
    setOffset(DAYS - 1 - liveIdx);
  }, [apiState, liveIdx]);
  const liveMode = apiState === "live" && board != null;
  // the snapshot day keeps its baked board; any other day without collected items is empty
  const dayHasData = liveIdx == null || selIdx === liveIdx;
  const latestIdx = useMemo(() => {
    if (!latestDay) return null;
    const idx = days.findIndex((d) => dayKey(d) === latestDay);
    return idx >= 0 ? idx : null;
  }, [latestDay, days]);
  const jumpIdx = latestIdx ?? liveIdx;
  const topList = live?.top ?? [];
  // snapshot score rows: a top row whose signal is not on the board would resolve to findArticle's
  // first-story fallback and show that story twice; keep only rows the snapshot actually carries
  const top = useMemo(
    () =>
      topList
        .filter((t) => !live || hasLiveArticle(t.id))
        .map((t) => {
          const a = findArticle(t.id);
          return a ? { ...t, a, ai: buildView(a).ai.points[0] } : null;
        })
        .filter((x): x is NonNullable<typeof x> => !!x),
    [topList, live],
  );
  // the featured picks: the collection database's best six when live, the snapshot's otherwise
  const picks = useMemo<Pick[]>(() => {
    if (liveMode && board) {
      // the static mirror leaves the id empty for a story it does not ship; it stays a score row only
      return board.top.filter((t) => t.id).slice(0, 6).map((t, i): Pick => {
        const a: Article = {
          id: t.id,
          cat: "article",
          source: t.source || "采集",
          mark: (t.source || "采").slice(0, 1),
          tone: TONES[i % TONES.length],
          age: 0,
          title: t.cn || t.title,
          summary: t.why,
          unread: false,
          url: t.url,
          image: t.cover || null,
          logo: t.logo ?? null,
        };
        return { id: t.id, score: t.score, why: t.why, a };
      });
    }
    return top.slice(0, 6).map((t) => ({ id: t.id, score: t.score, why: t.why, a: t.a, view: liveView(t.id) }));
  }, [liveMode, board, top]);
  // score rows: every live row opens the in-app reader, which asks the backend
  // for the record's full text; the source page stays one tap away inside it
  const topRows = useMemo<ScoreRow[]>(() => {
    if (liveMode && board) {
      return board.top.map((t, i): ScoreRow => ({
        id: t.id || `external-${i}`,
        title: t.cn || t.title,
        why: t.why,
        score: t.score,
        // a story the static mirror does not carry opens its source page instead of the reader
        url: t.id ? undefined : t.url,
        sources: t.source
          ? [{ name: t.source, mark: t.source.slice(0, 1), tone: TONES[i % TONES.length], logo: t.logo }]
          : [],
      }));
    }
    return top.map((t): ScoreRow => ({ id: t.id, title: zhTitle(t.id) ?? t.a.title, why: t.why, score: t.score, ai: t.ai, sources: t.sources }));
  }, [liveMode, board, top]);
  const snapshot = useMemo(() => {
    const saved = stocks?.[market];
    if (!saved) return;
    try {
      return normalizeMarket(market, { ...saved, snapshot: true });
    } catch {
      return undefined;
    }
  }, [market, stocks]);
  const latest = liveBoards[market];
  const quotes = latest ? mergeMarket(latest, snapshot) : snapshot;
  const marketQuotes = new Map(quotes?.stocks.map((q) => [q.code, q]));

  // the lit number disc: one per sheet, gliding to the hovered row's rank
  const topSheet = useRef<HTMLOListElement>(null);
  const [lens, setLens] = useState<{ y: number; n: number } | null>(null);
  const lensAt = (n: number) => (e: MouseEvent<HTMLElement>) => {
    const box = topSheet.current;
    if (!box) return;
    const b = box.getBoundingClientRect();
    const r = e.currentTarget.getBoundingClientRect();
    setLens({ y: r.top - b.top + r.height / 2, n });
  };

  /** opening the full text folds the sidebar to its rail, the way picking a row in the article column does */
  const openReader = (id: string) => {
    setOpenId(id);
    window.dispatchEvent(new Event("discovery-one-collapse"));
  };
  /** a live board item the snapshot may not carry (an older brief entry): register
      it first, so the reader can resolve the id and fetch the record's full text */
  const openLiveItem = (id: string, rank: number) => {
    const item = liveMode && board ? board.top.find((x) => x.id === id) : undefined;
    if (item) {
      registerArticle({
        id: item.id,
        cat: "article",
        source: item.source || "采集",
        mark: (item.source || "采").slice(0, 1),
        tone: TONES[rank % TONES.length],
        age: 0,
        title: item.cn || item.title,
        summary: item.why,
        unread: false,
        url: item.url,
        image: item.cover || null,
      });
    }
    openReader(id);
  };
  const openRow = (row: ScoreRow, rank: number) => {
    if (row.url) window.open(row.url, "_blank", "noopener");
    else openLiveItem(row.id, rank);
  };
  const openPick = (p: Pick) => {
    registerArticle(p.a);
    openReader(p.id);
  };
  const m = MARKETS.find((x) => x.id === market)!;

  // an item opens in the board's own reading page; the way back sits at the reader's top left
  if (openId) {
    return (
      <Suspense fallback={<section className={s.board} aria-busy="true" aria-label="阅读视图加载中" />}>
        <Reader
          id={openId}
          back={{
            label: "返回日报",
            onClick: () => {
              setOpenId(null);
              // Keep the narrow rail on phones so the daily list remains usable.
              if (!matchMedia("(max-width: 760px)").matches) window.dispatchEvent(new Event("discovery-one-expand"));
            },
          }}
        />
      </Suspense>
    );
  }

  return (
    <section className={s.board} aria-label="日报">
      <header className={s.head}>
        <div className={s.headLeft}>
          <span className={s.headTitle}>AI 日报</span>
          <div className={s.dateRow}>
            <h2 className={s.headDate}>
              {selDate.getMonth() + 1}月{selDate.getDate()}日
            </h2>
            <span className={s.headWeek}>周{week}</span>
          </div>
        </div>

        <div
          className={s.axis}
          ref={axisRef}
          role="slider"
          aria-label="选择日报日期"
          aria-valuemin={0}
          aria-valuemax={DAYS - 1}
          aria-valuenow={offset}
          aria-valuetext={`${selDate.getMonth() + 1}月${selDate.getDate()}日`}
          tabIndex={0}
          onPointerDown={axisDown}
          onPointerMove={axisMove}
          onPointerUp={axisUp}
          onPointerCancel={axisUp}
          onKeyDown={axisKey}
        >
          <span className={s.axisLine} aria-hidden />
          {days.map((d, i) => {
            const left = `${(i / (DAYS - 1)) * 100}%`;
            // weekly labels, minus any that would crowd the "today" label at the right edge
            const major = i === 0 || i === DAYS - 1 || (i % 7 === 0 && i <= DAYS - 8);
            const transform =
              i === 0 ? "none" : i === DAYS - 1 ? "translateX(-100%)" : "translateX(-50%)";
            return (
              <span key={i} aria-hidden>
                <i className={i % 7 === 0 || i === DAYS - 1 ? `${s.tick} ${s.tickMajor}` : s.tick} style={{ left }} />
                {major && (
                  <em className={s.axisLabel} style={{ left, transform }}>
                    {d.getMonth() + 1}.{d.getDate()}
                  </em>
                )}
                {i % 10 === 0 && <i className={s.axisDot} style={{ left }} />}
              </span>
            );
          })}
          <span
            className={s.knob}
            style={{ left: `${(selIdx / (DAYS - 1)) * 100}%`, transition: dragging ? "none" : undefined }}
            aria-hidden
          />
        </div>
      </header>

      <div className={s.scroll} key={offset}>
        {apiState === "empty" || (apiState === "absent" && live && !dayHasData) ? (
          <div className={s.empty} role="status">
            <b className={s.emptyTitle}>这一天还没有采集结果</b>
            <p className={s.emptyBody}>
              采集只在管线运行的日子产出条目，{selDate.getMonth() + 1}月{selDate.getDate()}日 还没有内容。
              {jumpIdx != null &&
                `最新一份是 ${days[jumpIdx].getMonth() + 1}月${days[jumpIdx].getDate()}日 的日报。`}
            </p>
            {jumpIdx != null && (
              <button type="button" className={s.emptyAction} onClick={() => choose(DAYS - 1 - jumpIdx)}>
                回到最新日报
              </button>
            )}
          </div>
        ) : (
          <>
        <div className={s.block}>
          <div className={s.blockHead}>
            <i />
            今日精选
            <span className={s.pickNote}>AI 评分最高的 {picks.length} 条 · 缓慢自动滚动 · 悬停暂停</span>
          </div>
          {picks.length || import.meta.env.MODE !== "pages" ? <DailyPicks items={picks} onOpen={openPick} /> : <p className={s.emptyBody}>暂无匹配的精选文章，可调整订阅或在个人设置中查看全站日报。</p>}
        </div>

        <div className={s.block}>
          <div className={s.blockHead}>
            <i />
            AI 概念股
            <span className={s.sessionNote}>
              {m.open}–{m.close} · {m.zone}
            </span>
            <div className={s.marketTabs} role="tablist" aria-label="市场">
              <span
                className={s.marketThumb}
                style={{ transform: `translateX(${Math.max(0, MARKETS.findIndex((x) => x.id === market)) * 100}%)` }}
                aria-hidden
              />
              {MARKETS.map((x) => (
                <button
                  key={x.id}
                  type="button"
                  role="tab"
                  aria-selected={x.id === market}
                  className={x.id === market ? `${s.marketWin} ${s.marketOn}` : s.marketWin}
                  onClick={() => setMarket(x.id)}
                >
                  {x.label}
                </button>
              ))}
            </div>
          </div>
          <div className={s.stocks}>
            {TENCENT_SYMBOLS[market].map((symbol) => {
              const q = marketQuotes.get(symbol.code);
              const saved = snapshotLabel(q);
              return (
                <div key={symbol.code} className={s.stock} data-stock={symbol.code}>
                  <div className={s.stTop}>
                    <div className={s.stName}>
                      <b>{symbol.name}</b>
                      <span title={saved?.title}>
                        {symbol.code.replace(/^(us|sh|sz|hk)/, "")}{saved && " · " + saved.text}
                      </span>
                    </div>
                    <i className={s.stLogo} style={{ "--tone": symbol.tone } as CSSProperties} aria-hidden>
                      <b className={s.stMark}>{symbol.name.slice(0, 1)}</b>
                      <img
                        className={s.stImg}
                        src={symbol.logo}
                        alt=""
                        onError={(ev) => { ev.currentTarget.style.display = "none"; }}
                      />
                    </i>
                  </div>
                  {q ? (
                    <>
                      <div className={s.stRow}>
                        <span className={s.stPrice}>{m.cur}{q.price.toFixed(2)}</span>
                        <span className={q.pct >= 0 ? s.up : s.down}>
                          {q.pct >= 0 ? "↗" : "↘"} {Math.abs(q.pct).toFixed(2)}%
                        </span>
                      </div>
                      <div className={s.stChart} title={saved?.title}>
                        {q.points.length > 2
                          ? <Spark data={q.points} up={q.pct >= 0} />
                          : <span className={s.noTrend}>暂无走势</span>}
                      </div>
                    </>
                  ) : (
                    <span className={s.note}>{quotes || quoteErrors[market] ? "暂无报价" : "正在获取报价…"}</span>
                  )}
                </div>
              );
            })}
          </div>
          <p className={s.note}>
            {quotes
              ? `${quotes.snapshot ? "快照" : quoteErrors[market] ? "上次行情" : "延迟行情"} · ${quotes.source} · ${quoteTime(quotes.updated_at)} · 不构成投资建议`
              : quoteErrors[market]
                ? "行情加载失败 · 不构成投资建议"
                : "正在获取行情 · 不构成投资建议"}
          </p>
        </div>

        <div className={s.block}>
          <div className={s.blockHead}>
            <i />
            {selIdx === DAYS - 1 ? "今日完整评分榜" : "完整评分榜"}
          </div>
          <ol className={s.top} ref={topSheet} onMouseLeave={() => setLens(null)}>
            {lens && (
              <span className={`${s.lens} ${s.lensTop}`} style={{ transform: `translateY(${lens.y}px)` }} aria-hidden>
                {String(lens.n).padStart(2, "0")}
              </span>
            )}
            {topRows.map((t, i) => (
              <li key={t.id}>
                <button
                  type="button"
                  id={`top-${t.id}`}
                  className={s.topItem}
                  onMouseEnter={lensAt(i + 1)}
                  onClick={() => openRow(t, i)}
                >
                  <span className={s.numChip}>{String(i + 1).padStart(2, "0")}</span>
                  <span className={s.topBody}>
                    <span className={s.topTitle}>{t.title}</span>
                    <span className={s.topWhy}>{t.why}</span>
                    {t.ai && <span className={s.topAi}>{t.ai}</span>}
                  </span>
                  <span className={s.topSide}>
                    <b className={s.topScore}>{t.score}</b>
                    <span className={s.sources}>
                      {(t.sources ?? []).slice(0, 4).map((src) => (
                        <i
                          key={src.name}
                          className={src.logo ? s.srcPillLogo : undefined}
                          style={src.logo ? undefined : { background: src.tone }}
                          title={src.name}
                          aria-label={src.name}
                        >
                          {src.logo ? <img src={src.logo} alt="" /> : src.mark}
                        </i>
                      ))}
                      {(t.sources ?? []).length > 4 && <em>+{(t.sources ?? []).length - 4}</em>}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </div>
          </>
        )}
      </div>
    </section>
  );
}
