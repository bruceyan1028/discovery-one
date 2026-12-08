import { useEffect, useState } from "react";
import s from "./InsightsBoard.module.css";
import { Icon } from "./Icon";

type Model = {
  rank: number;
  name: string;
  org: string;
  elo: number;
  delta: number;
  category: string;
  cost_1m: number;
};

type Repo = {
  name: string;
  platform: "github" | "huggingface";
  stars?: number;
  stars_today?: number;
  downloads?: string;
  downloads_week?: string;
  description: string;
  language?: string;
  task?: string;
  url: string;
};

type FundingEvent = {
  company: string;
  round: string;
  amount_usd: number;
  valuation_usd: number;
  lead: string;
  date: string;
  category: string;
};

type Product = {
  name: string;
  company: string;
  category: string;
  users: string;
  trend: "up" | "down" | "stable";
  score: number;
};

function formatMoney(usd: number): string {
  if (usd >= 1e9) return `$${(usd / 1e9).toFixed(1)}B`;
  if (usd >= 1e6) return `$${(usd / 1e6).toFixed(0)}M`;
  return `$${usd}`;
}

export function InsightsBoard() {
  const [models, setModels] = useState<Model[]>([]);
  const [repos, setRepos] = useState<Repo[]>([]);
  const [funding, setFunding] = useState<FundingEvent[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    Promise.all([
      fetch("/api/insights/models").then((r) => r.json()),
      fetch("/api/insights/repos").then((r) => r.json()),
      fetch("/api/insights/funding").then((r) => r.json()),
      fetch("/api/insights/products").then((r) => r.json()),
    ])
      .then(([m, r, f, p]) => {
        setModels(m.models || []);
        setRepos(r.repos || []);
        setFunding(f.events || []);
        setProducts(p.products || []);
        setLoading(false);
      })
      .catch(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className={s.board}>
        <div className={s.head}>
          <div className={s.headTitle}>数据看板</div>
        </div>
        <div className={s.empty}>加载中...</div>
      </div>
    );
  }

  return (
    <div className={s.board}>
      <div className={s.head}>
        <div className={s.headLeft}>
          <div className={s.headTitle}>数据看板</div>
          <div className={s.headSub}>AI 行业数据与趋势</div>
        </div>
      </div>

      <div className={s.scroll}>
        <div className={s.grid}>
          {/* Model Leaderboard */}
          <section className={s.section}>
            <div className={s.sectionHead}>
              <Icon id="trophy" className={s.sectionIcon} />
              <h3 className={s.sectionTitle}>模型榜单</h3>
              <span className={s.sectionNote}>LMSYS Arena</span>
            </div>
            <div className={s.table}>
              <div className={s.tableHead}>
                <div className={s.thRank}>#</div>
                <div className={s.thModel}>模型</div>
                <div className={s.thElo}>ELO</div>
                <div className={s.thCost}>成本</div>
              </div>
              {models.map((m) => (
                <div key={m.rank} className={s.tableRow}>
                  <div className={s.tdRank}>{m.rank}</div>
                  <div className={s.tdModel}>
                    <div className={s.modelName}>{m.name}</div>
                    <div className={s.modelOrg}>{m.org}</div>
                  </div>
                  <div className={s.tdElo}>
                    <span className={s.eloVal}>{m.elo}</span>
                    {m.delta !== 0 && (
                      <span className={m.delta > 0 ? s.deltaUp : s.deltaDown}>
                        {m.delta > 0 ? `+${m.delta}` : m.delta}
                      </span>
                    )}
                  </div>
                  <div className={s.tdCost}>
                    {m.cost_1m === 0 ? (
                      <span className={s.costFree}>开源</span>
                    ) : (
                      `$${m.cost_1m}/1M`
                    )}
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* Trending Repos */}
          <section className={s.section}>
            <div className={s.sectionHead}>
              <Icon id="star" className={s.sectionIcon} />
              <h3 className={s.sectionTitle}>开源热榜</h3>
              <span className={s.sectionNote}>GitHub · HuggingFace</span>
            </div>
            <div className={s.repoList}>
              {repos.map((r, i) => (
                <a key={i} href={r.url} target="_blank" rel="noopener noreferrer" className={s.repoCard}>
                  <div className={s.repoHead}>
                    <div className={s.repoName}>{r.name}</div>
                    <div className={s.repoBadge}>
                      {r.platform === "github" ? (
                        <>
                          <Icon id="star" className={s.repoIcon} />
                          {r.stars_today}
                        </>
                      ) : (
                        <>
                          <Icon id="download" className={s.repoIcon} />
                          {r.downloads_week}
                        </>
                      )}
                    </div>
                  </div>
                  <div className={s.repoDesc}>{r.description}</div>
                  <div className={s.repoMeta}>
                    {r.language && <span className={s.repoLang}>{r.language}</span>}
                    {r.task && <span className={s.repoTask}>{r.task}</span>}
                    {r.platform === "github" && r.stars && (
                      <span className={s.repoTotal}>{(r.stars / 1000).toFixed(1)}k ★</span>
                    )}
                  </div>
                </a>
              ))}
            </div>
          </section>

          {/* Funding Events */}
          <section className={s.section}>
            <div className={s.sectionHead}>
              <Icon id="dollar" className={s.sectionIcon} />
              <h3 className={s.sectionTitle}>融资动态</h3>
              <span className={s.sectionNote}>近期轮次</span>
            </div>
            <div className={s.fundList}>
              {funding.map((f, i) => (
                <div key={i} className={s.fundCard}>
                  <div className={s.fundHead}>
                    <div className={s.fundCompany}>{f.company}</div>
                    <div className={s.fundAmount}>{formatMoney(f.amount_usd)}</div>
                  </div>
                  <div className={s.fundMeta}>
                    <span className={s.fundRound}>{f.round}</span>
                    <span className={s.fundCat}>{f.category}</span>
                  </div>
                  <div className={s.fundFoot}>
                    <span className={s.fundLead}>领投: {f.lead}</span>
                    <span className={s.fundDate}>{f.date.slice(5)}</span>
                  </div>
                </div>
              ))}
            </div>
          </section>

          {/* Hot Products */}
          <section className={s.section}>
            <div className={s.sectionHead}>
              <Icon id="fire" className={s.sectionIcon} />
              <h3 className={s.sectionTitle}>热门产品</h3>
              <span className={s.sectionNote}>用户规模</span>
            </div>
            <div className={s.prodList}>
              {products.map((p, i) => (
                <div key={i} className={s.prodCard}>
                  <div className={s.prodHead}>
                    <div>
                      <div className={s.prodName}>{p.name}</div>
                      <div className={s.prodCompany}>{p.company}</div>
                    </div>
                    <div className={s.prodScore}>{p.score}</div>
                  </div>
                  <div className={s.prodMeta}>
                    <span className={s.prodCat}>{p.category}</span>
                    <span className={s.prodUsers}>{p.users}</span>
                    {p.trend === "up" && <Icon id="trend-up" className={s.prodTrendUp} />}
                    {p.trend === "down" && <Icon id="trend-down" className={s.prodTrendDown} />}
                  </div>
                </div>
              ))}
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}

