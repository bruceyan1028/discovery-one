import { NAV } from "../content";
import s from "./BoardPlaceholder.module.css";

/** the board's name, from the nav row */
function labelOf(id: string) {
  return NAV.find((n) => n.id === id)?.label ?? "板块";
}

/** a quiet page for the boards that are not built yet, shaped like the reader card */
export function BoardPlaceholder({ id }: { id: string }) {
  const label = labelOf(id);
  return (
    <section className={s.board} aria-label={label}>
      <div className={s.inner}>
        <div className={s.kicker}>Discovery One · 板块</div>
        <h2>{label}</h2>
        <p>
          这个板块还在搭建中。目前开放的是「平台聚合」——把各平台的更新聚到一起，按来源挑选，
          并把 AI 摘要和原文放在同一处阅读。
        </p>
        <span className={s.hint}>
          <i />
          在左侧选择「平台聚合」回到聚合阅读
        </span>
      </div>
    </section>
  );
}
