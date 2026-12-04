/**
 * Sets every node for the moment t. A pure function of t: the sidebar's width and every box come from col(t), the
 * labels from lab(t, i), and the cursor's path is read off where the targets sit in this very frame.
 */
import { NAV as ALL_NAV, QUEUE } from "../content";
import { clamp, eQ, lerp, mmss } from "./math";
import { PAL } from "./palette";
import { col, curAt, type Key, lab, LOOP, pressK, STAGE, T_A, T_B, T_COL, T_EXP, W_OPEN, W_RAIL } from "./timeline";

/** 信号源 is an app board: the scripted demo keeps its original six rows and their coordinates */
const NAV = ALL_NAV.filter((n) => !n.appOnly);

type El = HTMLElement | SVGElement;

/** place a node at (x, y) in its parent, optionally sizing it */
const P = (e: El, x: number, y: number, w?: number | null, h?: number | null) => {
  e.style.left = x + "px";
  e.style.top = y + "px";
  if (w != null) e.style.width = w + "px";
  if (h != null) e.style.height = h + "px";
};

/** fade a label in from a blur (o 0 → 1) */
const fade = (e: El, o: number) => {
  e.style.opacity = o.toFixed(3);
  e.style.filter = o < 0.99 ? `blur(${((1 - o) * 5).toFixed(1)}px)` : "none";
  e.style.visibility = o < 0.01 ? "hidden" : "visible";
};

