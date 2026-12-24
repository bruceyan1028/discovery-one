import { useRef, useState } from "react";
import { useBoard } from "../lib/boardData";
import { hardwareList, hardwareViews, indicators, type HardwareView } from "../lib/hardware";
import { Mark, Tabs } from "./BoardControls";
import "./ProductsPage.css";

type Mode = "software" | "hardware";
type ProductSource = {
  name?: string;
  url?: string;
  headline?: string;
  excerpt?: string;
  verifiedAt?: string;
  refreshedAt?: string;
  verificationStatus?: string;
  note?: string;
  facts?: string[];
  specs?: { label?: string; value?: string }[];
  highlights?: { title?: string; body?: string }[];
  version?: string;
  shipping?: string;
  price?: string;
  stock?: string;
  rating?: number;
  reviews?: number;
  points?: number;
  comments?: number;
  votes?: number;
  backers?: number;
  pledgedJpy?: number;
  metricsUrl?: string;
  publishedAt?: string;
  typeLabel?: string;
};
type Product = {
  id: string;
  name: string;
  company?: string;
  category?: string;
  summary?: string;
  tagline?: string;
  useCase?: string;
  url?: string;
  tags?: string[];
  priceLabel?: string;
  availability?: string;
  region?: string;
  verifiedAt?: string;
  publishedAt?: string;
  image?: string;
  logo?: string;
  imageSrc?: string;
  gallery?: string[];
  sources?: ProductSource[];
  marketEvent?: boolean;
  heatRank?: number;
  releaseStatus?: string;
  website?: string;
};
type Products = {
  sourceWeek?: string;
  generatedAt?: string;
  products?: Product[];
  coverage?: { name: string; updatedAt?: string; count: number }[];
  methodology?: { ranking?: string };
};

const external = { target: "_blank", rel: "noreferrer" };
const date = (value?: string) => value?.slice(0, 10);
const logo = (item: Product) => item.imageSrc || item.image || item.logo;
const identify = (item: Product) => item.id || item.url || item.name;
const modeOptions: [Mode, string][] = [
  ["software", "AI 软件热榜"],
  ["hardware", "AI 硬件热榜"],
];

function Gallery({ item }: { item: Product }) {
  const [index, setIndex] = useState(0);
  const [failed, setFailed] = useState<string[]>([]);
  const dialog = useRef<HTMLDialogElement>(null);
  const images = (item.gallery ?? []).filter((src) => src && !failed.includes(src));
  if (!images.length) return null;
  const current = Math.min(index, images.length - 1);
  const src = images[current];
  const alt = item.name + " 产品图 " + (current + 1);
  const move = (step: number) => setIndex((current + step + images.length) % images.length);
  const controls = images.length > 1 && (
    <div className="pd-gallery-controls">
      <button aria-label="上一张" onClick={() => move(-1)}>‹</button>
      <span aria-live="polite">{current + 1} / {images.length}</span>
      <button aria-label="下一张" onClick={() => move(1)}>›</button>
    </div>
  );
  return (
    <div className="pd-gallery" onKeyDown={(e) => {
      if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
        e.preventDefault();
        move(e.key === "ArrowLeft" ? -1 : 1);
      }
    }}>
      <button className="pd-preview-image" aria-label="放大产品图" onClick={() => dialog.current?.showModal()}>
        <img src={src} alt={alt} referrerPolicy="no-referrer"
          onError={() => setFailed((list) => [...list, src])} />
      </button>
      {controls}
      <dialog ref={dialog} aria-label={item.name + " 产品图"} onClick={(e) => {
        if (e.target === e.currentTarget) dialog.current?.close();
      }}>
        <img src={src} alt={alt} referrerPolicy="no-referrer" />
        {controls}
        <button className="pd-close-image" aria-label="关闭大图" onClick={() => dialog.current?.close()}>×</button>
      </dialog>
    </div>
  );
}

function Facts({ rows }: { rows: [string, string | number | undefined][] }) {
  const visible = rows.filter(([, value]) => value != null && value !== "");
  if (!visible.length) return null;
  return (
    <dl className="pd-facts">
      {visible.map(([label, value]) => (
        <div key={label}><dt>{label}</dt><dd>{value}</dd></div>
      ))}
    </dl>
  );
}

