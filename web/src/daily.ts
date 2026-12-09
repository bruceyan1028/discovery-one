/** 日报 data: the day's AI hot terms, the stocks tied to AI, and the highest-scored items of the day */

/** the brief the daily job just wrote (dev, /api/daily/latest): the workbench shows it
    without waiting for a new snapshot to be baked into the image */
export type LiveBrief = {
  date: string;
  title: string;
  intro: string;
  bullets: { title: string; text: string }[];
  signals: { title: string; cn?: string; source?: string; url?: string }[];
};

/** the hot list is concrete items: each one links to its entry in the score list below */
export type HotItem = { id: string; heat: number };

export const HOT: HotItem[] = [
  { id: 'p1', heat: 98 },
  { id: 'x1', heat: 92 },
  { id: 'v1', heat: 89 },
  { id: 'c1', heat: 87 },
  { id: 'a2', heat: 84 },
  { id: 'h1', heat: 81 },
];

/** the words the cloud paints; they follow the day's themes */
export type Keyword = { term: string; term_zh?: string; heat: number; delta: number };

export const KEYWORDS: Keyword[] = [
  { term: '端侧模型', heat: 98, delta: 12 },
  { term: '推理扩展', heat: 91, delta: 7 },
  { term: '智能体', heat: 88, delta: -3 },
  { term: '世界模型', heat: 82, delta: 15 },
  { term: 'HBM 供给', heat: 76, delta: 9 },
  { term: '稀疏注意力', heat: 71, delta: 4 },
  { term: '长上下文', heat: 66, delta: -2 },
  { term: 'NPU', heat: 63, delta: 6 },
  { term: '评测集', heat: 58, delta: 3 },
  { term: '开源权重', heat: 54, delta: -5 },
  { term: '机器人仿真', heat: 49, delta: 8 },
  { term: '算力租赁', heat: 45, delta: 1 },
  { term: '合成数据', heat: 41, delta: -1 },
  { term: '语音模型', heat: 37, delta: 2 },
  { term: '推理芯片', heat: 34, delta: 5 },
  { term: 'RAG', heat: 30, delta: -4 },
  { term: '多模态', heat: 28, delta: 0 },
  { term: '安全对齐', heat: 24, delta: 1 },
];

export type MarketId = 'us' | 'cn' | 'hk';
export type Stock = { name: string; code: string; price: number; pct: number; mark: string; tone: string; logo?: string };

export const MARKETS: { id: MarketId; label: string; cur: string; open: string; close: string; zone: string }[] = [
  { id: 'us', label: '美股', cur: '$', open: '09:30', close: '16:00', zone: '美东时间' },
  { id: 'cn', label: 'A 股', cur: '¥', open: '09:30', close: '15:00', zone: '北京时间' },
  { id: 'hk', label: '港股', cur: 'HK$', open: '09:30', close: '16:00', zone: '香港时间' },
];

export const STOCKS: Record<MarketId, Stock[]> = {
  us: [
    { name: '英伟达', code: 'NVDA', price: 148.62, pct: 2.41, mark: 'N', tone: '#76b900', logo: 'logos/nvidia.svg' },
    { name: 'AMD', code: 'AMD', price: 162.18, pct: -1.46, mark: 'A', tone: '#ed1c24', logo: 'logos/amd.svg' },
    { name: 'Anthropic', code: 'ANTH', price: 315.0, pct: 3.12, mark: 'A', tone: '#d97757', logo: 'logos/anthropic.svg' },
    { name: '微软', code: 'MSFT', price: 462.3, pct: 0.58, mark: 'M', tone: '#0078d4', logo: 'logos/microsoft.svg' },
    { name: '谷歌', code: 'GOOGL', price: 187.45, pct: -0.32, mark: 'G', tone: '#4285f4', logo: 'logos/google.svg' },
    { name: 'Meta', code: 'META', price: 618.9, pct: 1.12, mark: 'M', tone: '#0866ff', logo: 'logos/meta.svg' },
    { name: '特斯拉', code: 'TSLA', price: 412.35, pct: 0.94, mark: 'T', tone: '#e82127', logo: 'logos/tesla.svg' },
    { name: '苹果', code: 'AAPL', price: 236.8, pct: 0.44, mark: 'A', tone: '#0f0f10', logo: 'logos/apple.svg' },
  ],
  cn: [
    { name: '宇树科技', code: '688888', price: 128.5, pct: 4.66, mark: '宇', tone: '#111111', logo: 'logos/unitree.png' },
    { name: '摩尔线程', code: '688795', price: 168.2, pct: 3.35, mark: '摩', tone: '#e4572e', logo: 'logos/mthreads.png' },
    { name: '寒武纪', code: '688256', price: 612.5, pct: 3.92, mark: '寒', tone: '#c0392b', logo: 'logos/cambricon.png' },
    { name: '沐曦股份', code: '688799', price: 88.4, pct: 2.18, mark: '沐', tone: '#0f7bd4', logo: 'logos/metax.png' },
    { name: '中芯国际', code: '688981', price: 96.3, pct: 1.55, mark: '芯', tone: '#0f62fe', logo: 'logos/smic.png' },
    { name: '海光信息', code: '688041', price: 139.6, pct: 0.43, mark: '海', tone: '#2e8b8b', logo: 'logos/hygon.png' },
    { name: '中际旭创', code: '300308', price: 164.2, pct: 2.15, mark: '中', tone: '#c23e1c', logo: 'logos/innolight.png' },
    { name: '新易盛', code: '300502', price: 118.76, pct: 1.87, mark: '新', tone: '#7a5bd0', logo: 'logos/eoptolink.png' },
  ],
  hk: [
    { name: '阿里巴巴', code: '9988', price: 118.4, pct: 1.63, mark: '阿', tone: '#ff6a00', logo: 'logos/alibaba.svg' },
    { name: '腾讯控股', code: '0700', price: 512.0, pct: 0.97, mark: '腾', tone: '#1f9d55', logo: 'logos/tencent.svg' },
    { name: '百度集团', code: '9888', price: 96.2, pct: -0.52, mark: '百', tone: '#2932e1', logo: 'logos/baidu.svg' },
    { name: '小米集团', code: '1810', price: 54.7, pct: 0.29, mark: '米', tone: '#ff6900', logo: 'logos/xiaomi.svg' },
    { name: '快手', code: '1024', price: 58.9, pct: -0.81, mark: '快', tone: '#ff5000', logo: 'logos/kuaishou.svg' },
    { name: '智谱', code: '02513', price: 92.4, pct: 5.22, mark: '智', tone: '#6a5cff', logo: 'logos/zhipu.png' },
    { name: 'MiniMax', code: '02590', price: 68.3, pct: 4.11, mark: 'M', tone: '#5b8def', logo: 'logos/minimax.png' },
    { name: '地平线机器人', code: '9660', price: 8.42, pct: 2.31, mark: '地', tone: '#6c5ce7', logo: 'logos/horizon.png' },
  ],
};

