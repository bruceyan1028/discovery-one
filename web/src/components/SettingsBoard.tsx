import { modelPanel, changeModel } from "../lib/pages";
import { readingEdition } from "../lib/hosting";
import { getMode, setMode, type Mode } from "../lib/theme";
import { useEffect, useState } from "react";
import { signOut } from "../lib/account";
import { apiGet, apiPost } from "../lib/api";
import { protocols, requestUrl, type Protocol, providers, routes, type ModelPanel, type Profile } from "../settings";
import { SystemConfig } from "./SystemConfig";
import s from "./SettingsBoard.module.css";

type Provider = { id: string; name: string; baseUrl: string; tone: string; mark: string; logo?: string };
const custom = (id: string, name = "", baseUrl = ""): Provider => ({
  id,
  name,
  baseUrl,
  tone: "#687088",
  mark: "+",
});

const normalizeBase = (url: string) => url.trim().replace(/\/+$/, "");

export function ModelCard({
  provider,
  current,
  isDefault,
  submit,
  busy,
  cancel,
}: {
  provider: Provider;
  current?: Profile;
  isDefault: boolean;
  busy: boolean;
  cancel?: () => void;
  submit: (path: string, data: object, note: string) => Promise<boolean>;
}) {
  const [name, setName] = useState(provider.name);
  const savedUrl = current?.base_url ?? provider.baseUrl;
  const [url, setUrl] = useState(savedUrl);
  const [model, setModel] = useState(current?.label ?? "");
  const savedProtocol = current?.protocol ?? (!current && provider.id === "anthropic" ? "anthropic" : "chat");
  const [protocol, setProtocol] = useState<Protocol>(savedProtocol);
  const [key, setKey] = useState("");
  const customName = provider.id.startsWith("cm-");
  const base = normalizeBase(url);
  const changedUrl = base !== normalizeBase(savedUrl);
  const needsKey = !current || current.requires_api_key || changedUrl;
  const dirty = protocol !== savedProtocol || !!key.trim() || changedUrl || name !== provider.name || (current?.label ?? "") !== model;
  const updateUrl = (next: string) => {
    if (normalizeBase(next) !== base) setKey("");
    setUrl(next);
  };
  const field = (label: string, value: string, set: (v: string) => void, hint: string, password = false) => (
    <label className={s.f}>
      <span className={s.fLabel}>{label}</span>
      <input
        className={s.input}
        autoComplete="off"
        disabled={busy}
        placeholder={hint}
        type={password ? "password" : "text"}
        value={value}
        onChange={(e) => set(e.target.value)}
      />
    </label>
  );
  const change = (action: string) =>
    submit("model", { action, provider: provider.id }, action === "default" ? "默认模型已更新" : "已移除模型");
  return (
    <article className={s.card}>
      <header className={s.cHead}>
        <span className={s.mark} style={{ background: provider.tone }}>
          {provider.logo ? <img alt="" width="18" height="18" src={provider.logo} /> : provider.mark}
        </span>
        <span className={s.cName}>
          {name || "自定义模型"}
          <i>{protocols[protocol]}</i>
        </span>
        {isDefault && <span className={s.defaultTag}>默认</span>}
        {current && <span className={s.live}>{dirty ? "未保存" : current.requires_api_key ? "系统提供" : "已保存"}</span>}
      </header>
      <div className={s.fields}>
        {customName && field("名称", name, setName, "服务名称")}
        <label className={s.f}>
          <span className={s.fLabel}>模型协议</span>
          <select className={s.input} value={protocol} disabled={busy}
            onChange={(event) => setProtocol(event.target.value as Protocol)}>
            {Object.entries(protocols).map(([id, title]) => <option key={id} value={id}>{title}</option>)}
          </select>
        </label>
        {field("API 地址", url, updateUrl, "https://…/v1")}
        {field("模型 ID", model, setModel, "输入服务商提供的模型 ID")}
        {base && <div className={s.endpoint}>请求地址 <code>{requestUrl(base, protocol, model)}</code></div>}
        {protocol !== "chat" && <span className={s.endpoint}>整段返回回答，暂不支持模型直接调用工作台工具。</span>}
        {field("API Key", key, setKey, needsKey ? "输入个人 API Key" : readingEdition ? "本页已保存 · 留空保持不变" : "已加密保存 · 留空保持不变", true)}
        {current && needsKey && (
          <span className={s.addressHint} role="status">
            {changedUrl ? "更换地址后，请重新输入该地址的 API Key。" : "修改系统提供的配置时，请填写个人 API Key。"}
          </span>
        )}
      </div>
      <footer className={s.cFoot}>
        {current && (
          <button
            className={s.test}
            disabled={busy || dirty}
            title="发送一次简短请求，使用个人额度"
            onClick={() => void submit("model/test", { profile: provider.id }, "模型调用成功")}
          >
            测试连接
          </button>
        )}
        {current && !isDefault && (
          <button className={s.test} disabled={busy} onClick={() => void change("default")}>
            设为默认
          </button>
        )}
        {current && (
          <button
            className={s.test}
            disabled={busy}
            onClick={() => {
              if (confirm("移除此模型和保存的密钥？")) void change("delete");
            }}
          >
            移除
          </button>
        )}
        {cancel && (
          <button className={s.test} onClick={cancel}>
            取消
          </button>
        )}
        <button
          className={s.defaultBtn}
          disabled={!dirty || !name.trim() || !base || !model.trim() || (needsKey && !key.trim()) || busy}
          onClick={async () => {
            if (
              await submit(
                "model",
                { provider: provider.id, name, model, protocol, base_url: base, api_key: key },
                readingEdition ? "已保存到当前页面，刷新后清除" : "已加密保存到当前账号",
              )
            ) {
              setKey("");
              cancel?.();
            }
          }}
        >
          保存
        </button>
      </footer>
    </article>
  );
}

