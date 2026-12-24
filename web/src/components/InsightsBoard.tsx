import {
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
} from "react";
import { motion } from "motion/react";
import { useBoard } from "../lib/boardData";
import type { InsightsPage } from "../content";
import { Mark, Tabs } from "./BoardControls";
import { ProductsPage } from "./ProductsPage";
import "./ProductionBoard.css";
import s from "./InsightsBoard.module.css";

type PageKey = InsightsPage;
type Source = {
  refreshLabel?: string;
  source?: string;
  sourceUrl?: string;
  updatedAt?: string;
  generatedAt?: string;
  error?: string;
};
type Model = {
  id?: string;
  name: string;
  label?: string;
  variant?: string;
  creator?: string;
  logoDomain?: string;
  logoSrc?: string;
  url: string;
  intelligence: number | null;
  coding?: number | null;
  metricDates?: Record<string, string>;
  speed?: number | null;
  price?: number | null;
  latency?: number | null;
  params?: number | null;
};
type ModelBoard = Source & {
  key?: string;
  label?: string;
  note?: string;
  models: Model[];
  buckets?: ModelBoard[];
};
type HFItem = {
  repo: string;
  name: string;
  owner: string;
  url: string;
  trending?: number;
  likes?: number;
  downloads?: number;
  task?: string;
  description?: string;
  descriptionCn?: string;
  createdAt?: string;
  avatarSrc?: string;
  logoSrc?: string;
  emoji?: string;
  live?: boolean;
};
type HFSection = Source & { key: string; label: string; items: HFItem[] };
type Dashboard = Source & {
  leaderboard?: ModelBoard;
  hfTrending?: Source & { sections: HFSection[] };
};
type BenchmarkRow = {
  rank?: number | string;
  name: string;
  modelId?: string;
  avatarSrc?: string;
  value: number | string;
  paramsB?: number | null;
  url: string;
  logoSrc?: string;
};
type Benchmark = Source & {
  key: string;
  name: string;
  metric: string;
  rows: BenchmarkRow[];
};
type Repo = {
  name: string;
  url: string;
  description: string;
  descriptionCn?: string;
  language?: string;
  stars: number;
  forks: number;
  periodStars: number;
  avatarUrl?: string;
  avatarSrc?: string;
  logoSrc?: string;
  contributors?: string[];
};
type HfPeriod = Source & {
  key: string;
  name: string;
  items: HFItem[];
  period?: string;
};
type Funding = {
  company: string;
  date: string;
  round?: string;
  amountUsd: number | null;
  amountDisplay?: string;
  investors?: string[];
  sector?: string;
  industry?: string;
  description?: string;
  descriptionCn?: string;
  url: string;
  logoUrl?: string;
  logoSrc?: string;
  website?: string;
  hq?: string;
};
type HistoryPoint = { date: string; close: number; volume?: number };
type History = {
  series?: Record<string, HistoryPoint[]>;
  intraday?: Record<
    string,
    { date: string; points: { time: string; price: number }[] }
  >;
};
type Industry = Source & {
  benchmarks?: Benchmark[];
  github?: Source & {
    periods: (Source & { key: string; name: string; rows: Repo[] })[];
  };
  funding?: Source & { provider?: string; items: Funding[] };
  hfNew?: Source & {
    periods: { key: string; label: string; periods: HfPeriod[] }[];
  };
  marketHistory?: History;
  hfAvatars?: Record<string, string>;
};
const EXT = { target: "_blank", rel: "noreferrer" };
const compact = new Intl.NumberFormat("en", {
  notation: "compact",
  maximumFractionDigits: 1,
});
const dateText = (value?: string) => (value ? value.slice(0, 10) : "—");
const numText = (value: number | string | null | undefined, digits = 1) => {
  const n = Number(value);
  return Number.isFinite(n)
    ? n.toLocaleString("en", { maximumFractionDigits: digits })
    : "—";
};
const money = (value: number | null | undefined) =>
  value == null ? "未披露" : `$${compact.format(value)}`;

const updated = (date?: string, status?: string) =>
  [status || "数据更新", date?.replace("T", " ").slice(0, 16)].filter(Boolean).join(" ");

