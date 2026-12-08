/** The colours the frame mixes each moment. They follow the theme: call setDark() when the theme changes. */

let dark = false;
export const setDark = (d: boolean) => {
  dark = d;
};

/** the ink as r,g,b for alpha mixes: #111111 on light, #f2f2f3 on dark (keep equal to --ink) */
export const ink = () => (dark ? "242,242,243" : "17,17,17");

export const PAL = {
  /** a nested roll's label: grey, ink when active (alpha 0.5 → 1 maps to 0.6 → 1) */
  subLabel: (a: string) => `rgba(${ink()},${(0.2 + 0.8 * Number(a)).toFixed(3)})`,
  /** the "+" button lifts while the cursor rests on it: a soft shadow, no glow */
  ctaShadow: (_rim: string, glow: string, alpha: string) =>
    `0 ${(Number(glow) * 0.5).toFixed(1)}px ${glow}px -6px rgba(${dark ? "0,0,0" : "20,20,30"},${(Number(alpha) * 3).toFixed(3)})`,
  /** the "+" fill: ink lightening on hover (light), or off-white brightening to white (dark) */
  ctaFill: (a: string) => {
    const k = Math.min(1, Math.max(0, (Number(a) - 0.1) / 0.06));
    if (dark) {
      const c = Math.round(243 + 12 * k);
      return `rgb(${c},${c},${Math.round(244 + 11 * k)})`;
    }
    const c = Math.round(17 + 41 * k);
    return `rgb(${c},${c},${Math.round(17 + 45 * k)})`;
  },
  /** the thin line on the floor, breathing once a loop */
  ring: (a: string) => `inset 0 0 0 1px rgba(${ink()},${(Number(a) * (dark ? 0.12 : 0.38)).toFixed(3)})`,
};