export function SettingsBoard({personal, changePersonal}:{personal?:boolean;changePersonal?:(value:boolean)=>void}) {
  const [tab, setTab] = useState("system");
  const [panel, setPanel] = useState<ModelPanel | undefined>(()=>readingEdition ? modelPanel() : undefined);
  const [draft, setDraft] = useState<Provider>();
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let alive = true;
    if (readingEdition) return;
    void apiGet<ModelPanel>("/api/settings/model")
      .then((p) => {
        if (alive) setPanel(p);
      })
      .catch(() => {
        if (alive) setNote("无法获取个人模型，请刷新重试");
      });
    return () => {
      alive = false;
    };
  }, []);
  async function submit(path: string, data: object, success: string) {
    setBusy(true);
    setNote(path.endsWith("/test") ? "正在调用已保存的模型…" : "正在保存…");
    try {
      const next = readingEdition ? await changeModel(path, data) : await apiPost<ModelPanel>("/api/settings/" + path, data);
      if (next.profiles && next.routes && next.default_profile !== undefined) {
        setPanel({profiles:next.profiles,routes:next.routes,default_profile:next.default_profile});
        window.dispatchEvent(new Event("discovery-model-saved"));
      }
      setNote(success);
      return true;
    } catch (e) {
      setNote(e instanceof Error ? e.message : "请求失败");
      return false;
    } finally {
      setBusy(false);
    }
  }
  const rows = panel?.profiles ?? [];
  const current = rows.find((r) => r.id === panel?.default_profile);
  const cards = [
    ...(draft ? [draft] : []),
    ...rows.filter((r) => r.id.startsWith("cm-")).map((r) => custom(r.id, r.name, r.base_url)),
    ...[...providers].reverse(),
  ];
  return (
    <div className={s.board}>
      <header className={s.head}>
        <div className={s.headLeft}>
          <div className={s.headTitle}>Account settings</div>
          <div className={s.dateRow}>
            <h1 className={s.h1}>设置</h1>
            <button
              type="button"
              className={s.segBtn}
              disabled={readingEdition}
              onClick={readingEdition ? undefined : () => void signOut().catch(() => alert("退出失败，请重试"))}
            >
              退出登录
            </button>
            <span className={s.headNote}>{readingEdition ? "未连接账号 · 模型及密钥仅本页有效，刷新后清除" : "仅当前飞书账号可用，密钥加密保存"}</span>
          </div>
        </div>
        <div className={s.stats}>
          <div className={s.stat}>
            <b className={s.statText}>{current?.label || "未配置"}</b>
            <span>默认模型</span>
          </div>
          <div className={s.statDiv} />
          <div className={s.stat}>
            <b>{rows.length}</b>
            <span>已保存模型</span>
          </div>
        </div>
      </header>
      <div className={s.scroll}>
        <nav className={s.tabs} role="tablist" aria-label="设置分区">
          {[
            ["system", "系统配置"],
            ["model", "模型与链路"],
            ["routes", "偏好设置"],
          ].map(([id, label]) => (
            <button
              key={id}
              role="tab"
              aria-selected={tab === id}
              className={tab === id ? s.tab + " " + s.tabOn : s.tab}
              onClick={() => setTab(id)}
            >
              {label}
            </button>
          ))}
        </nav>
        {note && (
          <div className={s.banner} role="status">
            {note}
          </div>
        )}
        {tab === "system" && <SystemConfig />}
        {tab === "model" && panel && (
          <section className={s.section}>
            <div className={s.blockHead}>
              <i />
              个人模型
              <span className={s.hint}>测试连接将实际调用所选模型并使用个人额度</span>
              <button
                className={s.defaultBtn}
                disabled={!!draft || busy}
                onClick={() => setDraft(custom("cm-" + crypto.randomUUID()))}
              >
                ＋ 添加自定义模型
              </button>
            </div>
            <p className={s.baseHint}>按模型详情页选择协议，系统会按协议生成请求地址。{readingEdition && "仅使用可信、支持跨域的服务。对话会发送问题、最近六轮对话、引用和相关摘要。"}</p>
            <div className={s.grid}>
              {cards.map((provider) => {
                const row = rows.find((r) => r.id === provider.id);
                return (
                  <ModelCard
                    key={provider.id + (row?.protocol ?? "") + (row?.label ?? "") + (row?.base_url ?? "")}
                    provider={provider}
                    current={row}
                    submit={submit}
                    isDefault={provider.id === current?.id}
                    busy={busy}
                    cancel={provider === draft ? () => setDraft(undefined) : undefined}
                  />
                );
              })}
            </div>
          </section>
        )}
        {tab === "routes" && (
          <section className={s.section}>
            <div className={s.blockHead}>
              <i />
              按任务选择模型<span className={s.hint}>对话框中手动选择的模型优先</span>
            </div>
            <div className={s.prefCard}>
              {readingEdition && <>
                <div className={s.prefRow}>
                  <label className={s.prefText} htmlFor="theme"><b>主题</b></label>
                  <select id="theme" className={s.select} defaultValue={getMode()} onChange={e=>setMode(e.target.value as Mode)}>
                    <option value="system">自动</option><option value="light">浅色</option><option value="dark">深色</option>
                  </select>
                </div>
                <label className={s.prefRow}><span className={s.prefText}><b>日报只显示订阅内容</b></span>
                  <input type="checkbox" checked={personal} onChange={e=>{
                    const next=e.target.checked;
                    try { localStorage.setItem("d1:pages:personal",next?"on":"off");changePersonal?.(next); }
                    catch {setNote("浏览器无法保存日报偏好");}
                  }}/>
                </label>
              </>}
              {routes.map(([id, label]) => (
                <div key={id} className={s.prefRow}>
                  <span className={s.prefText}>
                    <b>{label}</b>
                  </span>
                  <select
                    className={s.select}
                    aria-label={label + "使用的模型"}
                    value={panel?.routes[id] ?? ""}
                    disabled={busy || !rows.length}
                    onChange={(e) =>
                      void submit("routes", { task: id, profile: e.target.value }, "已更新" + label + "模型")
                    }
                  >
                    <option value="">跟随默认 · {current?.label ?? "请先配置模型"}</option>
                    {rows.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.name} · {r.label}
                      </option>
                    ))}
                  </select>
                </div>
              ))}
            </div>
          </section>
        )}
      </div>
    </div>
  );
}