function Sources({ item }: { item: Product }) {
  const [active, setActive] = useState(0);
  const sources = item.sources ?? [];
  const selected = active < sources.length ? active : 0;
  const source = sources[selected];
  if (!source) return null;
  const headline = source.headline !== item.tagline && source.headline !== item.name && source.headline;
  const excerpt = source.excerpt !== item.summary && source.excerpt;
  const dateLabel = date(source.verifiedAt || source.refreshedAt);
  const specs = source.specs?.filter((s) => s.label && s.value);
  const highlights = source.highlights?.filter((h) => h.title || h.body);
  return (
    <section className="pd-sources">
      <div className="pd-sources-head">
        <h4>{sources.length > 1 ? "资料来源" : source.name || "资料来源"}</h4>
        {source.url && source.url !== item.url && <a href={source.url} {...external}>查看原文 ↗</a>}
        {dateLabel && <time>{dateLabel}</time>}
      </div>
      {sources.length > 1 && (
        <div className="pd-source-tabs" role="group" aria-label="资料来源">
          {sources.map((entry, i) => (
            <button key={entry.url || i} aria-pressed={i === selected} onClick={() => setActive(i)}>
              {entry.name || "来源 " + (i + 1)}
            </button>
          ))}
        </div>
      )}
      {headline && <h5>{headline}</h5>}
      {excerpt && <p>{excerpt}</p>}
      {source.note && <p>{source.note}</p>}
      {source.facts?.length ? <p className="pd-source-facts">{source.facts.join(" · ")}</p> : null}
      <Facts rows={[
        ["版本", source.version], ["发货", source.shipping], ["评分", source.rating],
        ["评价", source.reviews], ["积分", source.points], ["评论", source.comments],
      ]} />
      {highlights?.length ? (
        <section>
          <h4>功能亮点</h4>
          <ul className="pd-highlights">
            {highlights.map((entry, i) => (
              <li key={i}>
                {entry.title && <strong>{entry.title}</strong>}
                {entry.body && entry.body !== entry.title && <p>{entry.body}</p>}
              </li>
            ))}
          </ul>
        </section>
      ) : null}
      {specs?.length ? <section>
        <h4>产品规格</h4>
        <dl className="pd-specs">
          {specs.map((entry, i) => <div key={i}><dt>{entry.label}</dt><dd>{entry.value}</dd></div>)}
        </dl>
      </section> : null}
    </section>
  );
}

function checkedAt(value?: string) {
  return value ? value.slice(5, 16).replace("T", " ") : "暂无数据";
}

function MarketInfo({ data, status }: { data: Products; status: string }) {
  const dialog = useRef<HTMLDialogElement>(null);
  return (
    <div className="pd-edition pd-edition-market">
      <span>{status || "采集"} {checkedAt(data.generatedAt)}</span>
      <button type="button" onClick={() => dialog.current?.showModal()}>榜单说明</button>
      <dialog ref={dialog} className="pd-method" aria-labelledby="pd-method-title"
        onClick={e => { if (e.target === e.currentTarget) dialog.current?.close(); }}>
        <div>
          <header>
            <h3 id="pd-method-title">硬件热榜</h3>
            <button aria-label="关闭榜单说明" onClick={() => dialog.current?.close()}>×</button>
          </header>
          <p>{data.methodology?.ranking}</p>
          <p>最新发布按平台上线、新品报道或众筹启动时间排列。原有产品与价格核验记录可在资料库查阅。</p>
          <h4>来源与采集时间（北京时间）</h4>
          {data.coverage?.map(group => (
            <div key={group.name} className="pd-method-origin">
              <strong>{group.name}</strong><span>{group.count} 条</span>
              <time dateTime={group.updatedAt}>{checkedAt(group.updatedAt)}</time>
            </div>
          ))}
          <p>仅反映采集到的公开互动，不能代表全市场销量。来源暂时不可用时保留上次成功的数据。</p>
        </div>
      </dialog>
    </div>
  );
}

function Evidence({ item }: { item: Product }) {
  return (
    <section aria-label="来源与热度" className="pd-evidence">
      {item.sources?.map((source, i) => (
        <div key={source.url || i}>
          <header>
            <a href={source.url} title={source.headline} {...external}>{source.name} ↗</a>
            <span>{source.typeLabel} {date(source.publishedAt)}</span>
          </header>
          <div>
            {indicators(source).map(metric => <strong key={metric}>{metric}</strong>)}
            {source.pledgedJpy != null && <strong>已筹 {source.pledgedJpy.toLocaleString("zh-CN")} 日元</strong>}
            {source.metricsUrl && <a href={source.metricsUrl} {...external}>
              {source.backers != null ? "启动公告" : "查看统计"} ↗
            </a>}
            <time dateTime={source.verifiedAt}>截至 {checkedAt(source.verifiedAt)}</time>
          </div>
        </div>
      ))}
    </section>
  );
}

