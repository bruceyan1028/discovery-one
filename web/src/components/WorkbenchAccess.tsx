import type { Health } from "../lib/copilot";
import s from "./ResearchPanel.module.css";

export function WorkbenchAccess({ health }: { health: Health }) {
  if (!health.login_required) return null;
  return (
    <div className={s.access}>
      <a href="/api/auth/login" target="_blank" rel="noopener noreferrer">登录</a>
      <span>登录后回到这里即可提问，草稿会保留</span>
    </div>
  );
}
