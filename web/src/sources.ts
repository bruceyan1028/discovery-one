/** 信号源: the feeds behind each platform, grouped the way 平台聚合 groups its stories, plus the channels' introductions */

import type { CatId } from "./articles";
import { CHANNELS } from "./channels";

export type Source = {
  id: string;
  name: string;
  /** the address or account, in the platform's own voice */
  handle: string;
  note: string;
  /** how often it posts, and when it last did */
  cadence: string;
  fresh: string;
  /** items it brought in today */
  count: number;
  on: boolean;
  /** the source's avatar under public/logos/sources, when one is known */
  logo?: string | null;
  /** the reader-facing site (never a feed endpoint); the row opens this */
  website?: string;
};

export type SourceGroup = { cat: CatId; items: Source[] };

export const SOURCE_GROUPS: SourceGroup[] = [
  {
    cat: "article",
    items: [
      {
        id: "a-stratechery",
        name: "Stratechery",
        handle: "stratechery.com · Ben Thompson",
        note: "平台、聚合与 AI 商业模式的长期观察",
        cadence: "每周三更",
        fresh: "2 小时前",
        count: 3,
        on: true,
      },
      {
        id: "a-info",
        name: "The Information",
        handle: "theinformation.com",
        note: "硅谷一线的人事、融资与产品情报",
        cadence: "每日",
        fresh: "5 小时前",
        count: 6,
        on: true,
      },
      {
        id: "a-late",
        name: "晚点 LatePost",
        handle: "latepost.com",
        note: "中国科技公司的组织与战略报道",
        cadence: "每日",
        fresh: "昨天 22:14",
        count: 4,
        on: false,
      },
      {
        id: "a-mit",
        name: "MIT Technology Review",
        handle: "technologyreview.com",
        note: "AI 研究与产业的长文解释",
        cadence: "每周",
        fresh: "昨天 09:02",
        count: 2,
        on: false,
      },
    ],
  },
  {
    cat: "wechat",
    items: [
      {
        id: "w-jqzx",
        name: "机器之心",
        handle: "公众号 · 每日 8 篇",
        note: "论文、模型与开源项目的快速跟进",
        cadence: "每日",
        fresh: "1 小时前",
        count: 8,
        on: true,
      },
      {
        id: "w-lzw",
        name: "量子位",
        handle: "公众号 · 每日 6 篇",
        note: "产品发布与行业动态的中文首发",
        cadence: "每日",
        fresh: "2 小时前",
        count: 6,
        on: true,
      },
      {
        id: "w-hwdjs",
        name: "海外独角兽",
        handle: "公众号 · 每周 3 篇",
        note: "海外 AI 公司的一手访谈与拆解",
        cadence: "每周",
        fresh: "昨天 20:30",
        count: 2,
        on: false,
      },
      {
        id: "w-jzgn",
        name: "甲子光年",
        handle: "公众号 · 每周 4 篇",
        note: "AI 与产业的交叉报道",
        cadence: "每周",
        fresh: "2 天前",
        count: 1,
        on: false,
      },
    ],
  },
  {
    cat: "paper",
    items: [
      {
        id: "p-arxiv-ai",
        name: "arXiv cs.AI",
        handle: "arxiv.org/list/cs.AI",
        note: "每日新提交的 AI 论文",
        cadence: "每日 08:00",
        fresh: "今天 08:00",
        count: 42,
        on: true,
      },
      {
        id: "p-arxiv-cl",
        name: "arXiv cs.CL",
        handle: "arxiv.org/list/cs.CL",
        note: "自然语言处理、评测与对齐",
        cadence: "每日 08:00",
        fresh: "今天 08:00",
        count: 28,
        on: true,
      },
      {
        id: "p-s2",
        name: "Semantic Scholar",
        handle: "semanticscholar.org",
        note: "引用网络里的高影响力新论文",
        cadence: "实时",
        fresh: "36 分钟前",
        count: 12,
        on: false,
      },
      {
        id: "p-pwc",
        name: "Papers with Code",
        handle: "paperswithcode.com",
        note: "论文附带代码与榜单复现",
        cadence: "每日",
        fresh: "4 小时前",
        count: 9,
        on: true,
      },
    ],
  },
  {
    cat: "video",
    items: [
      {
        id: "v-2mp",
        name: "Two Minute Papers",
        handle: "YouTube · 每周 2 期",
        note: "用五分钟讲清一篇新论文",
        cadence: "每周",
        fresh: "昨天 18:20",
        count: 2,
        on: true,
      },
      {
        id: "v-lm",
        name: "跟李沐学 AI",
        handle: "Bilibili · 不定期",
        note: "论文精读与工程实践",
        cadence: "不定期",
        fresh: "3 天前",
        count: 1,
        on: true,
      },
      {
        id: "v-deepmind",
        name: "Google DeepMind",
        handle: "YouTube · 官方频道",
        note: "研究发布与演示视频",
        cadence: "每周",
        fresh: "昨天 23:05",
        count: 1,
        on: false,
      },
      {
        id: "v-aie",
        name: "AI Explained",
        handle: "YouTube · 每周 1 期",
        note: "模型能力与评测的独立解读",
        cadence: "每周",
        fresh: "2 天前",
        count: 1,
        on: false,
      },
    ],
  },
  {
    cat: "podcast",
    items: [
      {
        id: "c-latent",
        name: "Latent Space",
        handle: "latent.space · 每周 1 期",
        note: "工程师视角的模型与基础设施访谈",
        cadence: "每周",
        fresh: "昨天 07:40",
        count: 1,
        on: true,
      },
      {
        id: "c-zxj",
        name: "张小珺商业访谈录",
        handle: "小宇宙 · 双周",
        note: "中国 AI 创业者与投资人的长访谈",
        cadence: "双周",
        fresh: "3 天前",
        count: 1,
        on: true,
      },
      {
        id: "c-twiml",
        name: "The TWIML AI Podcast",
        handle: "twimlai.com · 每周 2 期",
        note: "研究者访谈与方法拆解",
        cadence: "每周",
        fresh: "昨天 15:12",
        count: 2,
        on: false,
      },
    ],
  },
  {
    cat: "x",
    items: [
      {
        id: "x-karpathy",
        name: "Andrej Karpathy",
        handle: "@karpathy",
        note: "模型训练、教育与开源的第一现场",
        cadence: "实时",
        fresh: "12 分钟前",
        count: 5,
        on: true,
      },
      {
        id: "x-sama",
        name: "Sam Altman",
        handle: "@sama",
        note: "OpenAI 的产品与公司动态",
        cadence: "实时",
        fresh: "1 小时前",
        count: 3,
        on: true,
      },
      {
        id: "x-anthropic",
        name: "Anthropic",
        handle: "@AnthropicAI",
        note: "Claude 与安全研究的官方发布",
        cadence: "实时",
        fresh: "3 小时前",
        count: 2,
        on: true,
      },
      {
        id: "x-gdm",
        name: "Google DeepMind",
        handle: "@GoogleDeepMind",
        note: "Gemini 与研究进展",
        cadence: "实时",
        fresh: "4 小时前",
        count: 2,
        on: false,
      },
    ],
  },
  {
    cat: "hn",
    items: [
      {
        id: "h-front",
        name: "AI 前排",
        handle: "news.ycombinator.com · 200 分以上",
        note: "按分数过滤的 AI 讨论",
        cadence: "实时",
        fresh: "8 分钟前",
        count: 7,
        on: true,
      },
      {
        id: "h-show",
        name: "Show HN",
        handle: "news.ycombinator.com/show",
        note: "独立开发者的 AI 工具与实验",
        cadence: "每日",
        fresh: "5 小时前",
        count: 6,
        on: true,
      },
      {
        id: "h-new",
        name: "Newest",
        handle: "news.ycombinator.com/newest",
        note: "AI 关键词的实时新帖",
        cadence: "实时",
        fresh: "2 分钟前",
        count: 23,
        on: false,
      },
    ],
  },
  {
    cat: "xhs",
    items: [
      {
        id: "n-guo",
        name: "硅基观察",
        handle: "小红书 · 1.2 万粉丝",
        note: "模型实测与上手笔记",
        cadence: "每日",
        fresh: "2 小时前",
        count: 4,
        on: true,
      },
      {
        id: "n-huang",
        name: "AI 产品黄叔",
        handle: "小红书 · 8600 粉丝",
        note: "AI 产品的体验拆解",
        cadence: "每日",
        fresh: "6 小时前",
        count: 3,
        on: false,
      },
      {
        id: "n-bd",
        name: "大模型观察站",
        handle: "小红书 · 2.4 万粉丝",
        note: "发布会要点与跑分图",
        cadence: "每日",
        fresh: "1 小时前",
        count: 5,
        on: true,
      },
    ],
  },
];