export function createFrame(stage: HTMLElement) {
  const q = <T extends El = HTMLElement>(part: string, root: Element = stage) =>
    root.querySelector<T>(`[data-part="${part}"]`)!;
  const qa = <T extends El = HTMLElement>(part: string) => [...stage.querySelectorAll<T>(`[data-part="${part}"]`)];

  const side = q("side");
  // the demo keeps the original 880-tall card inside the 1080 stage; the app stretches it to the window instead
  side.style.position = "absolute";
  side.style.top = "100px";
  side.style.height = "880px";
  const lights = qa("light");
  const avatar = q("avatar");
  const hello = q("hello");
  const toggle = q("toggle");
  const chev = q<SVGPathElement>("chev");
  const perfs = qa("perf");
  const menuHead = q("menuHead");
  const queueHead = q("queueHead");
  const queueNote = q("queueNote");
  const pill = q("pill");
  const bar = q("bar");
  const rows = NAV.map((r) => {
    const e = q(`row-${r.id}`);
    return {
      e,
      hover: q("hover", e),
      icon: q<SVGElement>("icon", e),
      label: q("label", e),
      right: q("right", e),
      dot: e.querySelector<HTMLElement>('[data-part="dot"]'),
    };
  });
  const card = q("card");
  const queue = QUEUE.map((_, i) => {
    const ring = q<SVGElement>(`ring-${i}`);
    const e = q(`job-${i}`);
    return { ring, arc: q<SVGCircleElement>("arc", ring), e, time: q("time", e) };
  });
  const cta = q("cta");
  const plus = q("plus");
  const halo = q("halo");
  const tip = q("tip");
  const tipName = q("tipName");
  const tipNote = q("tipNote");
  const cursor = q<SVGElement>("cursor");

  /** a point of a node (fx, fy across its box) in stage px */
  const stageXY = (e: Element, fx = 0.5, fy = 0.5): [number, number] => {
    const s = stage.getBoundingClientRect();
    const r = e.getBoundingClientRect();
    const k = s.width / STAGE;
    return [(r.left + r.width * fx - s.left) / k, (r.top + r.height * fy - s.top) / k];
  };
  const inside = (p: [number, number], e: Element, pad = 0) => {
    const a = stageXY(e, 0, 0);
    const b = stageXY(e, 1, 1);
    return p[0] > a[0] - pad && p[0] < b[0] + pad && p[1] > a[1] - pad && p[1] < b[1] + pad;
  };

  return (t: number) => {
    // wrap only outside the loop: (t % 10 + 10) % 10 would nudge t (2.8 → 2.8000000000000007) and move a beat
    if (t < 0 || t >= LOOP) t = ((t % LOOP) + LOOP) % LOOP;
    const c = col(t);
    const W = Math.round(lerp(W_OPEN, W_RAIL, c));
    const L = 540 - W / 2;
    side.style.left = L + "px";
    side.style.width = W + "px";

    // the top: window lights, avatar and greeting, the collapse toggle, two perforation strips, section heads
    lights.forEach((e, i) => (e.style.left = lerp(22 + i * 24, 15 + i * 18, c) + "px"));
    P(avatar, lerp(20, 22, c), 56);
    fade(hello, lab(t, 0));
    hello.style.left = "76px";
    P(toggle, lerp(W - 48, 30, c), lerp(64, 116, c));
    chev.setAttribute("transform", c > 0.5 ? "rotate(180 7 7)" : "");
    P(perfs[0], 20, lerp(120, 164, c), W - 40);
    P(perfs[1], 20, lerp(512, 448, c), W - 40);
    P(menuHead, 20, 136);
    fade(menuHead, lab(t, 1));
    P(queueHead, 20, 528);
    fade(queueHead, lab(t, 7));
    queueNote.style.left = W - 54 - queueNote.offsetWidth + "px";

    // the menu: rows slide up to the rail's spacing, the icons move to its centre, the labels fade
    const iw = W - 24;
    const icL = lerp(14, (W_RAIL - 24) / 2 - 10, c);
    NAV.forEach((r, i) => {
      const o = rows[i];
      P(o.e, 12, lerp(r.yOpen, r.yRail, c), iw);
      o.icon.style.left = icL + "px";
      o.label.style.left = "46px";
      fade(o.label, lab(t, 2 + i * 0.6));
      o.right.style.right = "12px";
      fade(o.right, lab(t, 2.3 + i * 0.6));
    });
    // the active pill: 平台聚合 → 频道 at the first beat and back later, folding onto the rail with the rest
    const toS2 = t < T_B ? eQ((t - T_A) / 0.45) : 1 - eQ((t - T_B) / 0.45);
    const moved = t >= T_A ? toS2 : 0;
    const yOpenP = lerp(NAV[1].yOpen, NAV[2].yOpen, moved);
    const yRailP = lerp(NAV[1].yRail, NAV[2].yRail, moved);
    const py = lerp(yOpenP, yRailP, c);
    P(pill, lerp(12, 20, c), py, lerp(W - 24, 48, c), 40);
    P(bar, 0, py + 10);

    // the lab queue: the card fades, each roll becomes a progress ring on the rail; the timers count down
    P(card, 12, lerp(552, 432, c), iw, lerp(132, 88, c));
    card.style.opacity = String(1 - clamp(c / 0.6));
    QUEUE.forEach((job, i) => {
      const o = queue[i];
      const sz = lerp(36, 40, c);
      P(o.ring, 24, lerp(566 + i * 58, 452 + i * 44, c), sz, sz);
      const done = job.done + (t / LOOP) * 0.04;
      o.arc.setAttribute("stroke-dasharray", `${(100.5 * done).toFixed(1)} 100.5`);
      P(o.e, 72, lerp(566 + i * 58, 452 + i * 44, c), W - 96);
      fade(o.e, lab(t, 8 + i * 0.6));
      o.time.textContent = mmss(job.secs - t);
    });

    // the call to action: the "+" moves into the rail and lights up while the cursor rests on it (8.8 s)
    const hov = clamp(1 - Math.abs(t - 8.8) / 0.6);
    P(plus, lerp(W / 2 - 24, 20, c), lerp(756, 812, c));
    plus.style.boxShadow = PAL.ctaShadow((0.14 + 0.1 * hov).toFixed(3), (20 * hov).toFixed(0), (0.12 * hov).toFixed(3));
    plus.style.background = PAL.ctaFill((0.1 + 0.06 * hov).toFixed(3));
    P(cta, 12, 816, iw);
    fade(cta, lab(t, 10));

    // the ring of light on the floor breathes once a loop
    halo.style.boxShadow = PAL.ring((0.32 + 0.06 * Math.sin((t / LOOP) * Math.PI * 2)).toFixed(3));

    // the cursor visits 频道, the toggle, Shared, both rings, the toggle, 平台聚合 and the "+"
    const pCh = stageXY(rows[2].icon);
    const pOv = stageXY(rows[1].icon);
    const pTg = stageXY(toggle);
    const pSh = stageXY(rows[NAV.findIndex((n) => n.id === "share")].icon);
    const pR0 = stageXY(queue[0].ring);
    const pR1 = stageXY(queue[1].ring);
    const pC = stageXY(plus);
    const keys: Key[] = [
      [0, 780, 760],
      [0.5, 780, 760],
      [T_A - 0.05, pCh[0], pCh[1]],
      [T_A + 0.3, pCh[0] + 10, pCh[1] + 16],
      [T_COL - 0.05, pTg[0], pTg[1]],
      [T_COL + 0.5, pTg[0] + 60, pTg[1] + 40],
      [3.5, pSh[0], pSh[1]],
      [4.0, pSh[0], pSh[1]],
      [4.4, pR0[0], pR0[1]],
      [4.9, pR0[0], pR0[1]],
      [5.3, pR1[0], pR1[1]],
      [5.7, pR1[0], pR1[1]],
      [T_EXP - 0.05, pTg[0], pTg[1]],
      [T_EXP + 0.5, pTg[0] + 80, pTg[1] + 120],
      [T_B - 0.05, pOv[0], pOv[1]],
      [8.5, pC[0], pC[1]],
      [9.1, pC[0], pC[1]],
      [10, 780, 760],
    ];
    const cu = curAt(t, keys);
    const pk = pressK(t);

    // hover backgrounds, and on the rail a tooltip beside whatever the cursor is on
    let tipAt: [string, string, number] | null = null;
    NAV.forEach((r, i) => {
      const e = rows[i].e;
      const on = inside(cu, e);
      rows[i].hover.style.opacity = on ? "1" : "0";
      if (on && c > 0.95) tipAt = [r.label, r.tip, stageXY(e, 0, 0)[1] + 4];
    });
    QUEUE.forEach((job, i) => {
      const ring = queue[i].ring;
      if (c > 0.95 && inside(cu, ring)) tipAt = [job.name, job.phase + " · " + mmss(job.secs - t), stageXY(ring, 0, 0)[1] + 4];
    });
    const shown = tipAt as [string, string, number] | null;
    if (shown) {
      tipName.textContent = shown[0];
      tipNote.textContent = shown[1];
      tip.style.opacity = "1";
      tip.style.left = L + W + 12 + "px";
      tip.style.top = shown[2] + "px";
    } else tip.style.opacity = "0";
    cursor.style.transform = `translate(${(cu[0] - 4).toFixed(2)}px,${(cu[1] - 2).toFixed(2)}px) scale(${(1 - 0.12 * pk).toFixed(3)})`;
  };
}