/** a deterministic intraday walk: from the local open to the current price, in n points */
const hash = (s: string) => {
  let h = 2166136261;
  for (const c of s) h = ((h ^ c.charCodeAt(0)) * 16777619) >>> 0;
  return h;
};

export function intraday(st: Stock, n = 48): number[] {
  let v = hash(st.code) || 1;
  const rnd = () => {
    v = (v * 1664525 + 1013904223) >>> 0;
    return v / 4294967296;
  };
  const open = st.price / (1 + st.pct / 100);
  const out: number[] = [];
  let p = open;
  for (let i = 0; i < n; i++) {
    const k = i / (n - 1);
    const target = open + (st.price - open) * k;
    p += (target - p) * 0.35 + (rnd() - 0.5) * open * 0.004;
    out.push(p);
  }
  out[0] = open;
  out[n - 1] = st.price;
  return out;
}

/** a signal source shown as a small round mark under an item's score */
export type SourcePill = { name: string; mark: string; tone: string; logo?: string | null };

/** the day's highest-scored items: article id, AI score out of 100, and why it scored */
export const TOP: { id: string; score: number; why: string; sources: SourcePill[] }[] = [
  {
    id: 'p1',
    score: 96,
    why: '方法清晰、结论可复现，直接影响推理成本预期',
    sources: [
      { name: 'arXiv', mark: 'ar', tone: '#B31B1B' },
      { name: '科技爱好者周刊', mark: '科', tone: '#c79ad6' },
      { name: '@lilianweng', mark: 'L', tone: '#a3b5a6' },
    ],
  },
  {
    id: 'x1',
    score: 92,
    why: '来自一线研究者的判断，与今日热搜词高度重合',
    sources: [
      { name: 'X · @karpathy', mark: 'K', tone: '#9aa3b5' },
      { name: 'Latent Space', mark: 'LS', tone: '#b5a3d8' },
      { name: 'Stratechery', mark: 'S', tone: '#a3b8c9' },
    ],
  },
  {
    id: 'v1',
    score: 89,
    why: '演示扎实，并指出了失败案例与落地路径',
    sources: [
      { name: 'YouTube · Two Minute Papers', mark: '2', tone: '#e8a49c' },
      { name: 'Hacker News', mark: 'Y', tone: '#f0b27a' },
    ],
  },
  {
    id: 'c1',
    score: 87,
    why: '三位工程师的数据与分歧都交代清楚',
    sources: [
      { name: '硅谷 101', mark: '硅', tone: '#c9a3d8' },
      { name: 'Latent Space', mark: 'LS', tone: '#b5a3d8' },
      { name: '机器之心', mark: '机', tone: '#c49a82' },
    ],
  },
  {
    id: 'a2',
    score: 84,
    why: '给出了代理时代聚合权的可检验框架',
    sources: [
      { name: 'Stratechery', mark: 'S', tone: '#a3b8c9' },
      { name: 'X · @simonw', mark: 'S', tone: '#b5a39a' },
      { name: 'Hacker News', mark: 'Y', tone: '#f0b27a' },
      { name: '少数派', mark: '少', tone: '#9ab8e0' },
      { name: 'The New Yorker', mark: 'N', tone: '#a3a3b8' },
    ],
  },
  {
    id: 'h1',
    score: 81,
    why: '原文与评论都有细节，可操作性强',
    sources: [
      { name: 'Hacker News', mark: 'Y', tone: '#f0b27a' },
      { name: 'GitHub', mark: 'GH', tone: '#7a7a80' },
      { name: 'X · @jgrahamc', mark: 'J', tone: '#a3b5a6' },
      { name: 'Product Hunt', mark: 'P', tone: '#c49a82' },
    ],
  },
];