/** A card-head logo that falls back to its initials where the icon proxy has no egress. */
function HeadLogo({ src, label }: { src: string; label: string }) {
  const [failed, setFailed] = useState(false);
  if (failed) return <span>{label}</span>;
  return (
    <img
      src={src}
      alt={`${label} Logo`}
      loading="lazy"
      onError={() => setFailed(true)}
    />
  );
}
function FundingIcon() {
  return (
    <svg
      viewBox="0 0 24 24"
      width="24"
      height="24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden
    >
      <rect x="3" y="6" width="18" height="12" rx="2.5" />
      <circle cx="12" cy="12" r="2.4" />
      <path d="M6.5 9.5h.01M17.5 14.5h.01" />
    </svg>
  );
}
function CardHead({
  brand,
  title,
  note,
  href,
  logo,
  children,
}: {
  brand: string;
  title: string;
  note: string;
  href?: string;
  logo?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="industry-card-head">
      <div className="industry-head-brand">
        <span
          className={`industry-head-logo ${typeof logo === "string" ? "emoji" : ""}`}
        >
          {logo ?? brand.slice(0, 1)}
        </span>
        <div>
          <h2>
            {href ? (
              <a href={href} {...EXT}>
                {title}
              </a>
            ) : (
              title
            )}
          </h2>
          <p>{note}</p>
        </div>
      </div>
      {children && <div className="industry-head-side">{children}</div>}
    </div>
  );
}
function RankRow({
  rank,
  href,
  logo,
  title,
  value,
  ratio,
  color,
  meta,
}: {
  rank: number;
  href: string;
  logo?: ReactNode;
  title: string;
  value: ReactNode;
  ratio: number;
  color?: string;
  meta?: string;
}) {
  return (
    <motion.a
      whileHover={{ x: 3 }}
      transition={{ type: "spring", stiffness: 380, damping: 30 }}
      className="industry-rank-row"
      href={href}
      title={meta}
      {...EXT}
    >
      <span className="industry-rank-number">
        {String(rank).padStart(2, "0")}
      </span>
      <span className="industry-rank-model">
        {logo}
        <span className="industry-rank-model-name">{title}</span>
      </span>
      <span className="industry-rank-track">
        <motion.span
          className="industry-rank-fill"
          initial={{ clipPath: "inset(0 100% 0 0)" }}
          animate={{ clipPath: "inset(0 0 0 0)" }}
          transition={{ duration: 0.62, ease: [0.22, 1, 0.36, 1] }}
          style={
            {
              width: `${Math.max(2, Math.min(100, ratio * 100))}%`,
              "--bar": color,
            } as CSSProperties
          }
        >
          {value}
        </motion.span>
      </span>
    </motion.a>
  );
}
const BAR_COLORS: Record<string, string> = {
  anthropic: "#cc785c",
  openai: "#10a37f",
  google: "#4285f4",
  meta: "#0866ff",
  "meta-models": "#0866ff",
  facebook: "#0866ff",
  nvidia: "#76b900",
  microsoft: "#0f83c9",
  deepseek: "#4d6bfe",
  "deepseek-ai": "#4d6bfe",
  qwen: "#615ced",
  alibaba: "#ff6a00",
  moonshotai: "#7c5cff",
  minimaxai: "#e8553f",
  "zai-org": "#1a6dff",
  mistralai: "#fa520f",
  tencent: "#0a84ff",
  xiaomi: "#ff6900",
  openbmb: "#0e7490",
  internlm: "#0e7490",
  allenai: "#0e7490",
};
const FALLBACK_BAR_COLORS = [
  "#8b5cf6",
  "#e5484d",
  "#f59e0b",
  "#0e93b8",
  "#c026d3",
  "#65a30d",
  "#475569",
  "#d97706",
  "#0891b2",
  "#be185d",
];
/** One stable hue per vendor: the same family keeps its color on every tab. */
function barColor(entity?: string) {
  const key = (entity || "").trim().toLowerCase();
  if (BAR_COLORS[key]) return BAR_COLORS[key];
  let hash = 5381;
  for (const char of key) hash = ((hash << 5) + hash + char.charCodeAt(0)) >>> 0;
  return FALLBACK_BAR_COLORS[hash % FALLBACK_BAR_COLORS.length];
}

