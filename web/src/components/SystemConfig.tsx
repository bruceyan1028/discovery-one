import { readingEdition } from "../lib/hosting";
import { useEffect, useState } from "react";
import { disconnectedGroups, loadDependencies, saveDependencies, type DependencyGroup } from "../settings";
import s from "./SystemConfig.module.css";

export function SystemConfig() {
  const [groups, setGroups] = useState<DependencyGroup[]>([]);
  const [notice, setNotice] = useState("正在读取个人配置…");
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  useEffect(() => {
    if (readingEdition) {
      setGroups(disconnectedGroups);
      setNotice("账号服务未连接，暂不能保存系统配置");
      return;
    }
    let alive = true;
    void loadDependencies()
      .then((data) => {
        if (alive) {
          setGroups(data.groups);
          setNotice("");
        }
      })
      .catch(() => {
        if (alive) setNotice("暂时无法读取账号配置。");
      });
    return () => {
      alive = false;
    };
  }, []);
  async function save(changes: Record<string, string | null>) {
    setSaving(true);
    try {
      const data = await saveDependencies(changes);
      setGroups(data.groups);
      setDraft((prev) => Object.fromEntries(Object.entries(prev).filter(([k]) => !(k in changes))));
      setNotice("已更新当前账号的接口配置");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "保存失败");
    } finally {
      setSaving(false);
    }
  }
  return (
    <div className={s.wrap}>
      <p className={s.intro}>
        在文章的「个人阅读工具」中按需读取原文。行情接口兼容腾讯行情格式。更换接口地址时请一起填写新密钥，否则旧密钥会被移除。
      </p>
      {groups.map((group) => (
        <article key={group.label} className={s.card}>
          <header className={s.cardHead}>{group.label}</header>
          <div className={s.rows}>
            {group.items.map((item) => (
              <div key={item.key} className={s.row}>
                <label className={s.label} htmlFor={item.key}>
                  {item.label}
                </label>
                <input
                  id={item.key}
                  type={item.secret ? "password" : "url"}
                  autoComplete="off"
                  className={s.input}
                  disabled={readingEdition || saving}
                  value={draft[item.key] ?? item.value}
                  placeholder={
                    item.secret && item.set ? "已加密保存 · 留空保持不变" : item.placeholder || "未配置"
                  }
                  onChange={(e) => setDraft((old) => ({ ...old, [item.key]: e.target.value }))}
                />
                {item.set && (item.secret || item.value !== item.placeholder) && (
                  <button
                    className={s.editBtn}
                    disabled={readingEdition || saving}
                    onClick={() => {
                      if (confirm("确认清除该配置？")) void save({ [item.key]: null });
                    }}
                  >
                    {item.secret ? "清除" : "重置"}
                  </button>
                )}
              </div>
            ))}
          </div>
        </article>
      ))}
      <div className={s.actions}>
        <button
          className={s.primary}
          disabled={readingEdition || saving || !Object.keys(draft).length}
          onClick={() => void save(draft)}
        >
          {saving ? "保存中…" : "保存个人配置"}
        </button>
        <span className={s.note} role="status">
          {notice}
        </span>
      </div>
    </div>
  );
}
