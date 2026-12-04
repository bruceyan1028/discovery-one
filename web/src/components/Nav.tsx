import type { ReactNode } from "react";
import { NAV, type NavId, type NavRow, TEXT } from "../content";
import { Icon } from "./Icon";
import s from "./Nav.module.css";

/** What sits at each row's right: the shared faces */
const RIGHT: Record<NavId, ReactNode> = {
  daily: null,
  ov: null,
  src: null,
  push: null,
  settings: null,
  ch: (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      fill="none"
      style={{ stroke: "var(--ink-chev)" }}
      strokeWidth="1.5"
      strokeLinecap="round"
      data-part="chev-ch-wrap"
    >
      <path d="M4 6l4 4 4-4" data-part="chev-ch" />
    </svg>
  ),
  share: (
    <span className={s.faces}>
      {TEXT.shared.map((f) => (
        <i key={f}>{f}</i>
      ))}
    </span>
  ),
};

/** The menu: the active pill and the rows (icon, label, right) */
export function Nav({ rows = NAV }: { rows?: NavRow[] }) {
  return (
    <>
      <div className={s.pill} data-part="pill" />
      {rows.map((r) => (
        <div className={s.row} data-part={`row-${r.id}`} key={r.id}>
          <div className={s.hover} data-part="hover" />
          <Icon glyph={r.id} className={s.icon} data-part="icon" />
          <div className={s.label} data-part="label">
            {r.label}
          </div>
          <div className={s.right} data-part="right">
            {RIGHT[r.id]}
          </div>
        </div>
      ))}
    </>
  );
}
