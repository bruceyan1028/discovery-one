import type { CSSProperties, ReactNode } from "react";

/** one small line mark per channel, drawn in the current ink colour */
const ICONS: Record<string, ReactNode> = {
  legal: (
    <>
      <path d="M10 3.6v11.6M6.4 15.2h7.2M4 6.6h12" />
      <path d="M4 6.6 2.2 10.4a2.4 2.4 0 0 0 3.6 0zM16 6.6l-1.8 3.8a2.4 2.4 0 0 0 3.6 0z" />
    </>
  ),
  country: (
    <>
      <circle cx="10" cy="10" r="6.4" />
      <path d="M3.6 10h12.8M10 3.6c1.8 1.8 2.7 4 2.7 6.4s-.9 4.6-2.7 6.4c-1.8-1.8-2.7-4-2.7-6.4S8.2 5.4 10 3.6z" />
    </>
  ),
  agents: (
    <>
      <rect x="3.2" y="3.2" width="5.6" height="5.6" rx="1.4" />
      <rect x="11.2" y="3.2" width="5.6" height="5.6" rx="1.4" />
      <rect x="3.2" y="11.2" width="5.6" height="5.6" rx="1.4" />
      <rect x="11.2" y="11.2" width="5.6" height="5.6" rx="1.4" />
    </>
  ),
  embodied: (
    <>
      <rect x="4.4" y="6" width="11.2" height="8.6" rx="2.2" />
      <path d="M10 3.2v2.8M7.6 9.6h.01M12.4 9.6h.01M8.2 12.2h3.6M1.8 9.4v3.2M18.2 9.4v3.2" />
    </>
  ),
  funding: (
    <>
      <path d="M3.2 14.8l4.2-4.2 2.6 2.6 6.4-7" />
      <path d="M12.6 6.2h3.8v3.8M3.2 17h13.6" />
    </>
  ),
  health: (
    <>
      <path d="M10 3.4v13.2M3.4 10h13.2" />
      <rect x="7.6" y="3.4" width="4.8" height="13.2" rx="1.2" opacity="0.35" />
      <rect x="3.4" y="7.6" width="13.2" height="4.8" rx="1.2" opacity="0.35" />
    </>
  ),
  law: (
    <>
      <path d="M10 3.6v11.6M6.4 15.2h7.2M4 6.6h12" />
      <path d="M4 6.6 2.2 10.4a2.4 2.4 0 0 0 3.6 0zM16 6.6l-1.8 3.8a2.4 2.4 0 0 0 3.6 0z" />
    </>
  ),
  geo: (
    <>
      <circle cx="10" cy="10" r="6.4" />
      <path d="M3.6 10h12.8M10 3.6c1.8 1.8 2.7 4 2.7 6.4s-.9 4.6-2.7 6.4c-1.8-1.8-2.7-4-2.7-6.4S8.2 5.4 10 3.6z" />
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

/** channels whose mark is a real avatar rather than a line icon */
const AVATARS: Record<string, string> = {
  jensen: "logos/channels/jensen-huang.png",
  deepseek: "logos/channels/deepseek.png",
};

export function ChannelIcon({ id, className, style }: { id: string; className?: string; style?: CSSProperties }) {
  const avatar = AVATARS[id];
  if (avatar) {
    return (
      <img
        src={avatar}
        alt=""
        width={14}
        height={14}
        className={className}
        style={{ borderRadius: "50%", objectFit: "cover", ...style }}
      />
    );
  }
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
