/** The line icons (20 × 20, 1.5 stroke, round caps and joins), drawn in the given colour */
import type { ReactNode, SVGProps } from "react";

export type Glyph = "daily" | "ov" | "ch" | "src" | "push" | "share" | "settings";

const GLYPHS: Record<Glyph, ReactNode> = {
  daily: (
    <>
      <rect x="3.5" y="3.5" width="13" height="13" rx="2.5" />
      <path d="M3.5 7.5h13M7 3.5v4M7 11h6M7 13.8h3.5" />
    </>
  ),
  ch: (
    <>
      <path d="M8 3.5 6.2 16.5M13.8 3.5l-1.8 13M3.5 7.5h13M3 12.5h13" />
    </>
  ),
  src: (
    <>
      <circle cx="6" cy="14" r="1.4" />
      <path d="M4.8 9.2a6 6 0 0 1 6 6M4.8 5a10.2 10.2 0 0 1 10.2 10.2" />
    </>
  ),
  push: (
    <>
      <path d="M17.2 3.2 3.4 9.1l5.1 2.1 2 5.2 6.7-13.2z" />
      <path d="M8.5 11.2 13.8 6" />
    </>
  ),
  ov: (
    <>
      <path d="M3 10a7 7 0 0 1 14 0" />
      <path d="M10 10l3.5-3" />
      <circle cx="10" cy="10" r="1.2" />
      <path d="M3 14h14" />
    </>
  ),
  share: (
    <>
      <circle cx="7" cy="7.5" r="2.5" />
      <circle cx="14" cy="8.5" r="2" />
      <path d="M2.5 16c.6-2.6 2.4-4 4.5-4s3.9 1.4 4.5 4M12 12.4c.6-.3 1.3-.4 2-.4 1.8 0 3.1 1.2 3.5 3.5" />
    </>
  ),
  settings: (
    <>
      <circle cx="10" cy="10" r="2.5" />
      <path d="M10 2.9v2.2M10 14.9v2.2M17.1 10h-2.2M5.1 10H2.9M15 5l-1.6 1.6M6.6 13.4 5 15M15 15l-1.6-1.6M6.6 6.6 5 5" />
      <circle cx="10" cy="10" r="6.2" opacity="0.45" />
    </>
  ),
};

type Props = Omit<SVGProps<SVGSVGElement>, "style"> & { glyph: Glyph; color?: string };

export function Icon({ glyph, color = "var(--ink-icon)", ...rest }: Props) {
  return (
    <svg
      viewBox="0 0 20 20"
      fill="none"
      style={{ stroke: color }}
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      {...rest}
    >
      {GLYPHS[glyph]}
    </svg>
  );
}
