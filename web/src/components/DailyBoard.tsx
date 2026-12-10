import {
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent,
  type PointerEvent as ReactPointerEvent,
} from "react";
import { zhTitle } from "../articles";
import type { Snapshot } from "../data/snapshot";
import { findArticle, hasLiveArticle } from "../library";
import { HOT, KEYWORDS, MARKETS, STOCKS, TOP, intraday, type Keyword, type LiveBrief, type MarketId, type Stock } from "../daily";
import { apiGet } from "../lib/api";
import { eIO, lerp } from "../lib/math";
import { buildView } from "../readerContent";
import { Reader } from "./Reader";
import s from "./DailyBoard.module.css";

type Placed = { term: string; x: number; y: number; size: number; heat: number; delta: number; rot: boolean };

/** the live quote payload the /api/stocks endpoint returns */
type LiveQuote = {
  name: string;
  code: string;
  price: number;
  pct: number;
  logo?: string | null;
  tone: string;
  points: number[];
};
type LiveBoard = { stocks: LiveQuote[]; source: string; updated_at: string };

/** how many days the date axis reaches back */
const DAYS = 30;

/** shift a list by k, the way yesterday's digest becomes today's */
const rotate = <T,>(arr: T[], k: number): T[] => {
  const n = arr.length;
  const s = ((k % n) + n) % n;
  return arr.slice(s).concat(arr.slice(0, s));
};

/** Lay the words out inside w × h: biggest first, each tried on an outward spiral until it fits without touching another.
    The first pass fixes the cloud's pose; the following passes scale every word up while they all still fit, so
    short translated terms fill the area instead of leaving a small cluster in the middle. */
function layout(list: Keyword[], w: number, h: number): Placed[] {
  if (w < 80 || h < 80) return [];
  const base = Math.min(w, h);
  const sorted = [...list].sort((a, b) => b.heat - a.heat);

  const attempt = (factor: number): { out: Placed[]; fill: number } | null => {
    const out: Placed[] = [];
    const boxes: { l: number; t: number; r: number; b: number }[] = [];
    const cx = w / 2;
    const cy = h / 2;
    const pad = 5;
    for (const hot of sorted) {
      const size = Math.round(Math.min(base * 0.42, Math.max(11, base * (0.05 + (hot.heat / 100) * 0.1) * factor)));
      const tw = hot.term.length * size * (/[一-龥]/.test(hot.term) ? 1.0 : 0.62);
      const th = size * 1.15;
      let placed = false;
      for (const rot of hot.heat < 60 && out.length > 5 ? [false, true] : [false]) {
        const bw = rot ? th : tw;
        const bh = rot ? tw : th;
        for (let i = 0; i < 900 && !placed; i++) {
          const ang = i * 0.37;
          const rad = 2.4 * i * 0.55;
          // an ellipse that follows the area's own proportions, so the cloud fills a wide or a tall region alike
          const x = cx + Math.cos(ang) * rad * (w / h > 1 ? w / h : 1) - bw / 2;
          const y = cy + Math.sin(ang) * rad * (h / w > 1 ? h / w : 1) - bh / 2;
          if (x < 4 || y < 4 || x + bw > w - 4 || y + bh > h - 4) continue;
          const hit = boxes.some((b) => x < b.r + pad && x + bw + pad > b.l && y < b.b + pad && y + bh + pad > b.t);
          if (hit) continue;
          boxes.push({ l: x, t: y, r: x + bw, b: y + bh });
          out.push({ term: hot.term, x, y, size, heat: hot.heat, delta: hot.delta, rot });
          placed = true;
        }
        if (placed) break;
      }
      if (!placed) return null; // a bigger pass must not drop words
    }
    const l = Math.min(...boxes.map((b) => b.l));
    const t = Math.min(...boxes.map((b) => b.t));
    const r = Math.max(...boxes.map((b) => b.r));
    const b = Math.max(...boxes.map((b) => b.b));
    return { out, fill: ((r - l) * (b - t)) / (w * h) };
  };

  let best = attempt(1) ?? { out: [], fill: 0 };
  let factor = 1;
  for (let i = 0; i < 12; i++) {
    const next = attempt((factor *= 1.16));
    if (!next) break;
    best = next;
    if (best.fill >= 0.86) break;
  }
  return best.out;
}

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

