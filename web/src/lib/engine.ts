/**
 * Runs the piece: fits the 1080 × 1080 stage to the window, plays the 10-s loop on the real clock (a click on the
 * stage or Space pauses it) and exposes the recorder hooks: ?rec stops the autoplay, window.__render(t) draws moment t
 * (a pure function of t), window.__ready resolves when the fonts are in, window.__LOOP = 10. Reduced motion: no loop,
 * one still moment (STILL_T). A theme change redraws the current moment, so a paused page follows it too.
 */
import { fontsIn } from "./fonts";
import { createFrame } from "./frame";
import { LOOP, STAGE } from "./timeline";

declare global {
  interface Window {
    __render?: (t: number) => void;
    __ready?: Promise<boolean>;
    __LOOP?: number;
  }
}

/** The still for reduced motion: on the rail, the cursor on the first ring, its tooltip up */
export const STILL_T = 4.6;

export function createEngine(stage: HTMLElement, opts: { rec: boolean; reduced: boolean }) {
  const frame = createFrame(stage);
  let shown = 0;
  const render = (t: number) => {
    shown = t;
    frame(t);
  };
  window.__render = render;
  window.__LOOP = LOOP;

  // the stage is centred and scaled as a whole to fit the window's shorter side
  const fit = () => {
    stage.style.transform = `translate(-50%,-50%) scale(${Math.min(innerWidth, innerHeight) / STAGE})`;
  };
  fit();
  addEventListener("resize", fit);

  let raf = 0;
  let disposed = false;
  let paused = false;
  let looping = false;
  let ready = false;
  const toggle = () => {
    paused = !paused;
  };
  const onKey = (e: KeyboardEvent) => {
    if (e.code === "Space") {
      toggle();
      e.preventDefault();
    }
  };
  const onTheme = () => {
    if (ready && !looping) frame(shown);
  };
  addEventListener("discovery-one-theme", onTheme);
  const fonts = fontsIn();

  if (!opts.rec && !opts.reduced) {
    stage.addEventListener("click", toggle);
    addEventListener("keydown", onKey);
    void fonts.then(() => {
      if (disposed) return;
      looping = true;
      let tp = 0;
      let last = performance.now();
      const loop = (now: number) => {
        if (disposed) return;
        const dt = (now - last) / 1000;
        last = now;
        if (!paused) tp += dt;
        render(tp);
        raf = requestAnimationFrame(loop);
      };
      raf = requestAnimationFrame(loop);
    });
  }
  window.__ready = fonts.then(() => {
    ready = true;
    if (!disposed && !looping) render(opts.reduced && !opts.rec ? STILL_T : shown);
    return true;
  });

  return {
    dispose() {
      disposed = true;
      cancelAnimationFrame(raf);
      removeEventListener("resize", fit);
      removeEventListener("keydown", onKey);
      removeEventListener("discovery-one-theme", onTheme);
      stage.removeEventListener("click", toggle);
    },
  };
}
