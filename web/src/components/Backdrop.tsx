import s from "./Backdrop.module.css";

/** The room: a soft floor light, a thin ring of light (it breathes, set by the frame), a dark pool inside it, grain */
export function Backdrop() {
  return (
    <>
      <div className={s.glow}>
        <i className={s.floor} />
        <i className={s.halo} data-part="halo" />
        <i className={s.pool} />
      </div>
      <div className={s.grain} />
    </>
  );
}
