import type { CSSProperties, ReactNode } from "react";

/** one small line mark per channel, drawn in the current ink colour */
const ICONS: Record<string, ReactNode> = {
  law: (
    <>
      <path d="M10 3.6v11.6M6.4 15.2h7.2M4 6.6h12" />
      <path d="M4 6.6 2.2 10.4a2.4 2.4 0 0 0 3.6 0zM16 6.6l-1.8 3.8a2.4 2.4 0 0 0 3.6 0z" />
    </>
  ),
  edge: (
    <>
      <rect x="6.6" y="2.8" width="6.8" height="14.4" rx="1.8" />
      <path d="M9 14.8h2M4 8h2.2M4 12h2.2M13.8 8H16M13.8 12H16" />
    </>
  ),
  geo: (
    <>
      <circle cx="10" cy="10" r="6.4" />
      <path d="M3.6 10h12.8M10 3.6c1.8 1.8 2.7 4 2.7 6.4s-.9 4.6-2.7 6.4c-1.8-1.8-2.7-4-2.7-6.4S8.2 5.4 10 3.6z" />
    </>
  ),
  model: (
    <>
      <path d="M10 2.8l6 3.4v7.6l-6 3.4-6-3.4V6.2z" />
      <path d="M4 6.2l6 3.4 6-3.4M10 9.6v7.6" />
    </>
  ),
  fund: (
    <>
      <path d="M3.2 14.8l4.2-4.2 2.6 2.6 6.4-7" />
      <path d="M12.6 6.2h3.8v3.8M3.2 17h13.6" />
    </>
  ),
  product: (
    <>
      <rect x="3.2" y="3.2" width="5.6" height="5.6" rx="1.4" />
      <rect x="11.2" y="3.2" width="5.6" height="5.6" rx="1.4" />
      <rect x="3.2" y="11.2" width="5.6" height="5.6" rx="1.4" />
      <rect x="11.2" y="11.2" width="5.6" height="5.6" rx="1.4" />
    </>
  ),
};

export function ChannelIcon({ id, className, style }: { id: string; className?: string; style?: CSSProperties }) {
  return (
    <svg
      viewBox="0 0 20 20"
      width="14"
      height="14"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={className}
      style={style}
      aria-hidden
    >
      {ICONS[id] ?? ICONS.product}
    </svg>
  );
}
