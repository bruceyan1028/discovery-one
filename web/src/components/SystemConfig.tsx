import { useEffect, useState } from "react";
import { getAdminToken, needsToken, setAdminToken } from "../lib/api";
import {
  loadDependencies,
  loadServerModel,
  saveDependencies,
  saveServerModel,
  testServerModel,
  type DependencyGroup,
  type ServerModel,
} from "../settings";
import s from "./SystemConfig.module.css";

/** 系统配置: the keys the pipeline needs (Jina / X / YouTube / 行情) and the server's model API */
export function SystemConfig() {
  const [groups, setGroups] = useState<DependencyGroup[] | null>(null);
  const [editing, setEditing] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [noteError, setNoteError] = useState(false);
  const [tokenNeeded, setTokenNeeded] = useState(false);
  const [tokenDraft, setTokenDraft] = useState(getAdminToken());

  const [model, setModel] = useState<ServerModel | null>(null);
  const [draft, setDraft] = useState({ base_url: "", model: "", api_key: "" });
  const [modelBusy, setModelBusy] = useState<"idle" | "busy" | "ok" | "fail">("idle");
  const [modelNote, setModelNote] = useState("");

  const reload = async () => {
    try {
      const data = await loadDependencies();
      setGroups(data.groups);
      setTokenNeeded(false);
    } catch (err) {
      if (needsToken(err)) setTokenNeeded(true);
      else if (!(err instanceof Error && err.message.includes("无法连接"))) setNote(err instanceof Error ? err.message : "读取失败");
    }
  };

  useEffect(() => {
    void reload();
    void loadServerModel().then((m) => {
      if (!m) return;
      setModel(m);
      setDraft({ base_url: m.base_url, model: m.model, api_key: "" });
    });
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

  const saveModel = async () => {
    setModelBusy("busy");
    setModelNote("");
    try {
      const saved = await saveServerModel({
        provider: model?.provider ?? "",
        base_url: draft.base_url,
        model: draft.model,
        api_key: draft.api_key || undefined,
      });
      setModel(saved);
      setDraft((d) => ({ ...d, api_key: "" }));
      setModelBusy("ok");
      setModelNote(saved.enabled ? `服务端已切换到 ${saved.model}` : "已保存；缺 Key 或模型名时管线不会使用它");
    } catch (err) {
      setModelBusy("fail");
      if (needsToken(err)) setTokenNeeded(true);
      setModelNote(err instanceof Error ? err.message : "保存失败");
    }
  };

  const testModel = async () => {
    setModelBusy("busy");
    setModelNote("");
    try {
      const r = await testServerModel();
      setModelBusy("ok");
      setModelNote(`连接正常 · ${r.model}`);
    } catch (err) {
      setModelBusy("fail");
      setModelNote(err instanceof Error ? err.message.slice(0, 80) : "连接失败");
    }
  };

  const firstRunNeeded =
    groups?.flatMap((g) => g.items).filter((i) => i.secret).map((i) => i.key) ?? [];

  return (
    <div className={s.wrap}>
      <p className={s.intro}>
        第一次配置时，把下面这些依赖补齐：采集需要 Jina / X / YouTube 的凭据，AI 概念股的行情接口和模型 API 也在这里。
        保存后立即生效，无需重启。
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

      {!groups ? (
        <p className={s.note}>正在读取依赖配置…</p>
      ) : (
        groups.map((group) => (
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
                        <button type="button" className={s.editBtn} onClick={() => setEditing((m) => ({ ...m, [item.key]: "" }))}>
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

      <article className={s.card}>
        <header className={s.cardHead}>
          模型 API
          <span className={s.cardHint}>{model?.enabled ? `当前服务端：${model.model}` : "服务端未配置"}</span>
        </header>
        <div className={s.rows}>
          <div className={s.row}>
            <span className={s.label}>Base URL</span>
            <input className={s.input} value={draft.base_url} placeholder="https://api.deepseek.com/v1" onChange={(e) => setDraft((d) => ({ ...d, base_url: e.target.value }))} />
            <span className={s.actions} />
          </div>
          <div className={s.row}>
            <span className={s.label}>模型</span>
            <input className={s.input} value={draft.model} placeholder="deepseek-v4.1-flash-mb" onChange={(e) => setDraft((d) => ({ ...d, model: e.target.value }))} />
            <span className={s.actions} />
          </div>
          <div className={s.row}>
            <span className={s.label}>API Key</span>
            <input className={s.input} type="password" value={draft.api_key} placeholder={model?.key_set ? `已保存：${model.key_masked}（留空保持不变）` : "sk-…"} onChange={(e) => setDraft((d) => ({ ...d, api_key: e.target.value }))} />
            <span className={s.actions} />
          </div>
        </div>
        <div className={s.modelFoot}>
          <button type="button" className={s.primary} disabled={modelBusy === "busy"} onClick={() => void saveModel()}>
            {modelBusy === "busy" ? "保存中…" : "保存到服务端"}
          </button>
          <button type="button" className={s.saveBtn} disabled={modelBusy === "busy"} onClick={() => void testModel()}>
            测试连接
          </button>
          {modelNote && <span className={modelBusy === "fail" ? `${s.note} ${s.noteError}` : s.note}>{modelNote}</span>}
        </div>
      </article>

      {note && <p className={noteError ? `${s.note} ${s.noteError}` : s.note}>{note}</p>}
      <p className={s.note}>已配置 {firstRunNeeded.filter((k) => groups?.some((g) => g.items.some((i) => i.key === k && i.set))).length} / {firstRunNeeded.length} 项密钥。</p>
    </div>
  );
}
