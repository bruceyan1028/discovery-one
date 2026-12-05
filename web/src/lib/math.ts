/** Small maths: clamp, lerp, the two easings and the mm:ss countdown */

export const clamp = (x: number, a = 0, b = 1) => Math.max(a, Math.min(b, x));
export const lerp = (a: number, b: number, k: number) => a + (b - a) * k;

/** cubic ease in-out */
export const eIO = (x: number) => {
  x = clamp(x);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
};
/** quintic ease out */
export const eQ = (x: number) => 1 - Math.pow(1 - clamp(x), 5);

/** seconds → "mm:ss" */
export const mmss = (s: number) => {
  s = Math.max(0, Math.round(s));
  return String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
};