/** the channel introductions at the top of the page, in the sidebar's order */
export type ChannelIntro = {
  id: string;
  label: string;
  tone: string;
  blurb: string;
  weekly: number;
  subs: number;
  on: boolean;
};

const COPY: Record<string, { blurb: string; weekly: number; subs: number; on: boolean }> = {
  law: {
    blurb:
      "法院、律所与合规一线的 AI 落地信号：从判决摘要工具到合同审查，追踪判例、监管口径与工具采购如何重新划分法律工作的分工。",
    weekly: 14,
    subs: 1240,
    on: false,
  },
  edge: {
    blurb:
      "手机、PC 与可穿戴上的模型、芯片和端侧部署进展，关注量化压缩、功耗与推理速度在真实设备上的取舍，以及端云之间的任务怎么分。",
    weekly: 9,
    subs: 2086,
    on: true,
  },
  geo: {
    blurb:
      "各国 AI 政策、出口管制与产业扶持的横向观察，比较不同市场在算力、数据与人才上的真实约束，以及监管风向对产品落地的影响。",
    weekly: 6,
    subs: 873,
    on: false,
  },
  model: {
    blurb:
      "头部实验室的发布节奏、路线图与关键人事，记录模型能力、价格与开源策略之间的来回拉扯，也追一追团队重组背后的信号。",
    weekly: 18,
    subs: 3412,
    on: true,
  },
  fund: {
    blurb:
      "AI 初创的融资、并购与估值变化，按周汇总交易背后的技术叙事与收入验证，区分真实增长和只靠融资讲出来的故事。",
    weekly: 11,
    subs: 1587,
    on: false,
  },
  product: {
    blurb:
      "AI 产品的交互、落地与增长案例，拆解从功能设计到付费转化的每一步，看什么样的应用在发布热度过去之后还留得住用户。",
    weekly: 10,
    subs: 1902,
    on: true,
  },
};

export const CHANNEL_INTROS: ChannelIntro[] = CHANNELS.map((c) => ({
  id: c.id,
  label: c.label,
  tone: c.tone,
  ...(COPY[c.id] ?? { blurb: "", weekly: 0, subs: 0, on: false }),
}));

/** the source a platform's mark stands for, in the platform's own colour */
export const sourceInitial = (src: Source) => src.name.replace(/^The\s+/i, "").charAt(0).toUpperCase();

/** plain ASCII: one or two letters must start a word ("x" never hides inside "arXiv"), three or more may sit
    anywhere ("pathy" finds Karpathy); CJK matches as a substring throughout */
export const matchText = (text: string, q: string) => {
  if (!q) return false;
  const s = text.toLowerCase();
  if (/^[\x20-\x7e]+$/.test(q)) {
    if (q.length >= 3) return s.includes(q);
    const esc = q.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    return new RegExp(`(^|[^a-z0-9])${esc}`).test(s);
  }
  return s.includes(q);
};

/** a feed answers a query on its name and address; descriptions join in once the query is a real word or phrase */
export const matchSource = (src: Source, q: string) =>
  matchText(src.name, q) || matchText(src.handle, q) || (q.length > 1 && matchText(src.note, q));
