import { useEffect, useRef, type PointerEvent as ReactPointerEvent } from "react";
import { CATS, zhTitle, type Article } from "../articles";
import { coverArt } from "../lib/cover";
import s from "./DailyPicks.module.css";

export type Pick = {
  id: string;
  score: number;
  why: string;
  a: Article;
  /** the story page, when it lives outside this workbench's reader (live collection items do) */
  url?: string;
  /** the reader payload, when the snapshot carried one: real covers come from it */
  view?: unknown;
};

const CAT_LABEL = new Map(CATS.map((c) => [c.id, c.label]));

/** px per second: slow enough to read a card as it passes */
const SPEED = 26;
/** after a wheel, drag or tap: keep the rail still for a moment instead of fighting the reader */
const REST_MS = 2600;

/** the hottest scores as a one-row rail of glassy cover cards: the photograph shows through a frost that clears under
    the pointer. The rail drifts on its own, pauses under the pointer or keyboard focus, and can always be swiped. */
export function DailyPicks({ items, onOpen }: { items: Pick[]; onOpen: (item: Pick) => void }) {
  const rail = useRef<HTMLDivElement>(null);
  const hold = useRef(false);
  const pauseUntil = useRef(0);
  const holdFor = (ms: number) => {
    pauseUntil.current = performance.now() + ms;
  };

  // the pointer's position drives a slight 3D tilt, so the card turns toward the cursor
  const tiltFrom = (e: ReactPointerEvent<HTMLButtonElement>) => {
    const r = e.currentTarget.getBoundingClientRect();
    const x = (e.clientX - r.left) / r.width;
    const y = (e.clientY - r.top) / r.height;
    e.currentTarget.style.setProperty("--ry", `${(x - 0.5) * 12}deg`);
    e.currentTarget.style.setProperty("--rx", `${(0.5 - y) * 10}deg`);
  };
  const tiltReset = (e: ReactPointerEvent<HTMLButtonElement>) => {
    e.currentTarget.style.setProperty("--ry", "0deg");
    e.currentTarget.style.setProperty("--rx", "0deg");
  };

  // The rail carries two copies of the row: when the first copy has fully passed, the scroll position drops back by
  // exactly one copy and the second continues in its place, so the drift never shows a jump or an empty edge.
  useEffect(() => {
    const el = rail.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    // let the highest-ranked cards be read before the rail starts drifting
    pauseUntil.current = performance.now() + 4500;
    let raf = 0;
    let last = performance.now();
    let carry = 0;
    const step = (now: number) => {
      raf = requestAnimationFrame(step);
      // a throttled pane may tick once a second; keep the wall-clock speed instead of slowing with the frame rate
      const dt = Math.min(1000, Math.max(0, now - last));
      last = now;
      if (hold.current || now < pauseUntil.current) return;
      if (el.scrollWidth - el.clientWidth < 8) return;
      const first = el.children[0] as HTMLElement | undefined;
      const repeat = el.children[items.length] as HTMLElement | undefined;
      if (!first || !repeat) return;
      const period = repeat.offsetLeft - first.offsetLeft;
      if (period < 40) return;
      if (el.scrollLeft >= period) el.scrollLeft -= period;
      carry += (SPEED * dt) / 1000;
      if (carry < 1) return;
      const move = Math.floor(carry);
      carry -= move;
      el.scrollLeft += move;
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [items.length]);

  if (!items.length) return null;

  const card = (item: Pick, i: number, copy: boolean) => {
    const title = zhTitle(item.id) ?? item.a.title;
    const cover = coverArt(item.a, item.view);
    return (
      <button
        key={copy ? `copy-${item.id}` : item.id}
        type="button"
        className={s.card}
        tabIndex={copy ? -1 : undefined}
        aria-hidden={copy || undefined}
        onPointerMove={tiltFrom}
        onPointerLeave={tiltReset}
        onClick={() => onOpen(item)}
        aria-label={copy ? undefined : `${title} · AI 评分 ${item.score} · ${item.why}`}
      >
        <span className={s.cover} style={{ background: cover.background }} aria-hidden>
          {cover.image && (
            <img
              className={s.coverImg}
              src={cover.image}
              alt=""
              loading="lazy"
              decoding="async"
              referrerPolicy="no-referrer"
              onError={(e) => {
                e.currentTarget.style.display = "none";
              }}
            />
          )}
        </span>
        <span className={s.frost} aria-hidden />
        <span className={s.scrim} aria-hidden />
        <span className={s.sheen} aria-hidden />

        <span className={s.chips} aria-hidden>
          <span className={s.chip}>{String(i + 1).padStart(2, "0")}</span>
          <span className={s.chip}>
            <b className={item.score >= 85 ? s.scoreHot : s.score}>{item.score}</b>
            <em>分</em>
          </span>
        </span>

        <span className={s.body}>
          <span className={s.kicker}>
            {CAT_LABEL.get(item.a.cat) ?? item.a.cat} · {item.a.source}
          </span>
          <span className={s.title}>{title}</span>
          <span className={s.why}>{item.why}</span>
        </span>
      </button>
    );
  };

  return (
    <div
      className={s.rail}
      ref={rail}
      onPointerEnter={() => {
        hold.current = true;
      }}
      onPointerLeave={() => {
        hold.current = false;
        holdFor(400);
      }}
      onFocusCapture={() => {
        hold.current = true;
      }}
      onBlurCapture={() => {
        hold.current = false;
        holdFor(600);
      }}
      onWheel={() => holdFor(REST_MS)}
      onTouchStart={() => holdFor(REST_MS)}
      onPointerDown={() => holdFor(REST_MS)}
    >
      {items.map((item, i) => card(item, i, false))}
      {items.map((item, i) => card(item, i, true))}
    </div>
  );
}
