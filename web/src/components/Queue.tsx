import { QUEUE } from "../content";
import s from "./Queue.module.css";

/** The lab queue: a card, and per roll a progress ring (the frame sets its arc) and the name, stock, timer, phase */
export function Queue() {
  return (
    <>
      <div className={s.card} data-part="card" />
      {QUEUE.map((job, i) => [
        <svg className={s.ring} viewBox="0 0 40 40" data-part={`ring-${i}`} key={`r${i}`}>
          <circle cx="20" cy="20" r="16" fill="none" style={{ stroke: "var(--ring-track)" }} strokeWidth="3" />
          <circle
            cx="20"
            cy="20"
            r="16"
            fill="none"
            style={{ stroke: i === 1 ? "var(--ring-ink)" : job.ring }}
            strokeWidth="3"
            strokeLinecap="round"
            transform="rotate(-90 20 20)"
            strokeDasharray="0 100.5"
            data-part="arc"
          />
          <g transform="translate(10 10)">
            <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="var(--ink-link)" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              <path d="M8 3h4M9 3v5l-4 7a1.5 1.5 0 0 0 1.3 2.2h7.4A1.5 1.5 0 0 0 15 15l-4-7V3" />
            </svg>
          </g>
        </svg>,
        <div className={s.job} data-part={`job-${i}`} key={`j${i}`}>
          <div className={s.name}>{job.name}</div>
          <div className={s.stock}>{job.stock}</div>
          <div className={s.time} data-part="time" />
          <div className={s.phase}>{job.phase}</div>
        </div>,
      ])}
    </>
  );
}
