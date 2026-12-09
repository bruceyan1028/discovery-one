import { QUEUE } from "../content";
import s from "./Queue.module.css";

/** Live pipeline figures from the snapshot: what the board is built from and when it last ran */
export type PipelineStats = {
  signals: number;
  sources: number;
  channels: number;
  generatedAt: string;
  /** live collection database figures (dev): today's intake and a running job */
  today?: number;
  running?: boolean;
  lastWrite?: string | null;
};

const clock = (iso: string) => {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "—";
  return `${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
};

/** The pipeline card: per stage a progress ring (the frame sets its arc), the stage, its inputs and its count */
export function Queue({ stats }: { stats?: PipelineStats | null }) {
  const rows = stats
    ? [
        {
          name: QUEUE[0].name,
          stock: `${stats.sources} 个源 → ${stats.signals} 条信号`,
          time: stats.today ? `今日 +${stats.today}` : `${stats.signals} 条`,
          phase: stats.running ? "采集运行中" : "已入库",
        },
        {
          name: QUEUE[1].name,
          stock: `${stats.channels} 个频道 · 日报已生成`,
          time: clock(stats.generatedAt),
          phase: "已评分",
        },
      ]
    : QUEUE.map((job) => ({ name: job.name, stock: job.stock, time: "", phase: job.phase }));
  return (
    <>
      <div className={s.card} data-part="card" />
      {rows.map((job, i) => [
        <svg className={s.ring} viewBox="0 0 40 40" data-part={`ring-${i}`} key={`r${i}`}>
          <circle cx="20" cy="20" r="16" fill="none" style={{ stroke: "var(--ring-track)" }} strokeWidth="3" />
          <circle
            cx="20"
            cy="20"
            r="16"
            fill="none"
            style={{ stroke: i === 1 ? "var(--ring-ink)" : QUEUE[i].ring }}
            strokeWidth="3"
            strokeLinecap="round"
            transform="rotate(-90 20 20)"
            strokeDasharray="0 100.5"
            data-part="arc"
          />
          <g transform="translate(10 10)">
            <svg viewBox="0 0 20 20" width="20" height="20" fill="none" stroke="var(--ink-link)" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
              {i === 0 ? (
                <path d="M10 3v9m0 0 3.4-3.4M10 12 6.6 8.6M4 15.5h12" />
              ) : (
                <path d="M4 15.5h12M6.5 12l3-3 2.4 2.4 4-4.6" />
              )}
            </svg>
          </g>
        </svg>,
        <div className={s.job} data-part={`job-${i}`} key={`j${i}`}>
          <div className={s.name}>{job.name}</div>
          <div className={s.stock}>{job.stock}</div>
          <div className={s.time} data-part="time" data-static="">
            {job.time}
          </div>
          <div className={s.phase}>{job.phase}</div>
        </div>,
      ])}
    </>
  );
}
