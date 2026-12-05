import type { Ai } from "../../readerContent";
import s from "./ReaderViews.module.css";

/** The AI summary card: every view carries one, placed where that kind of page needs it */
export function AiSummary({ ai, id }: { ai: Ai; id?: string }) {
  if (!ai.points.length) return null;
  return (
    <aside className={s.ai} id={id} aria-label="AI 摘要">
      <div className={s.aiHead}>
        <i className={s.aiDot} aria-hidden />
        <span>AI 摘要</span>
        <em>{ai.foot ?? "由模型生成 · 仅供参考"}</em>
      </div>
      <ul>
        {ai.points.map((p) => (
          <li key={p}>{p}</li>
        ))}
      </ul>
    </aside>
  );
}