function ModelsPage({
  dashboard,
  industry,
}: {
  dashboard: Dashboard;
  industry: Industry;
}) {
  const [scope, setScope] = useState("overall");
  const [metric, setMetric] = useState<
    "intelligence" | "coding" | "speed" | "price" | "latency"
  >("intelligence");
  const [benchmarkKey, setBenchmarkKey] = useState("swe");
  const [size, setSize] = useState("all");
  const root = dashboard.leaderboard;
  const board =
    scope === "overall"
      ? root
      : root?.buckets?.find((item) => item.key === scope);
  const models = useMemo(() => {
    const list = [...(board?.models ?? [])].filter((item) => {
      const value = item[metric];
      return value != null && Number.isFinite(Number(value));
    });
    if (scope === "overall")
      list.sort((a, b) => {
        const av = Number(a[metric]),
          bv = Number(b[metric]);
        if (!Number.isFinite(av)) return 1;
        if (!Number.isFinite(bv)) return -1;
        return (
          (metric === "price" || metric === "latency" ? 1 : -1) * (av - bv)
        );
      });
    return list;
  }, [board, metric, scope]);
  const max = Math.max(...models.map((item) => Number(item[metric]) || 0), 1);
  const supplements = models
    .map((item) => item.metricDates?.[metric])
    .filter((day): day is string => !!day)
    .sort();
  const benchmark =
    industry.benchmarks?.find((item) => item.key === benchmarkKey) ??
    industry.benchmarks?.[0];
  const benchRows = (benchmark?.rows ?? []).filter(
    (row) =>
      size === "all" ||
      (Number(row.paramsB) >= 0 && Number(row.paramsB) < Number(size)),
  );
  const metricLabel = (
    {
      intelligence: "智能指数",
      coding: "编码",
      speed: "速度",
      price: "价格",
      latency: "首响",
    } as const
  )[metric];
  const sampleDates = supplements[0] === supplements.at(-1)
    ? supplements[0]
    : `最早 ${supplements[0]}`;
  return (
    <div className="industry-grid is-models">
      <section className="industry-card" data-brand="aa">
        <CardHead
          brand="AA"
          title="Artificial Analysis"
          note={supplements.length
            ? `${metricLabel} · ${supplements.length} 项补充数据 · ${sampleDates}`
            : `模型能力与成本综合榜 · ${updated(board?.updatedAt || root?.updatedAt, dashboard.refreshLabel)}`}
          href={root?.sourceUrl}
          logo={
            <HeadLogo
              src="./assets/board-logos/artificialanalysis.ai.png"
              label="AA"
            />
          }
        />
        <div className="industry-control is-compact">
          <label className="industry-compact-field">
            <span>范围</span>
            <select
              value={scope}
              onChange={(e) => {
                const v = e.target.value;
                setScope(v);
                if (v !== "overall") setMetric("intelligence");
              }}
            >
              <option value="overall">综合</option>
              {(root?.buckets ?? []).map((item) => (
                <option value={item.key} key={item.key}>
                  {item.label} {item.note}
                </option>
              ))}
            </select>
          </label>
          {scope === "overall" && (
            <label className="industry-compact-field">
              <span>指标</span>
              <select
                value={metric}
                onChange={(e) => setMetric(e.target.value as typeof metric)}
              >
                <option value="intelligence">智能指数</option>
                <option value="coding">编码</option>
                <option value="speed">速度</option>
                <option value="price">价格</option>
                <option value="latency">首响</option>
              </select>
            </label>
          )}
          <span className="industry-compact-hint">按{metricLabel}排序</span>
        </div>
        <div className="industry-aa-plot">
          <div className="industry-aa-plot-inner">
            {models.slice(0, 12).map((model, index) => (
              <RankRow
                key={`${model.url}-${model.label || model.name}`}
                rank={index + 1}
                href={model.url}
                logo={<Mark src={model.logoSrc} label={model.creator || "M"} />}
                title={model.label || model.name}
                value={
                  <>
                    {metric === "price" && model[metric] != null ? "$" : ""}
                    {numText(model[metric])}
                    {metric === "speed"
                      ? " t/s"
                      : metric === "latency"
                        ? " s"
                        : metric === "coding"
                          ? "%"
                          : ""}
                  </>
                }
                ratio={(Number(model[metric]) || 0) / max}
                color={barColor(model.creator || model.name)}
                meta={[model.creator, metricLabel, model.metricDates?.[metric] || board?.updatedAt?.slice(0, 10)]
                  .filter(Boolean).join(" · ")}
              />
            ))}
            {!models.length && (
              <div className="industry-rank-empty">该指标暂无评测数据</div>
            )}
          </div>
        </div>
        <div className="industry-card-foot">
          来源：Artificial
          Analysis。编码指数取 FrontierCode-AA 2.0 与 Terminal-Bench 4.1
          的平均值；仅有智能指数的模型不参与编码排序。同一厂商共用一种颜色。
        </div>
      </section>
      <section className="industry-card" data-brand="benchmark">
        <CardHead
          brand="HF"
          title="独立基准"
          note={`SWE-bench 与 HLE 模型评测 · ${updated(benchmark?.updatedAt, industry.refreshLabel)}`}
          href={benchmark?.sourceUrl}
          logo={
            <HeadLogo src="./assets/board-logos/huggingface.co.svg" label="HF" />
          }
        />
        <div className="industry-control is-compact">
          <label className="industry-compact-field">
            <span>基准</span>
            <select
              value={benchmarkKey}
              onChange={(e) => setBenchmarkKey(e.target.value)}
            >
              {(industry.benchmarks ?? []).map((item) => (
                <option value={item.key} key={item.key}>
                  {item.name}
                </option>
              ))}
            </select>
          </label>
          <label className="industry-compact-field">
            <span>参数</span>
            <select value={size} onChange={(e) => setSize(e.target.value)}>
              <option value="all">全部</option>
              <option value="1">&lt;1B</option>
              <option value="3">&lt;3B</option>
              <option value="6">&lt;6B</option>
              <option value="12">&lt;12B</option>
              <option value="32">&lt;32B</option>
              <option value="128">&lt;128B</option>
              <option value="500">&lt;500B</option>
            </select>
          </label>
          <span className="industry-compact-hint">{benchmark?.metric}</span>
        </div>
        <div className="industry-aa-plot">
          <div className="industry-aa-plot-inner">
            {benchRows.slice(0, 12).map((row, index) => {
              const org = row.modelId?.split("/")[0] || row.name;
              return (
                <RankRow
                  key={`${row.name}-${index}`}
                  rank={index + 1}
                  href={row.url}
                  logo={<Mark src={row.logoSrc || row.avatarSrc} label={org} />}
                  title={row.name}
                  value={`${numText(row.value)}%`}
                  ratio={Number(row.value) / 100}
                  color={barColor(org)}
                  meta={`${benchmark?.metric || ""} ${row.value}%`}
                />
              );
            })}
            {!benchRows.length && (
              <div className="industry-rank-empty">该参数范围内暂无评测数据</div>
            )}
          </div>
        </div>
        <div className="industry-card-foot">
          分数保留发布方原始口径；参数未知的模型仅在“全部”筛选中展示。
        </div>
      </section>
    </div>
  );
}

