import { useState } from "react";
import type { Health } from "../lib/copilot";
import { devHost, publicWorkbench } from "../lib/hosting";
import s from "./ResearchPanel.module.css";

type Props = {
  health: Health;
  busy: boolean;
  connected: boolean;
  onConnect: (code: string) => void;
};

export function WorkbenchAccess({ health, busy, connected, onConnect }: Props) {
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [key, setKey] = useState("");
  const [note, setNote] = useState("");
  const pages = publicWorkbench();
  if (!pages && !health.workbench) return null;

  async function pair() {
    setPending(true);
    setNote("");
    try {
      if (pages) {
        const res = await fetch(devHost + "/workbench/ai/check", {
          method: "POST",
          credentials: "omit",
          redirect: "error",
          headers: { Authorization: "Bearer " + key.trim() },
        });
        if (!res.ok) {
          setNote("连接码无效或已过期，请在 Dev 重新生成。");
          return;
        }
        onConnect(key.trim());
        setOpen(false);
        setKey("");
      } else {
        const res = await fetch("/workbench/ai/pair", { method: "POST", redirect: "error" });
        if (!res.ok) throw new Error();
        const { code } = await res.json();
        setKey(code);
        try {
          await navigator.clipboard.writeText(code);
          setNote("已复制，粘贴到 GitHub Pages 的「连接 Dev」。30 分钟有效，请勿分享。");
        } catch {
          setNote("请选中并复制连接码，30 分钟有效，请勿分享。");
        }
      }
    } catch {
      setNote(pages ? "无法连接 Dev，请检查内网连接和浏览器的本地网络权限。" : "生成失败，请检查飞书登录状态。");
    } finally {
      setPending(false);
    }
  }

  if (health.login_required)
    return (
      <div className={s.access}>
        <a href="/api/auth/login" target="_blank" rel="noopener noreferrer">飞书登录</a>
        <span>登录后回到这里即可提问，草稿会保留</span>
      </div>
    );
  if (!pages && !health.pairing) return null;
  const disabled = busy || pending;
  return (
    <div className={s.access}>
      {connected ? (
        <>
          <span>已连接 Dev · 使用站内模型</span>
          <button disabled={disabled} onClick={() => onConnect("")}>断开</button>
        </>
      ) : (
        <button disabled={disabled} onClick={() => { setOpen(!open); setKey(""); setNote(""); }}>
          {open ? "收起" : pages ? "连接 Dev" : "连接 GitHub Pages"}
        </button>
      )}
      {open && !connected && (
        <>
          {pages ? (
            <>
              <span>
                在 <a target="_blank" rel="noopener noreferrer" href={devHost + "/app/#/ai"}>Dev 对话页</a>
                登录后生成连接码。连接后提问和所选上下文将发往 Dev。
              </span>
              <input type="password" autoComplete="off" placeholder="粘贴临时连接码" aria-label="Dev 连接码"
                value={key} onChange={(e) => setKey(e.target.value)} />
            </>
          ) : (
            <span>授权 GitHub Pages 使用你的站内问答额度，有效期 30 分钟。重新生成会使旧码失效。</span>
          )}
          <button disabled={disabled || (pages && !/^[\w-]{43}$/.test(key.trim()))} onClick={pair}>
            {pending ? "处理中…" : pages ? "确认连接" : "生成并复制连接码"}
          </button>
          {!pages && key && (
            <input type="password" readOnly autoComplete="off" value={key} aria-label="临时连接码"
              onFocus={(e) => e.target.select()} />
          )}
          {note && <span role="status">{note}</span>}
        </>
      )}
    </div>
  );
}
