import s from "./Cursor.module.css";

/** The demo cursor: a white arrow with a dark edge; it shrinks a little on each click */
export function Cursor() {
  return (
    <svg className={s.cursor} viewBox="0 0 24 24" data-part="cursor">
      <path
        d="M4.5 2.5v16.2l4.1-3.9 2.7 6 2.9-1.3-2.7-5.9h5.7z"
        style={{ fill: "var(--cursor)", stroke: "var(--cursor-edge)" }}
        strokeWidth="1.4"
        strokeLinejoin="round"
      />
    </svg>
  );
}