function MarketRow({ item, latest }: { item: Product; latest: boolean }) {
  const sources = item.sources ?? [];
  const source = latest ? sources.find(row => row.publishedAt === item.publishedAt) : sources[0];
  return (
    <span className="pd-market-meta">
      <span>{latest ? item.releaseStatus : source?.name}</span>
      {!latest && source?.typeLabel === "新上架众筹" && <span>新上架</span>}
      {(source ? indicators(source) : []).map(text => <span key={text}>{text}</span>)}
      {sources.length > 1 && <span>+{sources.length - 1} 来源</span>}
    </span>
  );
}

function Detail({ item, mode, onBack }: { item: Product; mode: Mode; onBack: () => void }) {
  const software = mode === "software";
  const main = item.sources?.[0];
  const subtitle = item.tagline || (software && main?.headline);
  const summary = item.summary || main?.excerpt;
  const link = item.website || item.url || main?.url;
  const primary = item.sources?.find(source => source.url === link) ?? main;
  const action = software ? "查看发布页" : item.website || !item.marketEvent ? "访问官网"
    : primary?.name === "IT之家" ? "阅读报道" : primary?.backers != null ? "查看众筹" : "查看发布页";
  const vendor = item.company && (software ? "发布者 " : "") + item.company;
  return (
    <article className="pd-product-detail" aria-label={item.name + " 详情"}>
      <button className="pd-back" onClick={onBack}>‹ 返回榜单</button>
      <header className="pd-detail-head">
        <Mark src={logo(item)} label={item.name} fallbackSrc={item.gallery?.[0]} />
        <div>
          <h3>{item.name}</h3>
          <p>{[item.category, vendor].filter(Boolean).join(" · ")}</p>
        </div>
        {link && <a href={link} {...external}>{action} ↗</a>}
      </header>
      <div className="pd-detail-copy">
        {summary && <p>{summary}</p>}
        {subtitle && subtitle !== summary && <p lang="en">{subtitle}</p>}
      </div>
      {!!item.tags?.length && (
        <div className="pd-detail-tags">{item.tags.map((tag) => <span key={tag}>{tag}</span>)}</div>
      )}
      {item.marketEvent ? <Evidence item={item} /> : !software && (
        <Facts rows={[
          ["参考价", item.priceLabel || main?.price],
          ["销售状态", item.availability || main?.stock],
          ["地区", item.region],
          [main?.verificationStatus === "last-known-good" ? "上次核验" : "核验日期", date(item.verifiedAt || main?.verifiedAt)],
        ]} />
      )}
      <Gallery item={item} />
      {item.useCase && <section className="pd-scenario"><h4>使用示例</h4><p>{item.useCase}</p></section>}
      {item.marketEvent ? null : software && item.sources?.length === 1 && main?.url === item.url && !main?.highlights?.length &&
        !main?.specs?.length && main?.excerpt === summary && main?.headline === subtitle ? (
        <Facts rows={[["发布平台", main?.name], ["发布时间", date(item.publishedAt)], ["收录", main?.note]]} />
      ) : (
        <>
          {software && <Facts rows={[["发布时间", date(item.publishedAt)]]} />}
          <Sources item={item} />
        </>
      )}
    </article>
  );
}

