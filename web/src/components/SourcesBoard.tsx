import { useEffect, useState } from "react";
import { CATS, type CatId } from "../articles";
import { apiGet, apiPost, getAdminToken, needsToken, setAdminToken } from "../lib/api";
import { matchSource, matchText, type ChannelIntro, type SourceGroup } from "../sources";
import { ChannelIcon } from "./ChannelIcon";
import { SourceFlow } from "./SourceFlow";
import s from "./SourcesBoard.module.css";

/** 1 240 → 1.2k */
const fmt = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n));

const catLabel = (id: string) => CATS.find((c) => c.id === id)?.label ?? id;

/** one row of GET /api/sources: the platform the source sits in, and the auto guess behind it */
type ClassRow = {
  source_id: string;
  name: string;
  type: string;
  url: string;
  enabled: boolean;
  platform: string;
  platform_auto: string;
  platform_override: string | null;
};

type Props = {
  groups: SourceGroup[];
  intros: ChannelIntro[];
  onToggle: (cat: CatId, id: string) => void;
  onToggleGroup: (cat: CatId) => void;
  onSubscribe: (id: string) => void;
  onReclassify: (id: string, cat: CatId) => void;
};

/** 订阅: the channels you can follow at the top, then each platform's feeds. The app owns what is on. */
export function SourcesBoard({ groups, intros, onToggle, onToggleGroup, onSubscribe, onReclassify }: Props) {
  const [query, setQuery] = useState("");
  // 手动分类: every source with its platform group, editable in place
  const [rows, setRows] = useState<ClassRow[] | null>(null);
  const [classQuery, setClassQuery] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [noteError, setNoteError] = useState(false);
  // writes need the admin token; when the server asks for it, collect it here and retry the click
  const [tokenNeeded, setTokenNeeded] = useState(false);
  const [tokenDraft, setTokenDraft] = useState(getAdminToken());
  const [pending, setPending] = useState<{ id: string; value: string } | null>(null);
  const all = groups.flatMap((g) => g.items);
  const connected = all.filter((x) => x.on).length;
  const today = all.reduce((n, x) => n + (x.on ? x.count : 0), 0);
  const subs = intros.filter((c) => c.on).length;
  const q = query.trim().toLowerCase();
  const channelLabels = intros.filter((c) => c.on).map((c) => c.label);
  const hitCount = q
    ? groups.reduce((n, g) => {
        const sources = g.items.filter((x) => matchSource(x, q)).length;
        const label = CATS.find((c) => c.id === g.cat);
        const byLabel = label && matchText(label.label, q) ? 1 : 0;
        return n + Math.max(sources, byLabel);
      }, 0)
    : 0;

  useEffect(() => {
    let alive = true;
    void apiGet<{ sources: ClassRow[] }>("/api/sources")
      .then((data) => {
        if (alive) setRows(data.sources);
      })
      .catch(() => {
        if (alive) setRows(null);
      });
    return () => {
      alive = false;
    };
  }, []);

  const cq = classQuery.trim().toLowerCase();
  const visibleRows =
    rows?.filter((r) => !cq || [r.name, r.source_id, r.url, r.type].some((t) => t.toLowerCase().includes(cq))) ?? [];
  const pinned = rows?.filter((r) => r.platform_override).length ?? 0;

  /** pin the source to a platform group (or clear the pin back to the auto guess) */
  const setPlatform = async (row: ClassRow, value: string) => {
    setBusyId(row.source_id);
    setNote("");
    setNoteError(false);
    try {
      const res = await apiPost<{ source_id: string; platform: string | null; effective: string }>(
        `/api/sources/${encodeURIComponent(row.source_id)}/platform`,
        { platform: value || null },
      );
      setRows(
        (rs) =>
          rs?.map((x) =>
            x.source_id === row.source_id ? { ...x, platform: res.effective, platform_override: res.platform } : x,
          ) ?? rs,
      );
      onReclassify(row.source_id, res.effective as CatId);
      setPending(null);
      setNote(
        res.platform
          ? `已把「${row.name}」归到 ${catLabel(res.effective)}；平台聚合与日报会在下次生成快照后同步`
          : `「${row.name}」回到自动推断（${catLabel(res.effective)}）`,
      );
    } catch (err) {
      if (needsToken(err)) {
        setTokenNeeded(true);
        setPending({ id: row.source_id, value });
        setNote("写操作需要管理令牌（本机 demo 常已放行；Docker/远程访问时见 data/admin_token 或 API 启动日志）：粘贴后保存，刚才的分类会自动重试");
      } else {
        setNote(err instanceof Error ? err.message : "保存失败");
      }
      setNoteError(true);
    } finally {
      setBusyId(null);
    }
  };

  const applyToken = () => {
    setAdminToken(tokenDraft);
    setTokenNeeded(false);
    const retry = pending;
    setPending(null);
    const row = retry ? rows?.find((r) => r.source_id === retry.id) : undefined;
    if (retry && row) {
      void setPlatform(row, retry.value);
    } else {
      setNote("令牌已保存");
      setNoteError(false);
    }
  };

  return (
    <div className={s.board}>
      <header className={s.head}>
        <div className={s.headLeft}>
          <div className={s.headTitle}>Subscriptions</div>
          <div className={s.dateRow}>
            <h1 className={s.h1}>订阅</h1>
            <span className={s.headNote}>接入哪些平台与频道，决定日报和聚合页读什么</span>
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
            <span>今日条目</span>
          </div>
          <div className={s.statDiv} />
          <div className={s.stat}>
            <b>{subs}</b>
            <span>频道订阅</span>
          </div>
        </div>
      </header>

      <div className={s.scroll}>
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
              <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" width="13" height="13" aria-hidden>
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
                  <svg viewBox="0 0 12 12" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" width="10" height="10" aria-hidden>
                    <path d="M2.5 2.5l7 7M9.5 2.5l-7 7" />
                  </svg>
                </button>
              )}
            </div>
            <span className={s.hint}>
              {q ? `命中 ${hitCount} 个信号源` : `今日抓取 ${today} 条 · 点开平台接入具体来源`}
            </span>
          </div>
          <SourceFlow
            groups={groups}
            today={today}
            subs={subs}
            channelLabels={channelLabels}
            query={query}
            onToggle={onToggle}
            onToggleGroup={onToggleGroup}
          />
        </section>

        <section className={s.section}>
          <div className={s.blockHead}>
            <i />
            手动分类
            <div className={s.search}>
              <svg viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" width="13" height="13" aria-hidden>
                <circle cx="7" cy="7" r="4.5" />
                <path d="M10.4 10.4 14 14" />
              </svg>
              <input
                type="search"
                value={classQuery}
                placeholder="筛选信号源"
                aria-label="筛选手动分类的信号源"
                onChange={(e) => setClassQuery(e.target.value)}
              />
            </div>
            <span className={s.hint}>
              {rows ? `${rows.length} 个源 · ${pinned} 个手动指定 · 改动立即生效，下次快照与日报按新分类生成` : "连接本地 API 后可在这里手动指定每个源的平台"}
            </span>
          </div>

          {tokenNeeded && (
            <div className={s.tokenRow}>
              <span>管理令牌（本机 demo 通常免填；Docker/远程时见 data/admin_token 或 API 日志）</span>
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
              <button type="button" className={s.tokenBtn} onClick={applyToken}>
                保存并重试
              </button>
            </div>
          )}

          {rows ? (
            <div className={s.classTable}>
              <div className={s.classHead}>
                <span>信号源</span>
                <span>类型</span>
                <span>地址</span>
                <span>归到平台</span>
              </div>
              <div className={s.classRows}>
                {visibleRows.map((row) => (
                  <div key={row.source_id} className={s.classRow}>
                    <span className={s.className}>
                      <b>{row.name}</b>
                      <i>{row.source_id}</i>
                    </span>
                    <span className={s.classType}>{row.type}</span>
                    <span className={s.classUrl} title={row.url}>
                      {row.url}
                    </span>
                    <div className={s.classChips} role="group" aria-label={`${row.name} 的平台分类`}>
                      <button
                        type="button"
                        className={row.platform_override === null ? `${s.chip} ${s.chipOn}` : s.chip}
                        aria-pressed={row.platform_override === null}
                        disabled={busyId === row.source_id}
                        title={`自动推断：${catLabel(row.platform_auto)}`}
                        onClick={() => void setPlatform(row, "")}
                      >
                        自动{row.platform_override === null ? `·${catLabel(row.platform_auto)}` : ""}
                      </button>
                      {CATS.map((cat) => (
                        <button
                          key={cat.id}
                          type="button"
                          className={row.platform_override === cat.id ? `${s.chip} ${s.chipOn}` : s.chip}
                          aria-pressed={row.platform_override === cat.id}
                          disabled={busyId === row.source_id}
                          onClick={() => void setPlatform(row, cat.id)}
                        >
                          {cat.label}
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
                {visibleRows.length === 0 && <p className={s.classNote}>没有匹配的信号源</p>}
              </div>
            </div>
          ) : (
            <p className={s.classNote}>当前是静态快照：启动本地 API（make api）后，这里可以逐个指定信号源的平台。</p>
          )}
          {note && <p className={noteError ? `${s.classNote} ${s.classNoteError}` : s.classNote}>{note}</p>}
        </section>
      </div>
    </div>
  );
}
