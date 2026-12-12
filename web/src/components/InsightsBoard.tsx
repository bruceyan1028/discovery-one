import { useEffect, useMemo, useState } from "react";
import s from "./InsightsBoard.module.css";

type BenchmarkRow = { rank: number | null; name: string; modelId: string; value: number; url: string; paramsB?: number | null };
type Benchmark = { key: string; name: string; metric: string; sourceUrl: string; updatedAt: string; rows: BenchmarkRow[]; error: string };
type GithubRow = { name: string; url: string; description: string; language: string; stars: number; forks: number; periodStars: number; avatarUrl: string };
type GithubPeriod = { key: string; name: string; metric: string; rows: GithubRow[]; error: string };
type HfRow = { repo: string; name: string; owner: string; url: string; likes: number | null; downloads: number | null; createdAt: string; trending: number | null };
type HfSection = { key: string; label: string; periods: { key: string; name: string; items: HfRow[] }[]; error: string };
type HfTrendingRow = { name: string; modelId: string; owner: string; task: string; likes: number | null; downloads: number | null; trending: number | null; url: string };
type FundingRow = {
  company: string;
  date: string;
  round: string;
  amountDisplay: string;
  source: string;
  url: string;
  logoUrl?: string;
};
type Point = { date: string; close: number };
type Board = {
  generatedAt: string;
  benchmarks: Benchmark[];
  github: { periods: GithubPeriod[]; updatedAt: string; error: string };
  hfNew: { periods: HfSection[]; updatedAt: string; error: string };
  hfTrending: { rows: HfTrendingRow[]; updatedAt: string; error: string; sourceUrl: string };
  funding: { items: FundingRow[]; updatedAt: string; error: string; sourceUrl: string };
  market: { series: Record<string, Point[]>; updatedAt: string; error?: string };
  tickers: { code: string; market: string; domain: string }[];
};

const compact = (n: number | null | undefined) => {
  const v = n ?? 0;
  if (v >= 1e6) return `${(v / 1e6).toFixed(1)}M`;
  if (v >= 1e3) return `${(v / 1e3).toFixed(1)}K`;
  return String(v);
};

const day = (iso: string) => (iso ? iso.slice(5, 10) : "—");

/** A sparkline path from the last N closes, normalised into a 100 × 28 box */
function spark(points: Point[]): string {
  const tail = points.slice(-60);
  if (tail.length < 2) return "";
  const values = tail.map((p) => p.close);
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  return tail
    .map((p, i) => `${i === 0 ? "M" : "L"}${((i / (tail.length - 1)) * 100).toFixed(1)},${(28 - ((p.close - min) / span) * 26 - 1).toFixed(1)}`)
    .join(" ");
}

function Tab({ on, label, onClick }: { on: boolean; label: string; onClick: () => void }) {
  return (
    <button type="button" className={on ? `${s.tab} ${s.tabOn}` : s.tab} aria-pressed={on} onClick={onClick}>
      {label}
    </button>
  );
}

function Card({
  title,
  note,
  href,
  tools,
  delay,
  children,
}: {
  title: string;
  note?: string;
  href?: string;
  tools?: React.ReactNode;
  delay: number;
  children: React.ReactNode;
}) {
  return (
    <section className={s.card} style={{ animationDelay: `${delay}ms` }}>
      <header className={s.cardHead}>
        <div className={s.cardTitles}>
          <h2 className={s.cardTitle}>{href ? <a href={href} target="_blank" rel="noopener noreferrer">{title}</a> : title}</h2>
          {note && <p className={s.cardNote}>{note}</p>}
        </div>
        {tools && <div className={s.cardTools}>{tools}</div>}
      </header>
      {children}
    </section>
  );
}