/** 日报: hot terms with a cloud shaped to their area, AI-related stocks, and the day's top-scored items */
const dayKey = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;

export function DailyBoard({ daily, brief }: { daily?: Snapshot["daily"] | null; brief?: LiveBrief | null }) {
  const [market, setMarket] = useState<MarketId>("us");
  // live quotes from /api/stocks, keyed by market; the demo list stands in when the API is absent
  const [liveBoards, setLiveBoards] = useState<Partial<Record<MarketId, LiveBoard>>>({});
  useEffect(() => {
    if (liveBoards[market]) return;
    let alive = true;
    apiGet<LiveBoard>(`/api/stocks?market=${market}`)
      .then((data) => {
        if (!alive || !data?.stocks?.length) return;
        setLiveBoards((prev) => ({ ...prev, [market]: data }));
      })
      .catch(() => {
        /* a static build has no API: the demo quotes stay */
      });
    return () => {
      alive = false;
    };
  }, [market, liveBoards]);
  const [activeTerm, setActiveTerm] = useState<string | null>(null);
  const [openId, setOpenId] = useState<string | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  const flashTimer = useRef<number | undefined>(undefined);
  useEffect(() => () => window.clearTimeout(flashTimer.current), []);

  // the date axis: today on the right, thirty days back on the left
  const [offset, setOffset] = useState(0);
  const [dragging, setDragging] = useState(false);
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
    setOffset(o);
    setLens(null);
    setFlash(null);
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

  // the day's data: a live snapshot when the page was served with one, otherwise the demo digest
  const live = daily ?? null;
  // two days carry content: the snapshot board's own day, and the newest brief's day (the daily
  // job writes it after the image was built). The brief is an added section on top; the board's
  // original blocks keep rendering below it.
  const snapshotDate = live?.date || "";
  const briefDate = brief?.date || "";
  const liveIdx = useMemo(() => {
    if (!snapshotDate) return null;
    const idx = days.findIndex((d) => dayKey(d) === snapshotDate);
    return idx >= 0 ? idx : null;
  }, [snapshotDate, days]);
  const briefIdx = useMemo(() => {
    if (!briefDate) return null;
    const idx = days.findIndex((d) => dayKey(d) === briefDate);
    return idx >= 0 ? idx : null;
  }, [briefDate, days]);
  // open the board on the newest day it has content for: the brief's day, else the snapshot's
  const openIdx = briefIdx ?? liveIdx;
  useEffect(() => {
    if (openIdx == null) return;
    setOffset(DAYS - 1 - openIdx);
  }, [openIdx]);
  // the brief on screen, when the axis sits on its day; a brief older than the axis is ignored
  const activeBrief = brief && briefIdx != null && briefIdx === selIdx ? brief : null;
  // under the brief, the board's figures are the snapshot's: name that day so the two never blur
  const snapshotNote =
    activeBrief && snapshotDate
      ? `快照 ${Number(snapshotDate.slice(5, 7))}月${Number(snapshotDate.slice(8, 10))}日`
      : "";
  // a date the board has no content for shows an empty state; when neither date falls on the
  // axis (a demo build), every day shows the demo digest
  const dayHasData =
    briefIdx == null && liveIdx == null ? true : selIdx === briefIdx || selIdx === liveIdx;
  const hotItems = useMemo(() => {
    // a snapshot without a resolvable article would render as the first story; drop it instead
    if (!live) return rotate(HOT, offset);
    return live.hot
      .filter((h) => hasLiveArticle(h.id))
      .map((h) => ({ id: h.id, heat: h.heat }));
  }, [live, offset]);
  const keywords = useMemo<Keyword[]>(
    () =>
      live
        ? live.keywords.map((k) => ({ term: k.term_zh || k.term, heat: k.heat, delta: k.delta }))
        : rotate(KEYWORDS, offset),
    [live, offset],
  );
  const topList = useMemo(
    () => (live ? live.top : rotate(TOP, offset)),
    [live, offset],
  );

  // the lit number disc: one per sheet, gliding to the hovered row's rank
  const hotSheet = useRef<HTMLOListElement>(null);
  const topSheet = useRef<HTMLOListElement>(null);
  const [lens, setLens] = useState<{ list: "hot" | "top"; y: number; n: number } | null>(null);
  const lensAt = (list: "hot" | "top", n: number) => (e: MouseEvent<HTMLElement>) => {
    const box = (list === "hot" ? hotSheet : topSheet).current;
    if (!box) return;
    const b = box.getBoundingClientRect();
    const r = e.currentTarget.getBoundingClientRect();
    setLens({ list, y: r.top - b.top + r.height / 2, n });
  };

  /** a hot item points at its score entry below: scroll there and light it once */
  const jumpTo = (id: string) => {
    const el = document.getElementById(`top-${id}`);
    if (!el) return;
    el.scrollIntoView({ behavior: "smooth", block: "center" });
    setFlash(id);
    window.clearTimeout(flashTimer.current);
    flashTimer.current = window.setTimeout(() => setFlash(null), 1600);
  };

  /** opening the full text folds the sidebar to its rail, the way picking a row in the article column does */
  const openReader = (id: string) => {
    setOpenId(id);
    window.dispatchEvent(new Event("discovery-one-collapse"));
  };
  const cloudBox = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const burstRaf = useRef(0);
  const fadeTimer = useRef<number | undefined>(undefined);
  const pendingBurst = useRef(false);
  const [cloudOut, setCloudOut] = useState(false);
  const [size, setSize] = useState({ w: 0, h: 0 });

  /** the cloud breaks into particles and settles back in: run whenever the sidebar folds or unfolds */
  const burst = () => {
    if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const cloud = cloudBox.current;
    const canvas = canvasRef.current;
    if (!cloud || !canvas) return;
    const cr = cloud.getBoundingClientRect();
    if (cr.width < 60 || cr.height < 60) return;
    const dpr = Math.min(2, window.devicePixelRatio || 1);
    canvas.width = Math.round(cr.width * dpr);
    canvas.height = Math.round(cr.height * dpr);
    const ctx = canvas.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    type P = { x: number; y: number; vx: number; vy: number; c: string; s: number; g: number };
    const ps: P[] = [];
    const wordEls = [...cloud.querySelectorAll<HTMLElement>('[class*="_word_"]')];
    wordEls.forEach((el, gi) => {
      const r = el.getBoundingClientRect();
      const color = getComputedStyle(el).color;
      const n = Math.max(6, Math.min(36, Math.round((r.width * r.height) / 90)));
      for (let i = 0; i < n; i++) {
        const a = Math.random() * Math.PI * 2;
        const v = 40 + Math.random() * 110;
        ps.push({
          x: r.left - cr.left + Math.random() * r.width,
          y: r.top - cr.top + Math.random() * r.height,
          vx: Math.cos(a) * v,
          vy: Math.sin(a) * v - 20,
          c: color,
          s: Math.random() < 0.2 ? 1.6 : 1,
          g: gi,
        });
      }
    });
    const start = performance.now();
    const T_OUT = 450;
    const T_IN = 700;
    let startedIn = 0;
    let starts: { x: number; y: number }[] = [];
    let targets: { x: number; y: number }[] = [];
    setCloudOut(true);
    window.clearTimeout(fadeTimer.current);
    // the words come back while the last particles are still settling in
    fadeTimer.current = window.setTimeout(() => setCloudOut(false), 950);
    cancelAnimationFrame(burstRaf.current);
    const step = (now: number) => {
      const t = now - start;
      ctx.clearRect(0, 0, cr.width, cr.height);
      if (t < T_OUT) {
        // phase one: the words let go outward, dimming a little
        ctx.globalAlpha = 1 - 0.55 * (t / T_OUT);
        for (const p of ps) {
          p.x += p.vx * 0.016;
          p.y += p.vy * 0.016;
          p.vx *= 0.985;
          p.vy = p.vy * 0.985 + 6 * 0.016;
          ctx.fillStyle = p.c;
          ctx.fillRect(p.x, p.y, p.s, p.s);
        }
      } else {
        // phase two: the same particles fly to where the words now sit
        if (!startedIn) {
          startedIn = now;
          const cR = canvas.getBoundingClientRect();
          const sx = cR.width / cr.width;
          const sy = cR.height / cr.height;
          starts = ps.map((p) => ({ x: p.x * sx, y: p.y * sy }));
          targets = ps.map((p) => {
            const r = (wordEls[p.g] ?? cloud).getBoundingClientRect();
            return {
              x: r.left - cR.left + Math.random() * Math.max(2, r.width),
              y: r.top - cR.top + Math.random() * Math.max(2, r.height),
            };
          });
          ps.forEach((p, i) => {
            p.x = starts[i].x;
            p.y = starts[i].y;
          });
        }
        const k = Math.min(1, (now - startedIn) / T_IN);
        const e = eIO(k);
        // the particles give way to the words just before they land
        ctx.globalAlpha = (0.45 + 0.55 * e) * (k < 0.8 ? 1 : Math.max(0, 1 - (k - 0.8) / 0.2));
        ps.forEach((p, i) => {
          p.x = lerp(starts[i].x, targets[i].x, e);
          p.y = lerp(starts[i].y, targets[i].y, e);
          ctx.fillStyle = p.c;
          ctx.fillRect(p.x, p.y, p.s, p.s);
        });
        if (k >= 1) {
          ctx.clearRect(0, 0, cr.width, cr.height);
          return;
        }
      }
      burstRaf.current = requestAnimationFrame(step);
    };
    burstRaf.current = requestAnimationFrame(step);
  };

  useEffect(() => {
    const on = () => {
      // on the way back from a reader the board has not painted yet: remember the change and play it once it has
      if (cloudBox.current) burst();
      else pendingBurst.current = true;
    };
    addEventListener("discovery-one-workbench", on);
    return () => {
      removeEventListener("discovery-one-workbench", on);
      cancelAnimationFrame(burstRaf.current);
      window.clearTimeout(fadeTimer.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  // a fold that happened while the reader covered the board plays as soon as the cloud exists again
  useLayoutEffect(() => {
    if (!pendingBurst.current || !cloudBox.current) return;
    pendingBurst.current = false;
    burst();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  });

  useLayoutEffect(() => {
    const el = cloudBox.current;
    if (!el) return;
    const measure = () => setSize({ w: el.clientWidth, h: el.clientHeight });
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
    // the board unmounts while its reader is open, and the whole sheet remounts on a date change
  }, [openId, offset]);

  const words = useMemo(() => layout(keywords, size.w, size.h), [keywords, size.w, size.h]);
  const top = useMemo(
    () =>
      topList
        // a top row whose signal is not on the board would resolve to findArticle's first-story
        // fallback and show that story twice; keep only rows the snapshot actually carries
        .filter((t) => !live || hasLiveArticle(t.id))
        .map((t) => {
          const a = findArticle(t.id);
          return a ? { ...t, a, ai: buildView(a).ai.points[0] } : null;
        })
        .filter((x): x is NonNullable<typeof x> => !!x),
    [topList, live],
  );
  const m = MARKETS.find((x) => x.id === market)!;

  // an item opens in the board's own reading page; the way back sits at the reader's top left
  if (openId) {
    return (
      <Reader
        id={openId}
        back={{
          label: "返回日报",
          onClick: () => {
            setOpenId(null);
            // unfold the sidebar right away, so the daily page always comes back with its navigation open
            window.dispatchEvent(new Event("discovery-one-expand"));
          },
        }}
      />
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
        {live && !dayHasData ? (
          <div className={s.empty} role="status">
            <b className={s.emptyTitle}>这一天还没有日报</b>
            <p className={s.emptyBody}>
              日报只在管线运行的日子生成，{selDate.getMonth() + 1}月{selDate.getDate()}日 还没有内容。
              {openIdx != null &&
                `最新一份是 ${days[openIdx].getMonth() + 1}月${days[openIdx].getDate()}日 的日报。`}
            </p>
            {openIdx != null && (
              <button type="button" className={s.emptyAction} onClick={() => choose(DAYS - 1 - openIdx)}>
                回到最新日报
              </button>
            )}
          </div>
        ) : (
          <>
        {activeBrief && (
        <div className={s.block}>
          <div className={s.blockHead}>
            <i />
            今日简报
            {activeBrief.title && <span className={s.sessionNote}>{activeBrief.title}</span>}
          </div>
          {activeBrief.intro && <p className={s.briefIntro}>{activeBrief.intro}</p>}
          <ol className={s.briefList}>
            {activeBrief.bullets.map((b, i) => (
              <li key={i}>
                <b className={s.briefTitle}>{b.title}</b>
                {b.text && <span className={s.briefText}>{b.text}</span>}
              </li>
            ))}
          </ol>
        </div>
        )}

        <div className={s.hotRow}>
          <div className={s.hotList}>
            <div className={s.blockHead}>
              <i />
              AI 热点
              {snapshotNote && <span className={s.sessionNote}>{snapshotNote}</span>}
            </div>
            <ol className={s.hotSheet} ref={hotSheet} onMouseLeave={() => setLens(null)}>
              {lens?.list === "hot" && (
                <span className={s.lens} style={{ transform: `translateY(${lens.y}px)` }} aria-hidden>
                  {String(lens.n).padStart(2, "0")}
                </span>
              )}
              {hotItems.slice(0, 5).map((h, i) => {
                const a = findArticle(h.id);
                const title = a ? (zhTitle(a.id) ?? a.title) : h.id;
                const score = topList.find((t) => t.id === h.id)?.score;
                return (
                  <li key={h.id}>
                    <button
                      type="button"
                      className={s.hotItem}
                      onMouseEnter={lensAt("hot", i + 1)}
                      onClick={() => jumpTo(h.id)}
                      title={score != null ? `${title} · AI 评分 ${score}` : title}
                    >
                      <b className={s.numChip}>{String(i + 1).padStart(2, "0")}</b>
                      <span className={s.term}>{title}</span>
                      {score != null && <span className={s.hotScore}>{score}</span>}
                    </button>
                  </li>
                );
              })}
            </ol>
          </div>

          <div className={cloudOut ? `${s.cloud} ${s.wordOut}` : s.cloud} ref={cloudBox} role="img" aria-label="热点词云">
            <canvas ref={canvasRef} className={s.particles} aria-hidden />
            {words.map((w) => {
              const hot = w.heat >= 80;
              const dim = activeTerm && activeTerm !== w.term;
              return (
                <button
                  key={w.term}
                  type="button"
                  className={[s.word, hot && s.wordHot, dim && s.wordDim, activeTerm === w.term && s.wordOn]
                    .filter(Boolean)
                    .join(" ")}
                  style={{
                    left: w.x,
                    top: w.y,
                    fontSize: w.size,
                    writingMode: w.rot ? "vertical-rl" : undefined,
                    opacity: dim ? 0.28 : 0.45 + (w.heat / 100) * 0.55,
                  }}
                  onMouseEnter={() => setActiveTerm(w.term)}
                  onMouseLeave={() => setActiveTerm(null)}
                  title={`${w.term} · 热度 ${w.heat}`}
                >
                  {w.term}
                </button>
              );
            })}
          </div>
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
                  onClick={() => {
                    setMarket(x.id);
                    setActiveTerm(null);
                  }}
                >
                  {x.label}
                </button>
              ))}
            </div>
          </div>
          <div className={s.stocks}>
            {(liveBoards[market]?.stocks ?? STOCKS[market]).map((q) => {
              const liveStock = "points" in q;
              const st: Stock = liveStock
                ? {
                    name: q.name,
                    code: q.code,
                    price: q.price,
                    pct: q.pct,
                    mark: q.name.slice(0, 1),
                    tone: q.tone,
                    logo: q.logo ?? undefined,
                  }
                : (q as Stock);
              const points = liveStock && q.points.length > 2 ? q.points : intraday(st);
              return (
              <div key={st.code} className={s.stock}>
                <div className={s.stTop}>
                  <div className={s.stName}>
                    <b>{st.name}</b>
                    <span>{st.code.replace(/^(us|sh|sz|hk)/, "")}</span>
                  </div>
                  <i className={s.stLogo} style={{ "--tone": st.tone } as CSSProperties} aria-hidden>
                    <b className={s.stMark}>{st.mark}</b>
                    {st.logo && (
                      <img
                        className={s.stImg}
                        src={st.logo}
                        alt=""
                        onError={(ev) => {
                          (ev.currentTarget as HTMLImageElement).style.display = "none";
                        }}
                      />
                    )}
                  </i>
                </div>
                <div className={s.stRow}>
                  <span className={s.stPrice}>
                    {m.cur}
                    {st.price.toFixed(2)}
                  </span>
                  <span className={st.pct >= 0 ? s.up : s.down}>
                    {st.pct >= 0 ? "↗" : "↘"} {Math.abs(st.pct).toFixed(2)}%
                  </span>
                </div>
                <div className={s.stChart}>
                  <Spark data={points} up={st.pct >= 0} />
                </div>
              </div>
              );
            })}
          </div>
          <p className={s.note}>
            {liveBoards[market]
              ? `实时行情 · ${liveBoards[market]!.source}（延迟） · 更新于 ${liveBoards[market]!.updated_at.slice(11, 16)} · 不构成投资建议`
              : "示例数据 · 仅作展示，不构成投资建议"}
          </p>
        </div>

        <div className={s.block}>
          <div className={s.blockHead}>
            <i />
            {selIdx === DAYS - 1 ? "今日 AI 评分榜" : "AI 评分榜"}
            {snapshotNote && <span className={s.sessionNote}>{snapshotNote}</span>}
          </div>
          <ol className={s.top} ref={topSheet} onMouseLeave={() => setLens(null)}>
            {lens?.list === "top" && (
              <span className={`${s.lens} ${s.lensTop}`} style={{ transform: `translateY(${lens.y}px)` }} aria-hidden>
                {String(lens.n).padStart(2, "0")}
              </span>
            )}
            {top.map((t, i) => (
              <li key={t.id}>
                <button
                  type="button"
                  id={`top-${t.id}`}
                  className={flash === t.id ? `${s.topItem} ${s.topFlash}` : s.topItem}
                  onMouseEnter={lensAt("top", i + 1)}
                  onClick={() => openReader(t.id)}
                >
                  <span className={s.numChip}>{String(i + 1).padStart(2, "0")}</span>
                  <span className={s.topBody}>
                    <span className={s.topTitle}>{zhTitle(t.id) ?? t.a.title}</span>
                    <span className={s.topWhy}>{t.why}</span>
                    <span className={s.topAi}>{t.ai}</span>
                  </span>
                  <span className={s.topSide}>
                    <b className={s.topScore}>{t.score}</b>
                    <span className={s.sources}>
                      {t.sources.slice(0, 4).map((src) => (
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
                      {t.sources.length > 4 && <em>+{t.sources.length - 4}</em>}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ol>
        </div>

        {activeBrief && activeBrief.signals.length > 0 && (
          <div className={s.block}>
            <div className={s.blockHead}>
              <i />
              今日精选
              <span className={s.sessionNote}>{activeBrief.signals.length} 条信号</span>
            </div>
            <ul className={s.briefSignals}>
              {activeBrief.signals.map((sig, i) => (
                <li key={i}>
                  <a href={sig.url || undefined} target="_blank" rel="noreferrer" className={s.briefSig}>
                    <b className={s.briefSigTitle}>{sig.cn || sig.title}</b>
                    {sig.cn && sig.title && sig.cn !== sig.title && (
                      <em className={s.briefSigOrigin}>{sig.title}</em>
                    )}
                    {sig.source && <span className={s.briefSigSrc}>{sig.source}</span>}
                  </a>
                </li>
              ))}
            </ul>
          </div>
        )}
          </>
        )}
      </div>
    </section>
  );
}