function Bilingual({ item }: { item: { description?: string; descriptionCn?: string } }) {
  return (
    <div className="pd-intro">
      {item.descriptionCn && <p lang="zh-CN">{item.descriptionCn}</p>}
      {item.description && item.description !== item.descriptionCn && <p lang="en">{item.description}</p>}
    </div>
  );
}

const ranges: [string, string][] = [
  ["daily", "今日"],
  ["weekly", "本周"],
  ["monthly", "本月"],
];

function EcosystemPage({
  dashboard,
  industry,
}: {
  dashboard: Dashboard;
  industry: Industry;
}) {
  const [period, setPeriod] = useState("daily");
  const [hfTab, setHfTab] = useState("models");
  const [hfPeriod, setHfPeriod] = useState("daily");
  const github = industry.github?.periods?.find((item) => item.key === period);
  const weekly = dashboard.hfTrending?.sections?.find((section) => section.key === hfTab);
  const fresh = industry.hfNew?.periods
    ?.find((section) => section.key === hfTab)
    ?.periods.find((item) => item.key === hfPeriod);
  const hfUpdate = hfPeriod === "weekly"
    ? updated(weekly?.updatedAt || dashboard.hfTrending?.updatedAt, dashboard.refreshLabel)
    : updated(fresh?.updatedAt || industry.hfNew?.updatedAt, industry.refreshLabel);
  const items = (hfPeriod === "weekly" ? weekly : fresh)?.items ?? [];
  return (
    <div className="industry-grid is-ecosystem">
      <section className="industry-card" data-brand="github">
        <CardHead
          brand="GH"
          title="GitHub Trending"
          note={`开源仓库热度榜 · ${updated(github?.updatedAt || industry.github?.updatedAt, industry.refreshLabel)}`}
          href="https://github.com/trending"
          logo={
            <HeadLogo src="./assets/board-logos/github.com.svg" label="GH" />
          }
        >
          <Tabs
            label="GitHub 时间范围"
            className="industry-time-buttons"
            value={period}
            onChange={setPeriod}
            items={ranges}
          />
        </CardHead>
        <div className="industry-platform-list">
          {(github?.rows ?? []).map((repo) => (
            <article className="industry-platform-row" key={repo.name}>
              <div className="industry-platform-top">
                <Mark
                  src={
                    repo.avatarSrc ||
                    repo.logoSrc ||
                    repo.avatarUrl ||
                    "./assets/board-logos/github.com.svg"
                  }
                  fallbackSrc="./assets/board-logos/github.com.svg"
                  label={repo.name.split("/")[0]}
                />
                <a href={repo.url} {...EXT}>
                  {repo.name}
                </a>
              </div>
              <Bilingual item={repo} />
              <div className="industry-platform-meta">
                <span>
                  <i className="industry-lang-dot" />
                  {repo.language || "—"}
                </span>
                <span>☆ {compact.format(repo.stars)} Stars</span>
                <span>⑂ {compact.format(repo.forks)} Forks</span>
                <span>☆ {compact.format(repo.periodStars)} 本期新增</span>
              </div>
            </article>
          ))}
        </div>
        <div className="industry-card-foot">
          按 GitHub Trending 的原始顺序展示。
        </div>
      </section>
      <section className="industry-card" data-brand="hf">
        <CardHead
          brand="HF"
          title="Hugging Face"
          note={`模型、空间与数据集热榜 · ${hfUpdate}`}
          href="https://huggingface.co/"
          logo={
            <HeadLogo src="./assets/board-logos/huggingface.co.svg" label="HF" />
          }
        >
          <Tabs
            label="Hugging Face 时间范围"
            className="industry-time-buttons"
            value={hfPeriod}
            onChange={setHfPeriod}
            items={ranges}
          />
        </CardHead>
        <div className="industry-control">
          <Tabs
            label="HF 资源"
            value={hfTab}
            onChange={setHfTab}
            items={[
              ["models", "Models"],
              ["spaces", "Spaces"],
              ["datasets", "Datasets"],
            ]}
          />
        </div>
        <div className="industry-platform-list">
          {items.map((item) => (
            <article className="industry-platform-row" key={item.repo}>
              <div className="industry-platform-top">
                <Mark
                  src={
                    item.avatarSrc ||
                    item.logoSrc ||
                    "./assets/board-logos/huggingface.co.svg"
                  }
                  fallbackSrc="./assets/board-logos/huggingface.co.svg"
                  label={item.emoji || item.owner}
                />
                <a href={item.url} {...EXT}>
                  {item.repo}
                </a>
              </div>
              <Bilingual item={item} />
              <div className="industry-platform-meta">
                {item.downloads != null && <span>下载 {compact.format(item.downloads)}</span>}
                {item.likes != null && <span>喜欢 {compact.format(item.likes)}</span>}
                {item.trending != null && <span>热度 {compact.format(item.trending)}</span>}
                <span>{item.createdAt || "—"}</span>
              </div>
            </article>
          ))}
        </div>
        <div className="industry-card-foot">
          本周展示 Hugging Face 热榜，今日与本月按项目创建时间筛选。
        </div>
      </section>
    </div>
  );
}

