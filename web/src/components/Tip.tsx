import s from "./Tip.module.css";

/** The rail's tooltip: a name and a dim note, beside whatever the cursor is on (the frame fills and places it) */
export function Tip() {
  return (
    <div className={s.tip} data-part="tip">
      <span data-part="tipName" />
      <span className={s.note} data-part="tipNote" />
    </div>
  );
}
