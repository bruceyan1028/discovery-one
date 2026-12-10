/** 日报 data: the day's AI hot terms, the stocks tied to AI, and the highest-scored items of the day */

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

export const MARKETS: { id: MarketId; label: string; cur: string; open: string; close: string; zone: string }[] = [
  { id: 'us', label: '美股', cur: '$', open: '09:30', close: '16:00', zone: '美东时间' },
  { id: 'cn', label: 'A 股', cur: '¥', open: '09:30', close: '15:00', zone: '北京时间' },
  { id: 'hk', label: '港股', cur: 'HK$', open: '09:30', close: '16:00', zone: '香港时间' },
];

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