function CapitalPage({ industry }: { industry: Industry }) {
  const [days, setDays] = useState("all");
  const table = useRef<HTMLDivElement>(null);
  const [round, setRound] = useState("all");
  const [investors, setInvestors] = useState("all");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(1);
  const allFunding = industry.funding?.items ?? [];
  const stamp = industry.funding?.updatedAt || industry.generatedAt || allFunding[0]?.date;
  const [openedAt] = useState(Date.now);
  const referenceTime = stamp ? Date.parse(dateText(stamp) + "T23:59:59Z") : openedAt;
  const filtered = allFunding.filter((item) => {
    const age = (referenceTime - new Date(item.date).getTime()) / 86400000;
    const text = [item.company, item.descriptionCn, item.description, item.sector, item.industry,
      item.round, ...(item.investors ?? [])].join(" ").toLowerCase();
    return (
      (days === "all" || (age >= 0 && age < Number(days))) &&
      (round === "all" || (item.round || "未披露") === round) &&
      (investors === "all" ||
        (investors === "known" && item.investors?.length) ||
        (investors === "unknown" && !item.investors?.length)) &&
      text.includes(query.toLowerCase().trim())
    );
  });
  const pageCount = Math.max(1, Math.ceil(filtered.length / 20));
  const current = Math.min(page, pageCount);
  const turn = (next: number) => {
    setPage(next);
    table.current?.closest(".production-board")?.scrollTo({ top: 0 });
  };
  return (
    <div className="industry-grid is-funding">
      <section className="industry-card" data-brand="funding">
        <CardHead
          brand="F"
          title="融资数据"
          note={`AI 企业融资事件与公司档案 · ${updated(industry.funding?.updatedAt, industry.refreshLabel)}`}
          href={industry.funding?.sourceUrl}
          logo={<FundingIcon />}
        />
        <div className="industry-control pd-filter-row">
          <select
            aria-label="融资时间范围"
            value={days}
            onChange={(e) => {
              setDays(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部时间</option>
            <option value="30">近 30 天</option>
            <option value="60">近 60 天</option>
            <option value="90">近 90 天</option>
          </select>
          <select
            aria-label="融资轮次"
            value={round}
            onChange={(e) => {
              setRound(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部轮次</option>
            {[...new Set(allFunding.map((item) => item.round || "未披露"))].map((item) => (
              <option key={item}>{item}</option>
            ))}
          </select>
          <select
            aria-label="投资方披露情况"
            value={investors}
            onChange={(e) => {
              setInvestors(e.target.value);
              setPage(1);
            }}
          >
            <option value="all">全部投资方</option>
            <option value="known">已列出投资方</option>
            <option value="unknown">未列出投资方</option>
          </select>
          <input
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setPage(1);
            }}
            type="search"
            aria-label="搜索融资项目"
            placeholder="搜索公司、业务简介或投资方"
          />
        </div>
        <div className="pd-funding-table" ref={table}>
          <div className="pd-funding-head">
            <span>公司 / 业务</span>
            <span>轮次</span>
            <span>金额</span>
            <span>投资方</span>
            <span>日期</span>
          </div>
          {filtered.slice((current - 1) * 20, current * 20).map((item) => (
            <a
              className="pd-funding-row"
              href={item.url}
              {...EXT}
              key={`${item.company}-${item.date}-${item.url}`}
            >
              <div className="industry-funding-company">
                <Mark src={item.logoSrc || item.logoUrl} label={item.company} />
                <div>
                  <strong>{item.company}</strong>
                  <Bilingual item={item} />
                </div>
              </div>
              <span className="pd-round">{item.round || "未披露"}</span>
              <b>{item.amountDisplay || money(item.amountUsd)}</b>
              <span className="pd-investors">{(item.investors ?? []).join("、") || "未披露"}</span>
              <time>{item.date}</time>
            </a>
          ))}
          {!filtered.length && <p className="pd-no-results" role="status">没有符合条件的融资项目</p>}
        </div>
        <div className="industry-funding-pager">
          <button disabled={current <= 1} onClick={() => turn(current - 1)}>
            上一页
          </button>
          <span>
            {current} / {pageCount} · 共 {filtered.length} 条
          </span>
          <button
            disabled={current >= pageCount}
            onClick={() => turn(current + 1)}
          >
            下一页
          </button>
        </div>
        <div className="industry-card-foot">
          收录 AI 与 AI 智能体领域的融资事件。点击公司行可查看原始披露。
        </div>
      </section>
    </div>
  );
}

export function InsightsBoard({ page = "models" }: { page?: PageKey }) {
  const needDashboard = page === "models" || page === "ecosystem";
  const models = useBoard<Dashboard>("dashboard", needDashboard);
  const industryFeed = useBoard<Industry>("industry", page !== "products");
  const dashboard = { ...models.data, refreshLabel: models.loading ? "加载中" : models.status };
  const industry = { ...industryFeed.data, refreshLabel: industryFeed.loading ? "加载中" : industryFeed.status };
  const hasData = (needDashboard && models.data) || industryFeed.data;
  const loading = (needDashboard && models.loading) || industryFeed.loading;
  return (
    <div className={`production-board ${s.shell}`}>
      <motion.div
        key={page}
        className="industry-page pd-native-page"
        initial={{ opacity: 0.55, y: 6 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.2, ease: [0.22, 1, 0.36, 1] }}
      >
        {page === "products" ? <ProductsPage /> : !hasData ? (
          loading ? <BoardLoading /> : <div className="pd-empty-detail" role="status">看板暂不可用，稍后将自动重试</div>
        ) : page === "models" ? (
          <ModelsPage dashboard={dashboard} industry={industry} />
        ) : page === "ecosystem" ? (
          <EcosystemPage dashboard={dashboard} industry={industry} />
        ) : (
          <CapitalPage industry={industry} />
        )}
      </motion.div>
    </div>
  );
}
function BoardLoading() {
  return (
    <div className="pd-board-loading">
      <span />
      <span />
      <span />
    </div>
  );
}
