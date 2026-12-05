import { useEffect, useState } from "react";
import { getAdminToken, needsToken, setAdminToken } from "../lib/api";
import { loadDependencies, saveDependencies, type DependencyGroup } from "../settings";
import s from "./SystemConfig.module.css";

/** what the panel lists when the page is served without the API (static site) */
const STATIC_GROUPS: DependencyGroup[] = [
  {
    label: "采集与检索",
    items: [
      { key: "jina_base", label: "Jina 基础地址", secret: false, placeholder: "https://r.jina.ai", set: false, value: "", masked: "" },
      { key: "jina_api_key", label: "Jina API Key", secret: true, placeholder: "", set: false, value: "", masked: "" },
      { key: "x_api_base", label: "X API 地址", secret: false, placeholder: "https://api.x.com/2", set: false, value: "", masked: "" },
      { key: "x_bearer_token", label: "X Bearer Token", secret: true, placeholder: "", set: false, value: "", masked: "" },
      { key: "youtube_api_key", label: "YouTube API Key", secret: true, placeholder: "", set: false, value: "", masked: "" },
    ],
  },
  {
    label: "行情",
    items: [
      { key: "stock_api_base", label: "股票行情接口", secret: false, placeholder: "https://qt.gtimg.cn", set: false, value: "", masked: "" },
      { key: "stock_api_key", label: "行情接口 Key（可选）", secret: true, placeholder: "", set: false, value: "", masked: "" },
    ],
  },
];

/** 系统配置: the keys the pipeline needs (Jina / X / YouTube / 行情) and the server's model API */
export function SystemConfig() {
  const [groups, setGroups] = useState<DependencyGroup[] | null>(null);
  const [editing, setEditing] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [noteError, setNoteError] = useState(false);
  const [tokenNeeded, setTokenNeeded] = useState(false);
  const [tokenDraft, setTokenDraft] = useState(getAdminToken());
  const [offline, setOffline] = useState(false);

  const reload = async () => {
    try {
      const data = await loadDependencies();
      setGroups(data.groups);
      setOffline(false);
      setTokenNeeded(false);
    } catch (err) {
      if (needsToken(err)) setTokenNeeded(true);
      else {
        setOffline(true);
        if (!(err instanceof Error && err.message.includes("无法连接"))) {
          setNote(err instanceof Error ? err.message : "读取失败");
          setNoteError(true);
        }
      }
    }
  };

  useEffect(() => {
    void reload();
  }, []);

  const saveField = async (key: string, label: string) => {
    if (!(key in editing)) return;
    const value = editing[key] ?? "";
    setBusy(key);
    setNote("");
    setNoteError(false);
    try {
      const data = await saveDependencies({ [key]: value });
      setGroups(data.groups);
      setEditing((m) => {
        const next = { ...m };
        delete next[key];
        return next;
      });
      setNote(value ? `${label} 已保存，采集会立即使用新值` : `${label} 保持不变（空值不会覆盖已保存的密钥）`);
    } catch (err) {
      if (needsToken(err)) setTokenNeeded(true);
      else {
        setNote(err instanceof Error ? err.message : "保存失败");
        setNoteError(true);
      }
    } finally {
      setBusy(null);
    }
  };

  const applyToken = () => {
    setAdminToken(tokenDraft);
    setTokenNeeded(false);
    void reload();
  };

  const firstRunNeeded =
    groups?.flatMap((g) => g.items).filter((i) => i.secret).map((i) => i.key) ?? [];

  return (
    <div className={s.wrap}>
      <p className={s.intro}>
        第一次配置时，把下面这些依赖补齐：采集需要 Jina / X / YouTube 的凭据，AI 概念股的行情接口也在这里；模型 API 在「模型与链路」页配置。保存后立即生效，无需重启。
      </p>

      {tokenNeeded && (
        <div className={s.tokenRow}>
          <span>写操作需要管理令牌（本机 demo 通常免填；Docker/远程时见 data/admin_token）：</span>
          <input
            type="password"
            className={s.tokenInput}
            value={tokenDraft}
            placeholder="粘贴管理令牌"
            onChange={(e) => setTokenDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") applyToken();
            }}
          />
          <button type="button" className={s.saveBtn} onClick={applyToken}>
            保存
          </button>
        </div>
      )}

      {offline && (
        <div className={s.offline}>
          <span>
            未连接本地 API：当前是静态页面，配置无法保存。请用 <code>make api</code> 启动服务后访问
            http://localhost:8080/app/ （Docker 用 API 端口），再来这里填写。
          </span>
          <button type="button" className={s.saveBtn} onClick={() => void reload()}>
            重试
          </button>
        </div>
      )}

      {!groups && !offline ? (
        <p className={s.note}>正在读取依赖配置…</p>
      ) : (
        (groups ?? STATIC_GROUPS).map((group) => (
          <article key={group.label} className={s.card}>
            <header className={s.cardHead}>{group.label}</header>
            <div className={s.rows}>
              {group.items.map((item) => {
                const isEditing = item.key in editing;
                const shown = item.secret ? item.masked : item.value;
                return (
                  <div key={item.key} className={s.row}>
                    <span className={s.label}>{item.label}</span>
                    {isEditing ? (
                      <input
                        className={s.input}
                        type={item.secret ? "password" : "text"}
                        placeholder={item.secret && item.set ? "留空保持不变" : item.placeholder}
                        value={editing[item.key]}
                        onChange={(e) => setEditing((m) => ({ ...m, [item.key]: e.target.value }))}
                        onKeyDown={(e) => {
                          if (e.key === "Enter") void saveField(item.key, item.label);
                          if (e.key === "Escape") {
                            setEditing((m) => {
                              const next = { ...m };
                              delete next[item.key];
                              return next;
                            });
                          }
                        }}
                      />
                    ) : (
                      <code className={s.value}>{shown || "未配置"}</code>
                    )}
                    <span className={s.actions}>
                      {isEditing ? (
                        <button type="button" className={s.saveBtn} disabled={busy === item.key} onClick={() => void saveField(item.key, item.label)}>
                          {busy === item.key ? "…" : "保存"}
                        </button>
                      ) : (
                        <button
                          type="button"
                          className={s.editBtn}
                          disabled={offline}
                          title={offline ? "未连接本地 API，无法保存" : undefined}
                          onClick={() => setEditing((m) => ({ ...m, [item.key]: "" }))}
                        >
                          编辑
                        </button>
                      )}
                    </span>
                  </div>
                );
              })}
            </div>
          </article>
        ))
      )}

      {note && <p className={noteError ? `${s.note} ${s.noteError}` : s.note}>{note}</p>}
      <p className={s.note}>已配置 {firstRunNeeded.filter((k) => groups?.some((g) => g.items.some((i) => i.key === k && i.set))).length} / {firstRunNeeded.length} 项密钥。</p>
    </div>
  );
}
