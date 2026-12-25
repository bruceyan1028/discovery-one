import { useState } from "react";
import { model, recommend } from "../lib/pages";
import type { Snapshot } from "../data/snapshot";
import { apiPost } from "../lib/api";
import { CATS, type CatId } from "../articles";
import { matchSource, matchText, type ChannelIntro, type SourceGroup } from "../sources";
import { ChannelIcon } from "./ChannelIcon";
import { SourceFlow } from "./SourceFlow";
import s from "./SourcesBoard.module.css";

/** 1 240 → 1.2k */
const fmt = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));

export type Selection = { channels: string[]; sources: string[] };

type Props = {
  onApply: (plan: Selection) => void;
  saving: boolean;
  daily?: Snapshot["daily"];
  loading?: boolean;
  groups: SourceGroup[];
  intros: ChannelIntro[];
  onToggle: (cat: CatId, id: string) => void;
  onToggleGroup: (cat: CatId) => void;
  onSubscribe: (id: string) => void;
};

/** 订阅: the channels you can follow at the top, then each platform's feeds. The app owns what is on. */
export function SourcesBoard({ daily, loading, groups, intros, onToggle, onToggleGroup, onSubscribe, onApply, saving }: Props) {
  const [interests, setInterests] = useState("");
  const [plan, setPlan] = useState<Selection>();
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  async function suggest() {
    setBusy(true);
    setNotice("");
    setPlan(undefined);
    try {
      if (import.meta.env.MODE === "pages") {
        if (interests.trim() && model) {
          setPlan(await recommend(interests, intros, all));
          return;
        }
        const terms = interests.trim().toLowerCase().split(/[，、,\s]+/).filter(Boolean);
        const channels = intros.filter(c=>!terms.length || terms.some(t=>matchText(c.label+" "+(c.blurb||""),t)));
        const sources = all.filter(x=>!terms.length || terms.some(t=>matchSource(x,t)));
        if (!channels.length && !sources.length) return setNotice("没有匹配项，请尝试频道或信源名称");
        setPlan({channels:(channels.length ? channels : intros.filter(c=>c.on)).map(c=>c.id),
          sources:(sources.length ? sources : all.filter(x=>x.on)).map(x=>x.id)});
        return;
      }
      setPlan(await apiPost<Selection>("/api/subscriptions/suggest", { interests }));
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "请重新生成方案");
    } finally {
      setBusy(false);
    }
  }
  const [query, setQuery] = useState("");
  const all = groups.flatMap((g) => g.items);
  const connected = all.filter((x) => x.on).length;
  const today = all.reduce((n, x) => n + (x.on ? x.count : 0), 0);
  const subs = intros.filter((c) => c.on).length;
  const q = query.trim().toLowerCase();
  const visibleGroups = q ? groups.map(g => ({...g, items: g.items.filter(x => matchSource(x, q) || matchText(CATS.find(c=>c.id===g.cat)?.label || "", q))})) : groups;
  const channelLabels = intros.filter((c) => c.on).map((c) => c.label);
  const matches = new Set(visibleGroups.flatMap(g=>g.items.map(x=>x.id)));
  const hitCount = matches.size;
  const selected = intros.filter(c=>c.on).map(c=>c.id);
  function bulk(on: boolean, cat?: CatId) {
    const target = cat ? new Set(visibleGroups.find(g=>g.cat===cat)?.items.map(x=>x.id)) : matches;
    onApply({channels:selected, sources:all.filter(x=>target.has(x.id)?on:x.on).map(x=>x.id)});
  }
  const pages = import.meta.env.MODE === "pages";

  return (
    <div className={s.board}>
      <header className={s.head}>
        <div className={s.headLeft}>
          <div className={s.headTitle}>Subscriptions</div>
          <div className={s.dateRow}>
            <h1 className={s.h1}>订阅</h1>
            <span className={s.headNote}>管理聚合页、个人推送与外部接口的内容范围</span>
          </div>
        </div>
        <div className={s.stats}>
          <div className={s.stat}>
            <b>{connected}</b>
            <span>/ {all.length} 已接入</span>
          </div>
          <div className={s.statDiv} />
          <div className={s.stat}>
            <b>{today}</b>
            <span>订阅条目</span>
          </div>
          <div className={s.statDiv} />
          <div className={s.stat}>
            <b>{subs}</b>
            <span>频道订阅</span>
          </div>
        </div>
      </header>

      <div className={s.scroll}>
        <div className={s.auto}>
          <strong>自动配置订阅</strong>
          <p>{import.meta.env.MODE === "pages" ? "留空可恢复全部订阅。填写方向后，已启用的个人模型会收到方向、频道和信源名称，未启用时按名称本地匹配。" : "输入关注方向，由账号模型搭配频道和信源。留空使用系统推荐，无需调用模型。"}</p>
          <div>
            <input
              aria-label="关注方向"
              maxLength={500}
              placeholder="例如，关注推理模型、智能体与产业投融资"
              value={interests}
              disabled={busy}
              onChange={(e) => {
                setInterests(e.target.value);
                setPlan(undefined);
              }}
            />
            <button type="button" className={s.subBtn} onClick={() => void suggest()} disabled={loading || busy || saving}>
              {busy ? "生成中…" : interests.trim() ? "生成方案" : "预览推荐"}
            </button>
          </div>
          {notice && <p role="status">{notice}</p>}
          {plan && (
            <section>
              <b>
                {plan.channels.length} 个频道 · {plan.sources.length} 个信源
              </b>
              <p>
                {intros
                  .filter((c) => plan.channels.includes(c.id))
                  .map((c) => c.label)
                  .join("、")}
              </p>
              <details>
                <summary>查看信源</summary>
                <p>
                  {all
                    .filter((x) => plan.sources.includes(x.id))
                    .map((x) => x.name)
                    .join("、")}
                </p>
              </details>
              <p>应用后将替换当前订阅选择。</p>
              <button
                type="button"
                className={s.subBtn}
                disabled={saving}
                onClick={() => {
                  onApply(plan);
                  setPlan(undefined);
                }}
              >
                应用订阅
              </button>
              <button type="button" className={s.subBtn} onClick={() => setPlan(undefined)}>
                取消
              </button>
            </section>
          )}
        </div>
        <section className={s.section}>
          <div className={s.blockHead}>
            <i />
            频道
            <span className={s.hint}>订阅后优先进入日报与聚合页</span>
          </div>
          <div className={s.chRow}>
            {intros.map((c) => (
              <article key={c.id} className={c.on ? `${s.chCard} ${s.chOn}` : s.chCard}>
                <div className={s.chTop}>
                  <ChannelIcon id={c.id} className={s.chIcon} style={{ color: c.tone }} />
                  <h3>{c.label}</h3>
                  <span className={s.chStats}>
                    <b>{c.weekly}</b> 条/周
                    {c.subs > 0 && (
                      <>
                        <i>·</i>
                        <b>{fmt(c.subs)}</b> 人订阅
                      </>
                    )}
                  </span>
                </div>
                <p className={s.chBlurb}>{c.blurb}</p>
                <button
                  type="button"
                  className={c.on ? `${s.subBtn} ${s.subOn}` : s.subBtn}
                  aria-pressed={c.on}
                  onClick={() => onSubscribe(c.id)}
                >
                  {c.on ? "已订阅" : "订阅频道"}
                </button>
              </article>
            ))}
          </div>
        </section>

        <section className={s.section}>
          <div className={s.blockHead}>
            <i />
            平台信号源
            <div className={s.search}>
              <svg
                viewBox="0 0 16 16"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.5"
                strokeLinecap="round"
                width="13"
                height="13"
                aria-hidden
              >
                <circle cx="7" cy="7" r="4.5" />
                <path d="M10.4 10.4 14 14" />
              </svg>
              <input
                type="search"
                value={query}
                placeholder="搜索平台或信号源"
                aria-label="搜索信号源"
                onChange={(e) => setQuery(e.target.value)}
              />
              {query && (
                <button type="button" className={s.clear} aria-label="清空搜索" onClick={() => setQuery("")}>
                  <svg
                    viewBox="0 0 12 12"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="1.6"
                    strokeLinecap="round"
                    width="10"
                    height="10"
                    aria-hidden
                  >
                    <path d="M2.5 2.5l7 7M9.5 2.5l-7 7" />
                  </svg>
                </button>
              )}
            </div>
            <span className={s.hint}>
              {q ? `命中 ${hitCount} 个信号源` : `已收录 ${today} 条 · 点开平台接入具体来源`}
            </span>
          </div>
          <SourceFlow
            groups={pages ? visibleGroups : groups}
            daily={daily}
            today={today}
            subs={subs}
            channelLabels={channelLabels}
            query={query}
            onToggle={onToggle}
            onToggleGroup={pages ? cat=>bulk(!visibleGroups.find(g=>g.cat===cat)?.items.every(i=>i.on),cat) : onToggleGroup}
          />
          {pages && <details style={{marginTop:16,color:"var(--reader-ink)",fontSize:12}}>
            <summary>批量管理订阅</summary>
            {pages && <button className={s.subBtn} disabled={loading || saving} onClick={()=>onApply({
              channels:subs===intros.length?[]:intros.map(c=>c.id), sources:all.filter(x=>x.on).map(x=>x.id)
            })}>{subs===intros.length?"取消全部频道":"订阅全部频道"}</button>}
            {pages && [true,false].map(on=><button key={String(on)} className={s.subBtn}
              disabled={loading || saving || !hitCount} onClick={()=>bulk(on)}>{on?"全选":"清空"}{q?"匹配项":""}</button>)}
          </details>}
        </section>
      </div>
    </div>
  );
}
