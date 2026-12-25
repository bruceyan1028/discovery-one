/**
 * The app's sidebar, driven by the pointer: click the toggle to collapse it into the rail; hover rows and the rail's
 * rings for tooltips; click any row or nested roll to move the pill; the timers count down and the rings fill in real
 * time. The card stretches to the window's height, so the queue and the call to action are anchored to its bottom.
 */
import { INSIGHTS_GAP, NAV, QUEUE } from "../content";
import { clamp, eIO, eQ, lerp, mmss } from "./math";
import { PAL } from "./palette";
import { W_OPEN_APP, W_RAIL } from "./timeline";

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

type Spot = { kind: "nav" | "chsub" | "ins"; i: number };
type Rect = { x: number; y: number; w: number; h: number };

/** the app's rows carry their own y (the scripted demo keeps the original values) */
const navOpen = (i: number) => NAV[i].appY?.open ?? NAV[i].yOpen;
const navRail = (i: number) => NAV[i].appY?.rail ?? NAV[i].yRail;

export function createInteractive(stage: HTMLElement, opts: { reduced: boolean; collapsed?: boolean }) {
  const q = <T extends El = HTMLElement>(part: string, root: Element = stage) =>
    root.querySelector<T>(`[data-part="${part}"]`)!;
  const qa = <T extends El = HTMLElement>(part: string) => [...stage.querySelectorAll<T>(`[data-part="${part}"]`)];

  const side = q("side");
  const menuScroll = q("menuScroll");
  const menuContent = q("menuContent");
  const ghStar = q("ghStar");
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
    };
  });
  const chtree = q("chtree");
  const chevCh = q<SVGPathElement>("chev-ch");
  const card = q("card");
  const queue = QUEUE.map((_, i) => {
    const ring = q<SVGElement>(`ring-${i}`);
    const e = q(`job-${i}`);
    return { ring, arc: q<SVGCircleElement>("arc", ring), e, time: q("time", e) };
  });
  const cta = q("cta");
  const plus = q("plus");
  const tip = q("tip");
  const tipName = q("tipName");
  const tipNote = q("tipNote");

  const nowS = () => performance.now() / 1000;
  const t0 = nowS();
  const D_COL = opts.reduced ? 0.0001 : 0.7;
  const D_PILL = opts.reduced ? 0.0001 : 0.45;

  // Start at the final width so the article under the pointer stays put on first paint.
  let cTarget: 0 | 1 = opts.collapsed ? 1 : 0;
  let c: number = cTarget;
  let cSeg = { from: c, to: c, start: nowS() };
  let labelDir: 0 | 1 | -1 = 0;
  let labelStart = 0;

  const defaultRow = NAV.findIndex((n) => n.id === "daily");
  let active: Spot = { kind: "nav", i: defaultRow };
  /** which fold entry (by id) the pill sits on; the fold lists can shrink when subscriptions change */
  let activeSubId: string | null = null;
  const openPill: Rect = { x: 12, y: navOpen(defaultRow), w: W_OPEN_APP - 24, h: 40 };
  let pillSeg = {
    fx: openPill.x,
    fy: openPill.y,
    fw: openPill.w,
    fh: openPill.h,
    tx: openPill.x,
    ty: openPill.y,
    tw: openPill.w,
    th: openPill.h,
    start: nowS(),
  };

  // 频道's fold: closed at first; an open list pushes the menu under it down
  const chIdx = NAV.findIndex((n) => n.id === "ch");
  // 数据看板's sub-pages: a static branch, always listed while the sidebar is open
  const insIdx = NAV.findIndex((n) => n.id === "insights");
  const insRows = () => [...stage.querySelectorAll<HTMLElement>('[data-part="ins-sub"]')];
  const insTree = q("instree");
  const SUB_PITCH = 30;
  const SUB_H = 30;
  let chOpen = false;
  let chSeg = { from: 0, to: 0, start: nowS() };
  const foldOf = (seg: { from: number; to: number; start: number }, now: number) =>
    lerp(seg.from, seg.to, eIO((now - seg.start) / 0.32));
  const foldCh = () => foldOf(chSeg, nowS());

  /** the fold's current entries: re-read every time, because subscribing elsewhere adds and removes them */
  const foldRows = () => [...stage.querySelectorAll<HTMLElement>('[data-part="chsub"]')];

  /** an open fold packs the rows under it 40 px apart (the nested rolls are folded away), so the menu stays compact */
  const packAt = (i: number, now: number) => {
    const gap = foldOf(chSeg, now) * (foldRows().length * SUB_PITCH + 10);
    let y = navOpen(0);
    for (let k = 1; k <= i; k++) {
      y += 40;
      if (k - 1 === chIdx) y += gap;
      if (k - 1 === insIdx) y += INSIGHTS_GAP;
    }
    return y;
  };
  const foldAnyAt = (now: number) => foldOf(chSeg, now);
  const rowY = (i: number, now = nowS()) => lerp(navOpen(i), packAt(i, now), foldAnyAt(now));

  let hoverRow: number | null = null;
  let hoverRing: number | null = null;
  let hoverToggle = false;
  let plusHover = 0;
  let plusHoverOn = false;
  let plusPress = 0;
  let pressUntil = 0;

  let sideH = side.clientHeight;
  let starVisible = ghStar.offsetParent !== null;
  const ro = new ResizeObserver(() => {
    sideH = side.clientHeight;
    // the CSS hides the star on a very short viewport; reserve its space only when it is actually on screen
    starVisible = ghStar.offsetParent !== null;
  });
  ro.observe(side);

  /** where a row, a nested roll or a fold's entry sits while the sidebar is open */
  const openRect = (kind: Spot["kind"], i: number): Rect => {
    const now = nowS();
    if (kind === "nav") {
      return { x: 12, y: rowY(i, now), w: W_OPEN_APP - 24, h: 40 };
    }
    if (kind === "ins") {
      return { x: 48, y: rowY(insIdx, now) + 46 + i * SUB_PITCH, w: W_OPEN_APP - 64, h: SUB_H };
    }
    return { x: 48, y: rowY(chIdx, now) + 44 + i * SUB_PITCH, w: W_OPEN_APP - 64, h: SUB_H };
  };

  // The research route borrows the pill while the original board stays mounted.
  let previousSpot: Spot | undefined;
  const mark = (kind: Spot["kind"], i: number) => {
    // opening 数据看板 selects the page it is showing, so the branch marks the current one
    if (kind === "nav" && NAV[i]?.id === "insights") {
      const j = insRows().findIndex((r) => r.dataset.key === stage.dataset.insPage);
      if (j >= 0) {
        kind = "ins";
        i = j;
      }
    }
    active = { kind, i };
    rows.forEach(({ e }, index) => {
      if (kind === "nav" && index === i) e.setAttribute("aria-current", "page");
      else e.removeAttribute("aria-current");
    });
    activeSubId =
      kind === "chsub"
        ? (foldRows()[i]?.dataset.id ?? null)
        : kind === "ins"
          ? (insRows()[i]?.dataset.key ?? null)
          : null;
    const r = openRect(kind, i);
    pillSeg = {
      fx: openPill.x,
      fy: openPill.y,
      fw: openPill.w,
      fh: openPill.h,
      tx: r.x,
      ty: r.y,
      tw: r.w,
      th: r.h,
      start: nowS(),
    };
    return active;
  };
  const pick = (target: Spot["kind"], index: number) => {
    previousSpot = undefined;
    const { kind, i } = mark(target, index);
    if (kind === "chsub") {
      const id = foldRows()[i]?.dataset.id;
      if (id) window.dispatchEvent(new CustomEvent("discovery-one-channel", { detail: { id } }));
    } else if (kind === "ins") {
      const key = insRows()[i]?.dataset.key;
      if (key) window.dispatchEvent(new CustomEvent("discovery-one-insights", { detail: { key } }));
    } else {
      window.dispatchEvent(new CustomEvent("discovery-one-nav", { detail: { id: NAV[i].id } }));
    }
  };

  /** 频道's chevron and row open and close its theme list */
  const toggleCh = () => {
    chOpen = !chOpen;
    chSeg = { from: foldCh(), to: chOpen ? 1 : 0, start: nowS() };
  };

  /** collapse / expand: the width eases over 0.7 s, the labels fade (in one after another when expanding) */
  const collapseTo = (to: 0 | 1) => {
    const now = nowS();
    cSeg = { from: c, to, start: now };
    cTarget = to;
    labelDir = to === 1 ? 1 : -1;
    labelStart = now;
    toggle.setAttribute("aria-expanded", String(to === 0));
    toggle.setAttribute("aria-label", to ? "展开侧栏" : "收起侧栏");
    // the article column reacts: when the sidebar folds away, it settles at a wider default
    window.dispatchEvent(new CustomEvent("discovery-one-workbench", { detail: { collapsed: to === 1 } }));
  };
  const toggleSidebar = () => collapseTo(cTarget ? 0 : 1);

  /** clicking the article column narrows the sidebar to its rail (ArticleList fires this event) */
  const onCollapse = () => {
    if (cTarget !== 1) collapseTo(1);
  };
  addEventListener("discovery-one-collapse", onCollapse);
  /** coming back from a board-owned reader opens the sidebar again */
  const onExpand = () => {
    if (cTarget !== 0) collapseTo(0);
  };
  addEventListener("discovery-one-expand", onExpand);

  // pointer and keyboard wiring
  const offs: Array<() => void> = [];
  const listen = (el: EventTarget, type: string, fn: EventListener) => {
    el.addEventListener(type, fn);
    offs.push(() => el.removeEventListener(type, fn));
  };
  const keyActivate = (el: Element, fn: () => void) => {
    listen(el, "keydown", ((e: KeyboardEvent) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        fn();
      }
    }) as EventListener);
  };
  /** 频道 is a fold control: any click toggles its list; opening it also picks the board */
  const activateRow = (i: number) => {
    // Open the research route without replacing the selected article.
    if (import.meta.env.MODE !== "pages" && NAV[i].id === "ai") {
      if (matchMedia("(max-width: 760px)").matches) onCollapse();
      window.dispatchEvent(new Event("discovery-one-ai"));
      return;
    }
    if (NAV[i].id === "ch") {
      const wasOpen = chOpen;
      toggleCh();
      if (!wasOpen) pick("nav", i);
      return;
    }
    pick("nav", i);
  };
  rows.forEach((o, i) => {
    listen(o.e, "pointerenter", () => (hoverRow = i));
    listen(o.e, "pointerleave", () => {
      if (hoverRow === i) hoverRow = null;
    });
    listen(o.e, "click", () => activateRow(i));
    keyActivate(o.e, () => activateRow(i));
    o.e.setAttribute("role", "button");
    o.e.setAttribute("tabindex", "0");
    o.e.setAttribute("aria-label", NAV[i].label);
    if (i === defaultRow) o.e.setAttribute("aria-current", "page");
    o.e.style.cursor = "pointer";
  });
  /** on the rail, any blank spot of the card brings the sidebar back; the icons and rows keep their own jobs */
  listen(side, "click", ((e: MouseEvent) => {
    if (cTarget !== 1) return;
    const t = e.target as Element | null;
    if (!t) return;
    const own = t.closest(
      '[data-part="toggle"], [data-part="light"], [data-part="avatar"], [data-part^="row-"], [data-part="plus"], [data-part="cta"], [data-part="ring-0"], [data-part="ring-1"], [data-part="sub"], [data-part="chsub"], [data-part="ins-sub"]',
    );
    if (own) return;
    collapseTo(0);
  }) as EventListener);
  /** the fold entries come and go with the subscriptions: the click is read off the row itself, never an index */
  const pickFold = (target: Element | null) => {
    const el = target?.closest<HTMLElement>('[data-part="chsub"]');
    if (!el) return false;
    const i = foldRows().indexOf(el);
    if (i < 0) return true;
    pick("chsub", i);
    return true;
  };
  /** 数据看板's pages are read off the row's data-key, so the list can change */
  const pickIns = (target: Element | null) => {
    const el = target?.closest<HTMLElement>('[data-part="ins-sub"]');
    if (!el) return false;
    const i = insRows().indexOf(el);
    if (i < 0) return true;
    pick("ins", i);
    return true;
  };
  listen(side, "click", ((e: MouseEvent) => {
    if (cTarget === 1) return;
    if (!pickFold(e.target as Element | null)) pickIns(e.target as Element | null);
  }) as EventListener);
  listen(side, "keydown", ((e: KeyboardEvent) => {
    if (e.key !== "Enter" && e.key !== " ") return;
    const target = e.target as Element | null;
    const el = target?.closest('[data-part="chsub"], [data-part="ins-sub"]');
    if (!el) return;
    e.preventDefault();
    if (el.getAttribute("data-part") === "ins-sub") pickIns(el);
    else pickFold(el);
  }) as EventListener);
  queue.forEach((o, i) => {
    listen(o.ring, "pointerenter", () => (hoverRing = i));
    listen(o.ring, "pointerleave", () => {
      if (hoverRing === i) hoverRing = null;
    });
  });
  listen(toggle, "click", toggleSidebar);
  keyActivate(toggle, toggleSidebar);
  listen(toggle, "pointerenter", () => (hoverToggle = true));
  listen(toggle, "pointerleave", () => (hoverToggle = false));
  /** the avatar is the second door into 设置 */
  const settingsIdx = NAV.findIndex((n) => n.id === "settings");
  if (import.meta.env.MODE !== "pages" && settingsIdx >= 0) {
    listen(avatar, "click", () => pick("nav", settingsIdx));
    keyActivate(avatar, () => pick("nav", settingsIdx));
    avatar.setAttribute("role", "button");
    avatar.setAttribute("tabindex", "0");
    avatar.setAttribute("aria-label", "设置");
    avatar.style.cursor = "pointer";
  }
  toggle.setAttribute("role", "button");
  toggle.setAttribute("tabindex", "0");
  toggle.setAttribute("aria-label", cTarget ? "展开侧栏" : "收起侧栏");
  toggle.setAttribute("aria-expanded", String(cTarget === 0));
  if (plus) {
    listen(plus, "pointerenter", () => (plusHoverOn = true));
    listen(plus, "pointerleave", () => (plusHoverOn = false));
    listen(plus, "click", () => {
      pressUntil = nowS() + 0.16;
      plusPress = 1;
    });
    plus.setAttribute("role", "button");
    plus.setAttribute("tabindex", "0");
    plus.setAttribute("aria-label", "分享当前页面");
    plus.style.cursor = "pointer";
  }

  /** put the tooltip 12 px right of the sidebar, level with the hovered node */
  const placeTip = (label: string, note: string, r: DOMRect) => {
    const sr = stage.getBoundingClientRect();
    const sr2 = side.getBoundingClientRect();
    tipName.textContent = label;
    tipNote.textContent = note;
    tip.style.opacity = "1";
    tip.style.left = (sr2.right - sr.left + 12).toFixed(1) + "px";
    tip.style.top = (r.top - sr.top + 4).toFixed(1) + "px";
  };

  const layout = (now: number, dt: number) => {
    const kc = eIO((now - cSeg.start) / D_COL);
    c = lerp(cSeg.from, cSeg.to, kc);
    if (labelDir !== 0 && now - labelStart > 1.6) labelDir = 0;

    const kp = eQ((now - pillSeg.start) / D_PILL);
    openPill.x = lerp(pillSeg.fx, pillSeg.tx, kp);
    openPill.y = lerp(pillSeg.fy, pillSeg.ty, kp);
    openPill.w = lerp(pillSeg.fw, pillSeg.tw, kp);
    openPill.h = lerp(pillSeg.fh, pillSeg.th, kp);

    plusHover += ((plusHoverOn ? 1 : 0) - plusHover) * clamp(dt * 10);
    plusPress = now < pressUntil ? 1 : Math.max(0, plusPress - dt * 8);

    const H = sideH || side.clientHeight || 880;
    const elapsed = now - t0;
    const W = Math.round(lerp(W_OPEN_APP, W_RAIL, c));
    side.style.width = W + "px";

    // the fold: an open list pushes the menu under it down; the nested rolls fold away while it is out
    const foldChV = foldOf(chSeg, now);
    const foldAny = foldChV;
    const chRows = foldRows();
    const packed: number[] = [navOpen(0)];
    for (let k = 1; k < NAV.length; k++) {
      let y = packed[k - 1] + 40;
      if (k - 1 === chIdx) y += foldChV * (chRows.length * SUB_PITCH + 10);
      if (k - 1 === insIdx) y += INSIGHTS_GAP;
      packed[k] = y;
    }
    const yOf = (i: number) => lerp(navOpen(i), packed[i], foldAny);

    // the "+" and the call to action keep to the card's bottom; on shorter windows the queue slides up to meet them
    const openPlus = Math.max(H - 124, 596);
    const openCta = openPlus + 60;
    const tail = insIdx === NAV.length - 1 ? INSIGHTS_GAP : 0;
    const lastRowEnd = Math.max(...NAV.map((_, i) => yOf(i))) + 40 + tail;
    // The scroll layer follows the rows as they fold onto the rail, so its
    // height (and the footer link pinned to its bottom) stays continuous.
    const visualLastRowEnd = Math.max(...NAV.map((_, i) => lerp(yOf(i), navRail(i), c))) + 40 + tail * (1 - c);
    const footerSpace = starVisible ? 16 + 34 + 12 : 18;
    const menuHeight = Math.max(H, visualLastRowEnd + footerSpace);
    if (Math.abs(menuHeight - menuContent.clientHeight) > 0.5) {
      menuContent.style.bottom = "auto";
      menuContent.style.height = menuHeight + "px";
    }
    const menuOverflow = menuHeight > H + 0.5;
    const overflowState = menuOverflow ? "true" : "false";
    if (menuScroll.dataset.overflow !== overflowState) {
      menuScroll.dataset.overflow = overflowState;
      if (!menuOverflow) menuScroll.scrollTop = 0;
    }
    // collapsing the sidebar puts the rows back on the rail; start at the top so
    // the expanded scroll offset cannot carry over into the rail layout
    if (c > 0.02 && menuScroll.scrollTop !== 0) menuScroll.scrollTop = 0;
    const openCard = Math.max(lastRowEnd + 16, Math.min(560, openPlus - 12 - 132));
    const openHead2 = openCard - 16;
    const openPerf2 = Math.max(openCard - 40, 512);
    // the perforation strip between the menu and the queue only shows when it fits there
    const perfA = clamp((openCard - lastRowEnd - 18) / 12);
    // a short window has no room for the lab queue under the menu: it fades out rather than overlap
    const qOn = clamp((openPlus - 12 - openCard - 96) / 24);
    const railPlus = Math.max(H - 68, 628);

    const lab = (i: number) => {
      if (labelDir === 1) return 1 - clamp((now - labelStart) / 0.22);
      if (labelDir === -1) return clamp((now - labelStart - 0.28 - 0.045 * i) / 0.3);
      return cTarget === 1 ? 0 : 1;
    };

    // the top: window lights, avatar and greeting, the collapse toggle, two perforation strips, section heads
    lights.forEach((e, i) => (e.style.left = lerp(22 + i * 24, 15 + i * 18, c) + "px"));
    P(avatar, lerp(20, 22, c), 56);
    fade(hello, lab(0));
    hello.style.left = "76px";
    P(toggle, lerp(W - 48, 30, c), lerp(64, 116, c));
    chev.setAttribute("transform", c > 0.5 ? "rotate(180 7 7)" : "");
    toggle.style.background = hoverToggle ? "var(--hover)" : "var(--key)";
    P(perfs[0], 20, lerp(120, 164, c), W - 40);
    P(perfs[1], 20, lerp(openPerf2, 488, c), W - 40);
    // the lower strip fades out when a short window pushes it into the menu
    perfs[1].style.opacity = String(Math.min(1, perfA + c * 2));
    P(menuHead, 20, 136);
    fade(menuHead, lab(1));
    P(queueHead, 20, lerp(openHead2, 500, c));
    fade(queueHead, lab(7) * (c > 0.5 ? 1 : qOn));
    queueNote.style.left = W - 54 - queueNote.offsetWidth + "px";

    // the menu: rows, icons, labels; hovering lights a row, the active one keeps the ink label
    const iw = W - 24;
    const icL = lerp(14, (W_RAIL - 24) / 2 - 10, c);
    NAV.forEach((_, i) => {
      const o = rows[i];
      const on = active.kind === "nav" && active.i === i;
      P(o.e, 12, lerp(yOf(i), navRail(i), c), iw);
      o.icon.style.left = icL + "px";
      o.label.style.left = "46px";
      o.label.style.color = on ? "var(--ink-hi)" : "var(--ink-row)";
      fade(o.label, lab(2 + i * 0.6));
      o.right.style.right = "12px";
      fade(o.right, lab(2.3 + i * 0.6));
      o.hover.style.opacity = hoverRow === i && !on ? "1" : "0";
    });

    // 频道's fold: the branch line at its left and the entries, all fading with the fold
    const layoutFold = (items: El[], treeEl: El, anchor: number, fold: number) => {
      const top = yOf(anchor) + 42;
      const on = fold * (1 - clamp(c / 0.35));
      P(treeEl, 36, top + 4, null, items.length * SUB_PITCH);
      fade(treeEl, on);
      items.forEach((e, i) => {
        P(e, 48, top + 4 + i * SUB_PITCH, W - 64, SUB_H);
        fade(e, on);
        const usable = fold > 0.6 && c < 0.5;
        e.style.pointerEvents = usable ? "" : "none";
        e.setAttribute("tabindex", usable ? "0" : "-1");
        e.setAttribute("role", "button");
        e.style.cursor = "pointer";
        const label = e.dataset.label ?? "";
        if (e.getAttribute("aria-label") !== label) e.setAttribute("aria-label", label);
        if (active.kind === "chsub" && activeSubId && e.dataset.id === activeSubId) e.setAttribute("data-on", "");
        else e.removeAttribute("data-on");
      });
    };
    layoutFold(chRows, chtree, chIdx, foldChV);
    chevCh.setAttribute("transform", chOpen ? "rotate(180 8 8)" : "");

    // 数据看板's pages: a fixed branch under its row; they fade away with the rail
    const insOn = 1 - clamp(c / 0.3);
    const insTop = yOf(insIdx) + 46;
    const insItems = insRows();
    P(insTree, 42, insTop + 2, null, Math.max(0, insItems.length * SUB_PITCH - 8));
    fade(insTree, insOn * 0.9);
    insItems.forEach((e, i) => {
      P(e, 48, insTop + i * SUB_PITCH, W - 64, SUB_H);
      fade(e, insOn);
      const usable = c < 0.4;
      e.style.pointerEvents = usable ? "" : "none";
      e.setAttribute("tabindex", usable ? "0" : "-1");
      e.setAttribute("role", "button");
      const label = e.dataset.label ?? "";
      if (e.getAttribute("aria-label") !== label) e.setAttribute("aria-label", label);
      if (active.kind === "ins" && activeSubId && e.dataset.key === activeSubId) e.setAttribute("data-on", "");
      else e.removeAttribute("data-on");
    });

    // the active pill: where the selection sits, folding onto the rail; a folded-away list leaves it on its row
    const yRailActive =
      active.kind === "nav"
        ? navRail(active.i)
        : active.kind === "ins"
          ? navRail(insIdx)
          : navRail(chIdx);
    const subLive = (fold: number) => {
      const idx = chRows.findIndex((r) => r.dataset.id === activeSubId);
      return idx >= 0 ? lerp(yOf(chIdx) + 44 + idx * SUB_PITCH, yOf(chIdx), 1 - fold) : yOf(chIdx);
    };
    const insLive = () => {
      const idx = insItems.findIndex((r) => r.dataset.key === activeSubId);
      return idx >= 0 ? insTop + idx * SUB_PITCH : yOf(insIdx);
    };
    const liveY =
      active.kind === "nav"
        ? yOf(active.i)
        : active.kind === "ins"
          ? insLive()
          : subLive(foldChV);
    const py = lerp(openPill.y + (liveY - pillSeg.ty), yRailActive, c);
    const ph = lerp(openPill.h, 40, c);
    P(pill, lerp(openPill.x, 20, c), py, lerp(openPill.w, 48, c), ph);
    P(bar, 0, py + ph / 2 - 10);

    // the lab queue: the card fades, each roll becomes a progress ring on the rail; the timers count down
    // when there is no room under the expanded menu, remove the queue from layout as well as paint so its
    // off-screen boxes do not grow the menu's scroll height
    const queueDisplay = qOn > 0.001 || c > 0.5 ? "" : "none";
    P(card, 12, lerp(openCard, 432, c), iw, Math.max(0, lerp(openPlus - 12 - openCard, 88, c)));
    card.style.display = queueDisplay;
    card.style.opacity = String((1 - clamp(c / 0.6)) * (c > 0.5 ? 1 : qOn));
    QUEUE.forEach((job, i) => {
      const o = queue[i];
      const sz = lerp(36, 40, c);
      P(o.ring, 24, lerp(openCard + 14 + i * 58, 544 + i * 44, c), sz, sz);
      o.ring.style.display = queueDisplay;
      const done = Math.min(1, job.done + elapsed * 0.004);
      o.arc.setAttribute("stroke-dasharray", `${(100.5 * done).toFixed(1)} 100.5`);
      P(o.e, 72, lerp(openCard + 14 + i * 58, 544 + i * 44, c), W - 96);
      o.e.style.display = queueDisplay;
      fade(o.e, lab(8 + i * 0.6) * (c > 0.5 ? 1 : qOn));
      o.ring.style.opacity = String(c > 0.5 ? 1 : qOn);
      if (o.time.dataset.static === undefined) {
        const txt = mmss(job.secs - elapsed);
        if (o.time.textContent !== txt) o.time.textContent = txt;
      }
    });

    // the call to action is gone from the app: keep the frame harmless when it is not there
    if (plus && cta) {
      P(plus, lerp(W / 2 - 24, 20, c), lerp(openPlus, railPlus, c));
      plus.style.boxShadow = PAL.ctaShadow((0.14 + 0.1 * plusHover).toFixed(3), (20 * plusHover).toFixed(0), (0.12 * plusHover).toFixed(3));
      plus.style.background = PAL.ctaFill((0.1 + 0.06 * plusHover).toFixed(3));
      plus.style.transform = `scale(${(1 - 0.06 * plusPress).toFixed(3)})`;
      P(cta, 12, lerp(openCta, 816, c), iw);
      fade(cta, lab(10));
    }

    // on the rail, a tooltip beside whatever the pointer is on
    if (c > 0.95) {
      if (hoverRow != null) {
        placeTip(NAV[hoverRow].label, NAV[hoverRow].tip, rows[hoverRow].e.getBoundingClientRect());
      } else if (hoverRing != null) {
        const job = QUEUE[hoverRing];
        placeTip(job.name, job.phase + " · " + mmss(job.secs - elapsed), queue[hoverRing].ring.getBoundingClientRect());
      } else tip.style.opacity = "0";
    } else tip.style.opacity = "0";
  };

  let last = nowS();
  layout(last, 0);
  let raf = 0;
  const loop = () => {
    const now = nowS();
    const dt = Math.min(0.1, now - last);
    last = now;
    layout(now, dt);
    raf = requestAnimationFrame(loop);
  };
  raf = requestAnimationFrame(loop);

  return {
    setResearchPage(open: boolean) {
      if (open && !previousSpot) {
        previousSpot = active;
        mark("nav", NAV.findIndex((row) => row.id === "ai"));
      } else if (!open && previousSpot) {
        mark(previousSpot.kind, previousSpot.i);
        previousSpot = undefined;
      }
    },
    selectBoard(id: string) {
      const index = NAV.findIndex((row) => row.id === id);
      if (index >= 0) pick("nav", index);
    },
    selectInsight(key: string) {
      const index = insRows().findIndex((row) => row.dataset.key === key);
      if (index >= 0) pick("ins", index);
    },
    dispose() {
      cancelAnimationFrame(raf);
      ro.disconnect();
      removeEventListener("discovery-one-collapse", onCollapse);
      removeEventListener("discovery-one-expand", onExpand);
      offs.forEach((f) => f());
    },
  };
}