export function ProductsPage() {
  const [mode, setMode] = useState<Mode>("software");
  const [requestedView, setView] = useState<HardwareView>();
  const [query, setQuery] = useState("");
  const [selectedId, setSelectedId] = useState("");
  const [open, setOpen] = useState(false);
  const list = useRef<HTMLElement>(null);
  const software = useBoard<Products>("software", mode === "software");
  const hardware = useBoard<Products>("hardware", mode === "hardware");
  const resource = mode === "software" ? software : hardware;
  const data = resource.data;
  const all = data?.products ?? [];
  const term = query.trim().toLocaleLowerCase();
  const market = mode === "hardware" && !!data?.coverage?.length;
  const browsing = market && !term;
  const view = requestedView ?? (all.some(item => item.heatRank) ? "hot"
    : hardwareList(all, "latest").length ? "latest" : "catalog");
  const items = browsing ? hardwareList(all, view) : all.filter((item) =>
    [item.name, item.company, item.category, item.summary, item.tagline, item.useCase, ...(item.tags ?? [])]
      .join(" ").toLocaleLowerCase().includes(term),
  );
  const selected = items.find((item) => identify(item) === selectedId) ?? items[0];
  const reset = (value: string) => {
    setQuery(value);
    setSelectedId("");
    setOpen(false);
    list.current?.scrollTo({ top: 0 });
  };
  const meta = [
    mode === "software" ? "Product Hunt" : "硬件资料库",
    data?.sourceWeek?.replace(/^(\d{4})-W0?(\d+)$/, "$1 年第 $2 周"),
    [resource.status || "更新", date(data?.generatedAt)].filter(Boolean).join(" "),
  ];
  return (
    <section className="pd-products-page" data-open={open && !!selected}>
      <header className="pd-product-toolbar">
        <Tabs label="产品榜单" className="pd-mode-tabs" value={mode} items={modeOptions}
          onChange={(next) => { if (next !== mode) { setMode(next); reset(""); } }} />
        {market ? <MarketInfo data={data} status={resource.status} /> :
          <span className="pd-edition">{data ? meta.filter(Boolean).join(" · ") : ""}</span>}
        <label className="pd-product-search">
          <svg width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden>
            <circle cx="8.4" cy="8.4" r="5.9" /><path d="m13 13 4.4 4.4" strokeLinecap="round" />
          </svg>
          <input aria-label="搜索产品" type="search" value={query} placeholder="搜索产品、场景或标签"
            onChange={(e) => reset(e.target.value)} />
        </label>
      </header>
      {items.length || browsing ? (
        <div className="pd-product-board">
          <section className="pd-product-list" aria-label="产品列表" ref={list}>
            <div className="pd-list-head">
              {browsing ? (
                <Tabs className="pd-hardware-views" label="硬件排序" items={hardwareViews} value={view}
                  onChange={next => { if (view !== next) { setView(next); reset(""); } }} />
              ) : <span>{term ? "搜索结果" : mode === "software" ? "本期发布" : "资料库"}</span>}
              <span>{items.length} 款产品</span>
            </div>
            {!selected && <p className="pd-view-empty" role="status">暂无符合条件的硬件</p>}
            {items.map((item) => {
              const id = identify(item);
              return (
                <button key={id} aria-pressed={item === selected} className="pd-product-row" data-market={!!item.marketEvent}
                  onClick={() => {
                    setSelectedId(id);
                    setOpen(true);
                    requestAnimationFrame(() => {
                      const back = list.current?.parentElement?.querySelector<HTMLButtonElement>(".pd-back");
                      if (back?.offsetWidth) back.focus({ preventScroll: true });
                    });
                  }}>
                  <span className="pd-thumb">
                    <Mark src={logo(item)} label={item.name} fallbackSrc={item.gallery?.[0]} />
                    {browsing && view === "hot" && item.heatRank && (
                      <span className="pd-rank">{String(item.heatRank).padStart(2, "0")}</span>
                    )}
                  </span>
                  <span className="pd-row-copy">
                    <span className="pd-product-title">
                      <strong>{item.name}</strong>
                      {mode === "hardware" && !item.marketEvent
                        ? item.priceLabel && <span>{item.priceLabel}</span>
                        : item.publishedAt && (
                          <time title={item.releaseStatus} dateTime={item.publishedAt}>{item.publishedAt.slice(5, 10)}</time>
                        )}
                    </span>
                    <span className="pd-row-desc">{item.summary || item.tagline || item.category}</span>
                    {item.marketEvent && <MarketRow item={item} latest={browsing && view === "latest"} />}
                  </span>
                </button>
              );
            })}
          </section>
          {selected && <Detail key={identify(selected)} mode={mode} item={selected} onBack={() => {
            setOpen(false);
            requestAnimationFrame(() => list.current?.querySelector<HTMLButtonElement>('[aria-pressed="true"]')?.focus());
          }} />}
        </div>
      ) : (
        <div className="pd-product-empty" role="status">
          {resource.loading ? "正在加载产品…" : term ? "没有匹配的产品" : resource.error || "本期暂无产品"}
          {term && <button onClick={() => reset("")}>清空搜索</button>}
        </div>
      )}
    </section>
  );
}