export function InsightsBoard() {
  const [board, setBoard] = useState<Board | null>(null);
  const [failed, setFailed] = useState(false);
  const [benchKey, setBenchKey] = useState("swe");
  const [ghPeriod, setGhPeriod] = useState("daily");
  const [hfKind, setHfKind] = useState("models");
  const [hfPeriod, setHfPeriod] = useState("daily");

  useEffect(() => {
    let alive = true;
    const load = async () => {
      try {
        const res = await fetch("/api/industry-board", { cache: "no-store" });
        if (res.ok) return await res.json();
      } catch {
        // a static host has no API: fall through to the baked board snapshot
      }
      // the snapshot sits beside the app's data, so it resolves under /app/ and a Pages subpath alike
      for (const path of ["./data/board.json", "../data/board.json"]) {
        const res = await fetch(path, { cache: "no-store" });
        if (res.ok) return await res.json();
      }
      throw new Error("no industry board");
    };
    void load()
      .then((data: Board) => {
        if (!data || !Array.isArray(data.benchmarks)) throw new Error("not an industry board");
        if (alive) setBoard(data);
      })
      .catch(() => {
        if (alive) setFailed(true);
      });
    return () => {
      alive = false;
    };
  }, []);

  const bench = (board?.benchmarks ?? []).find((b) => b.key === benchKey) ?? board?.benchmarks?.[0];
  const benchRows = useMemo(() => {
    const rows = (bench?.rows ?? []).slice(0, 16);
    const top = Math.max(...rows.map((r) => r.value), 1);
    return rows.map((r) => ({ ...r, w: Math.max(2, Math.round((r.value / top) * 100)) }));
  }, [bench]);

  const trending = useMemo(() => {
    const rows = board?.hfTrending.rows ?? [];
    const top = Math.max(...rows.map((r) => r.trending ?? 0), 1);
    return rows.map((r) => ({ ...r, w: Math.max(3, Math.round(((r.trending ?? 0) / top) * 100)) }));
  }, [board]);

  const gh = board?.github.periods.find((p) => p.key === ghPeriod) ?? board?.github.periods[0];
  const hfSection = board?.hfNew.periods.find((p) => p.key === hfKind);
  const hfList = hfSection?.periods.find((p) => p.key === hfPeriod)?.items ?? [];

  const quotes = useMemo(() => {
    const series = board?.market.series ?? {};
    return (board?.tickers ?? []).flatMap((t) => {
      const points = series[t.code] ?? [];
      if (points.length < 2) return [];
      const last = points[points.length - 1].close;
      const prev = points[points.length - 2].close;
      return [{ ...t, last, change: prev ? ((last - prev) / prev) * 100 : 0, path: spark(points) }];
    });
  }, [board]);

  if (failed) {
    return (
      <div className={s.board}>
        <div className={s.empty}>数据看板暂不可用：还没有生成看板快照。</div>
      </div>
    );
  }
  if (!board) {
    return (
      <div className={s.board}>
        <div className={s.empty}>加载中...</div>
      </div>
    );
  }

  return (
    <div className={s.board}>
      <div className={s.instrument}>
        <div className={s.glow} aria-hidden />
        <header className={s.top}>
          <div>
            <div className={s.kicker}>DATA BOARD</div>
            <h1 className={s.title}>行业数据看板</h1>
          </div>
          <div className={s.stamp}>
            <span>快照</span>
            <b>{board.generatedAt.slice(0, 16).replace("T", " ")}</b>
          </div>
        </header>

        <div className={s.scroll}>
          <div className={s.grid}>
            <Card
              title="模型热度"
              note={`Hugging Face 社区趋势 · ${board.hfTrending.rows.length} 个模型`}
              href={board.hfTrending.sourceUrl}
              delay={0}
            >
              {trending.length === 0 ? (
                <div className={s.well}>暂无数据{board.hfTrending.error ? `：${board.hfTrending.error}` : ""}</div>
              ) : (
                <ol className={s.rankList}>
                  {trending.map((r, i) => (
                    <li key={r.modelId}>
                      <a className={s.rankRow} href={r.url} target="_blank" rel="noopener noreferrer">
                        <span className={s.rankNo}>{String(i + 1).padStart(2, "0")}</span>
                        <span className={s.rankBody}>
                          <span className={s.rankName}>{r.name}</span>
                          <span className={s.rankMeta}>
                            {r.owner}
                            {r.task ? ` · ${r.task}` : ""}
                          </span>
                          <span className={s.track}>
                            <i style={{ width: `${r.w}%` }} />
                          </span>
                        </span>
                        <span className={s.rankValue}>
                          <b>{compact(r.trending)}</b>
                          <span>热度</span>
                        </span>
                      </a>
                    </li>
                  ))}
                </ol>
              )}
            </Card>

            <Card
              title="独立基准"
              note={`${bench?.metric ?? ""}${bench?.updatedAt ? ` · 更新 ${bench.updatedAt.slice(0, 10)}` : ""}`}
              href={bench?.sourceUrl}
              delay={50}
              tools={(board.benchmarks ?? []).map((b) => (
                <Tab key={b.key} on={b.key === bench?.key} label={b.name.split(" ")[0]} onClick={() => setBenchKey(b.key)} />
              ))}
            >
              {benchRows.length === 0 ? (
                <div className={s.well}>暂无数据{bench?.error ? `：${bench.error}` : ""}</div>
              ) : (
                <ol className={s.rankList}>
                  {benchRows.map((r) => (
                    <li key={r.modelId}>
                      <a className={s.rankRow} href={r.url} target="_blank" rel="noopener noreferrer">
                        <span className={s.rankNo}>{String(r.rank ?? 0).padStart(2, "0")}</span>
                        <span className={s.rankBody}>
                          <span className={s.rankName}>{r.name}</span>
                          <span className={s.rankMeta}>
                            {r.modelId.split("/")[0]}
                            {r.paramsB != null ? ` · ${r.paramsB}B 参数` : ""}
                          </span>
                          <span className={s.track}>
                            <i style={{ width: `${r.w}%` }} />
                          </span>
                        </span>
                        <span className={s.rankValue}>
                          <b>{r.value}</b>
                          <span>{bench?.metric ?? ""}</span>
                        </span>
                      </a>
                    </li>
                  ))}
                </ol>
              )}
            </Card>

            <Card
              title="GitHub 趋势"
              note={`${gh?.metric ?? ""}${board.github.updatedAt ? ` · 更新 ${board.github.updatedAt.slice(0, 10)}` : ""}`}
              href="https://github.com/trending"
              delay={100}
              tools={board.github.periods.map((p) => (
                <Tab key={p.key} on={p.key === gh?.key} label={p.name} onClick={() => setGhPeriod(p.key)} />
              ))}
            >
              {!gh?.rows.length ? (
                <div className={s.well}>暂无数据{gh?.error ? `：${gh.error}` : ""}</div>
              ) : (
                <ul className={s.githubList}>
                  {gh.rows.slice(0, 8).map((r) => (
                    <li key={r.name}>
                      <a className={s.githubRow} href={r.url} target="_blank" rel="noopener noreferrer">
                        <span className={s.githubBody}>
                          <span className={s.githubName}>{r.name}</span>
                          {r.description && <span className={s.githubDesc}>{r.description}</span>}
                          <span className={s.githubMeta}>
                            {r.language && <span>{r.language}</span>}
                            <span>★ {compact(r.stars)}</span>
                          </span>
                        </span>
                        <span className={s.githubPlus}>+{compact(r.periodStars)}</span>
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card
              title="HF 新发布"
              note={`${hfSection?.label ?? ""} · ${board.hfNew.updatedAt ? `更新 ${board.hfNew.updatedAt.slice(0, 10)}` : "起草中"}`}
              href="https://huggingface.co/models?sort=createdAt"
              delay={150}
              tools={
                <>
                  {board.hfNew.periods.map((p) => (
                    <Tab key={p.key} on={p.key === hfKind} label={p.label} onClick={() => setHfKind(p.key)} />
                  ))}
                  <span className={s.toolsGap} />
                  {["daily", "weekly", "monthly"].map((k, i) => (
                    <Tab key={k} on={k === hfPeriod} label={["今日", "本周", "本月"][i]} onClick={() => setHfPeriod(k)} />
                  ))}
                </>
              }
            >
              {hfList.length === 0 ? (
                <div className={s.well}>该时间窗暂无发布</div>
              ) : (
                <ul className={s.repoList}>
                  {hfList.slice(0, 8).map((r) => (
                    <li key={r.repo}>
                      <a className={s.repoRow} href={r.url} target="_blank" rel="noopener noreferrer">
                        <span className={s.repoMain}>
                          <span className={s.repoName}>{r.name}</span>
                          <span className={s.repoOwner}>{r.owner} · {day(r.createdAt)}</span>
                        </span>
                        <span className={s.repoStats}>
                          {r.downloads != null && <span>{compact(r.downloads)} 下载</span>}
                          <span>♥ {compact(r.likes)}</span>
                        </span>
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card
              title="融资事件"
              note={`Recent Funding 公开样本 · ${board.funding.items.length} 条`}
              href={board.funding.sourceUrl}
              delay={200}
            >
              {board.funding.items.length === 0 ? (
                <div className={s.well}>暂无数据{board.funding.error ? `：${board.funding.error}` : ""}</div>
              ) : (
                <ul className={s.fundingList}>
                  {board.funding.items.slice(0, 8).map((r) => (
                    <li key={r.url}>
                      <a className={s.fundingRow} href={r.url} target="_blank" rel="noopener noreferrer">
                        <span className={s.fundingMain}>
                          <span className={s.fundingName}>{r.company}</span>
                          <span className={s.fundingMeta}>
                            {r.round || "未披露轮次"}
                            {r.date ? ` · ${r.date}` : ""}
                          </span>
                        </span>
                        <span className={s.fundingAmount}>{r.amountDisplay}</span>
                      </a>
                    </li>
                  ))}
                </ul>
              )}
            </Card>

            <Card
              title="AI 行情"
              note={`${quotes.length} 个标的 · 日线收盘${board.market.updatedAt ? ` · 更新 ${board.market.updatedAt.slice(0, 10)}` : ""}`}
              href="https://gu.qq.com/"
              delay={250}
            >
              {quotes.length === 0 ? (
                <div className={s.well}>行情暂不可用</div>
              ) : (
                <div className={s.quoteGrid}>
                  {quotes.map((q) => (
                    <a
                      key={q.code}
                      className={s.quote}
                      href={`https://gu.qq.com/${q.code}`}
                      target="_blank"
                      rel="noopener noreferrer"
                    >
                      <span className={s.quoteHead}>
                        <b>{q.code.replace(/^(us|sh|sz|hk)/, "")}</b>
                        <span>{q.market}</span>
                      </span>
                      <svg className={s.spark} viewBox="0 0 100 28" preserveAspectRatio="none" aria-hidden>
                        <path d={q.path} />
                      </svg>
                      <span className={s.quoteFoot}>
                        <b>{q.last.toFixed(q.last >= 100 ? 0 : 2)}</b>
                        <span className={q.change >= 0 ? s.up : s.down}>
                          {q.change >= 0 ? "+" : ""}
                          {q.change.toFixed(1)}%
                        </span>
                      </span>
                    </a>
                  ))}
                </div>
              )}
            </Card>
          </div>
        </div>
      </div>
    </div>
  );
}
