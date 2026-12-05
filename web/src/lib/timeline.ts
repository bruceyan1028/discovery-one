/**
 * The beats of the 10-s loop: the active roll moves to Scanned at 1.4 s, the sidebar collapses at 2.4 s, expands at
 * 6.2 s, and the active roll goes back to In the tank at 7.6 s. Widths are 320 px open and 88 px on the rail.
 */
import { clamp, eIO, lerp } from "./math";

export const LOOP = 10;
export const STAGE = 1080;
export const T_A = 1.4;
export const T_COL = 2.4;
export const T_EXP = 6.2;
export const T_B = 7.6;
export const W_OPEN = 320;
export const W_RAIL = 88;
/** the app's open width: a little narrower than the 10 s demo, so the reading view gets the difference */
export const W_OPEN_APP = 292;

/** how far the sidebar is collapsed (0 open, 1 rail) */
export const col = (t: number) => eIO((t - T_COL - 0.05) / 0.7) - eIO((t - T_EXP - 0.05) / 0.7);

/** a label's opacity: all fade out fast as it collapses, then fade in one after another (i) as it expands */
export const lab = (t: number, i: number) =>
  t < T_EXP ? 1 - clamp((t - T_COL) / 0.22) : clamp((t - T_EXP - 0.28 - i * 0.045) / 0.3);

/** the cursor's press on each click (0 … 1) */
export const pressK = (t: number) =>
  [T_A, T_COL, T_EXP, T_B].reduce((m, p) => Math.max(m, clamp(1 - Math.abs(t - p - 0.04) / 0.12)), 0);

export type Key = [number, number, number];

/** the cursor's position at t on a path of [time, x, y] keys, eased between them */
export function curAt(t: number, keys: Key[]): [number, number] {
  for (let i = 0; i < keys.length - 1; i++) {
    const a = keys[i];
    const b = keys[i + 1];
    if (t >= a[0] && t <= b[0]) {
      const k = eIO((t - a[0]) / (b[0] - a[0]));
      return [lerp(a[1], b[1], k), lerp(a[2], b[2], k)];
    }
  }
  return [keys[0][1], keys[0][2]];
}
