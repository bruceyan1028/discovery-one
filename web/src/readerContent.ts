/** What the reader shows for each item, by kind: essays, papers, videos, podcasts, threads, HN items and notes */
import { relTime, zhTitle, type Article } from "./articles";
import { hasLiveArticle, liveView } from "./library";

export type Ai = { points: string[]; foot?: string };
export type Toc = { id: string; num: string; label: string };

const YOUTUBE_URL = /(?:youtube\.com\/(?:watch\?v=|shorts\/)|youtu\.be\/)([A-Za-z0-9_-]{11})/;

/** the 11-character video id behind a YouTube watch, short or shorts URL */
export const youtubeId = (url?: string): string => YOUTUBE_URL.exec(url ?? "")?.[1] ?? "";

export type Inline = { text: string; href?: string; bold?: boolean; italic?: boolean; code?: boolean };

export type Block =
  | { t: "p"; text: string; text_zh?: string; inlines?: Inline[] }
  | { t: "h"; id: string; num: string; title: string; title_zh?: string; level?: number }
  | { t: "quote"; text: string; text_zh?: string; inlines?: Inline[] }
  | { t: "list"; items: string[]; ordered?: boolean; itemInlines?: Inline[][]; items_zh?: string[] }
  | { t: "code"; text: string; language?: string }
  | { t: "table"; head: string[]; rows: string[][]; caption?: string }
  | { t: "eq"; text: string }
  | { t: "img"; src: string; alt?: string; caption?: string }
  | {
      t: "video";
      provider: "file" | "youtube" | "bilibili";
      src?: string;
      videoId?: string;
      poster?: string;
      caption?: string;
      page?: number;
    }
  | { t: "sheet"; frames: { n: number; bg: string }[]; caption: string };

export type Essay = {
  kind: "essay";
  logo?: string | null;
  kicker: string;
  title: string;
  titleZh?: string;
  deck: string;
  initials: string;
  author: string;
  meta: string;
  ai: Ai;
  blocks: Block[];
  toc: Toc[];
  filed: string[];
  note?: string;
};

/* papers keep whatever structure the original has: sections, subsections, equations, figures, tables, lists */
export type PaperBlock =
  | { t: "p"; text: string; text_zh?: string }
  | { t: "img"; src: string; caption?: string }
  | { t: "h"; id?: string; num?: string; title: string; title_zh?: string; sub?: boolean }
  | { t: "eq"; text: string; num?: string }
  | { t: "fig"; bg: string; caption: string }
  | { t: "table"; head: string[]; rows: string[][]; caption: string }
  | { t: "list"; items: string[] };

export type Paper = {
  kind: "paper";
  logo?: string | null;
  venue: string;
  title: string;
  titleZh?: string;
  authors: string;
  affil?: string;
  abstract: string;
  /** the Chinese abstract (translated summary) when known */
  abstractZh?: string;
  /** where the paper was accepted (arXiv comment / journal ref), when known */
  acceptedNote?: string;
  citations?: number;
  keywords?: string[];
  ai: Ai;
  body: PaperBlock[];
  toc: Toc[];
  refs: string[];
  /** shown when the full text could not be fetched */
  note?: string;
};

export type Video = {
  kind: "video";
  logo?: string | null;
  channel: string;
  title: string;
  titleZh?: string;
  meta: string;
  /** a YouTube video id: the view embeds the official player instead of simulating one */
  videoId?: string;
  poster: string;
  duration: number;
  /** the video's own description, when the collector has one */
  desc?: string;
  ai: Ai;
  analysis: { at: number; label: string; title: string; body: string }[];
  toc: Toc[];
};

export type Podcast = {
  kind: "podcast";
  logo?: string | null;
  show: string;
  title: string;
  titleZh?: string;
  meta: string;
  duration: number;
  showId?: string;
  cover?: string;
  chapters?: { at: number; label: string; title: string; body: string }[];
  deepAnalysis?: string;
  transcriptSource?: string;
  transcriptText?: string;
  transcriptTruncated?: boolean;
  /** the episode's audio file, from the feed enclosure */
  audio?: string;
  /** the episode's show notes, when the feed has them */
  notes?: string;
  ai: Ai;
  analysis: { at: number; label: string; title: string; body: string }[];
  transcript: import("./lib/podcast").Cue[];
  toc: Toc[];
};

/* X: tweets carry media and quoted posts, as the real timeline does */
export type TweetMedia =
  | { kind: "image"; bg?: string; url?: string; alt: string }
  | { kind: "video"; bg?: string; url?: string; poster?: string; duration: number; alt: string };

export type Tweet = {
  text: string;
  media?: TweetMedia[];
  quote?: { name: string; handle: string; ago: string; text: string };
  stats: { replies: string; reposts: string; likes: string; views: string };
};

export type Thread = {
  kind: "thread";
  logo?: string | null;
  name: string;
  handle: string;
  ago: string;
  verified?: boolean;
  tone: string;
  /** the line the list uses as this thread's title */
  title?: string;
  titleZh?: string;
  tweets: Tweet[];
  ai: Ai;
  toc: Toc[];
};

/* Hacker News: the submission's own text, then the AI summary and a pick of the comments */
export type Hn = {
  kind: "hn";
  logo?: string | null;
  by: string;
  when: string;
  points: string;
  comments: string;
  link?: string;
  discussionUrl?: string;
  ask: string;
  titleZh?: string;
  canTranslate?: boolean;
  translations?: Record<string, string>;
  body: string[];
  ai: Ai;
  picks: { who: string; ago: string; text: string }[];
  toc: Toc[];
};

/* 小红书: image notes and video notes */
export type Note = {
  kind: "note";
  logo?: string | null;
  author: string;
  ago: string;
  avatarSrc?: string;
  titleZh?: string;
  images?: string[];
  video?: { src?: string; poster: string; duration: number };
  caption: string;
  tags: string[];
  likes: string;
  saves: string;
  comments?: string;
  shares?: string;
  ai: Ai;
  toc: Toc[];
};

export type View = Essay | Paper | Video | Podcast | Thread | Hn | Note;

const FRAMES = [
  { n: 12, bg: "linear-gradient(178deg, #2b1a2e 0%, #7d3a34 38%, #e08a4f 62%, #3b1d18 100%)" },
  { n: 13, bg: "linear-gradient(180deg, #1a2a44 0%, #0e1a2c 55%, #050b14 100%)" },
  { n: 14, bg: "linear-gradient(180deg, #cfd0c8 0%, #9aa09a 55%, #4c5450 100%)" },
  { n: 15, bg: "radial-gradient(120% 90% at 30% 20%, #ffd9a1 0%, #c96a2e 35%, #6e2c14 70%, #2a0f08 100%)" },
  { n: 16, bg: "linear-gradient(180deg, #b9b998 0%, #8a8a66 45%, #4c4c33 100%)" },
  { n: 17, bg: "linear-gradient(160deg, #8fb3bb 0%, #4a7482 45%, #1b3038 100%)" },
];

const GUIDE = "由模型生成 · 仅供参考";

/* ── the essays: 文章 and 公众号 share this layout ─────────────────────────────── */

const ESSAYS: Record<string, Essay> = {
  a1: {
    kind: "essay",
    kicker: "Essay · On looking longer",
    title: "Slow light",
    deck: "A roll of film asks for the one thing a camera roll never will: that you wait, and that the waiting count as part of the picture.",
    initials: "HO",
    author: "Hana Okafor",
    meta: "Photographer · December 2026 · 4 min read",
    ai: {
      points: [
        "胶片把「等待」写进了流程本身：从按下快门到见到影像，中间隔着显影、定影，和一位陌生人的冲扫排期。",
        "36 张的限制让每一次快门都有成本，人反而更认真地等光、看光、改天再来。",
        "作者把冲洗的时间轴（06:32）当作全文的节拍器——慢不是效率的反面，而是另一种量词。",
      ],
      foot: GUIDE,
    },
    blocks: [
      {
        t: "p",
        text: "The darkroom is the only room I know where the clock is louder than the radio. Six minutes and thirty-two seconds of developer ticking against a steel tank, and there is nothing to do but keep your hands still and let the chemistry decide. You can agitate on schedule. You can time the stop bath. You cannot hurry an image into being.",
      },
      { t: "h", id: "waiting", num: "01", title: "The waiting room" },
      {
        t: "p",
        text: "The delay starts before the darkroom. It starts at the shutter: you press, and nothing happens — no screen to check, no histogram to flatter you. The frame is gone into a canister with thirty-five others, and it will stay there until the roll is finished, which might be tonight and might be in March.",
      },
      {
        t: "p",
        text: "Between the exposure and the scan, a roll lives in three states, and the lab keeps count of all of them: exposed, four; in the tank, two; scanned, eighteen. I like that a roll is counted the way a kitchen counts jars. Small, perishable, yours.",
      },
      { t: "h", id: "meter", num: "02", title: "A softer meter" },
      {
        t: "p",
        text: "Thirty-six exposures. A phone hands you ten thousand frames and calls it freedom; a roll hands you thirty-six and calls it a sentence. The difference is not quality, or even discipline — it is cost. Each frame takes a small, definite thing from you: a thirty-sixth of a roll, a little of the afternoon.",
      },
      { t: "quote", text: "Thirty-six frames is not a limit. It is a sentence with a full stop at the end." },
      {
        t: "p",
        text: "There is a meter in the camera, of course, and it will tell you what the light is. What it cannot tell you is what the light is for. That part runs on a slower instrument — the one that notices you have been standing in the same doorway for four minutes and still haven't lifted the camera, and decides that is fine.",
      },
      { t: "h", id: "lab", num: "03", title: "What the lab asks of you" },
      {
        t: "p",
        text: "Handing a roll to a lab is an act of trust with very little ceremony. Someone you will never meet loads your night ferry into a machine at an hour you will not be awake for. Somewhere between the fixer and the scanner, your evening becomes someone else's Tuesday.",
      },
      {
        t: "sheet",
        frames: FRAMES,
        caption:
          "Fig. 1 — Contact sheet, rolls 04 and 05: Valley of Fire at dusk, the night ferry across the sound. Color 400 in C-41, scanned at 3000 dpi.",
      },
      {
        t: "p",
        text: "The scans come back a few days later, and the picture is already older than you remember it. The frame you were sure about is soft. The throwaway — a bus window, a hand half out of shot — has something in it you cannot name and would not have planned. The surprise is not a bug in the process, it is the proof.",
      },
    ],
    toc: [
      { id: "waiting", num: "01", label: "The waiting room" },
      { id: "meter", num: "02", label: "A softer meter" },
      { id: "lab", num: "03", label: "What the lab asks of you" },
    ],
    filed: ["35 mm", "C-41", "Patience"],
    note:
      "C-41 at 38 °C runs about 3:15 in the developer; the 06:32 on the card includes the stop, the wash and the last of the fixer. Times drift with temperature and with the mood of the machine.",
  },

  w1: {
    kind: "essay",
    kicker: "公众号 · 第 142 期",
    title: "端侧模型正在吃掉云推理的市场",
    deck: "三大手机厂商在同一周把本地大模型写进了系统层。当推理成本变成电费，云厂商的护城河还剩什么。",
    initials: "科",
    author: "科技爱好者周刊",
    meta: "每周五更新 · 12 分钟",
    ai: {
      points: [
        "苹果、三星和一家国产厂商在两周内都完成了系统级端侧模型落地，覆盖摘要、相册检索和输入法三类高频场景。",
        "对用户而言，端侧推理的边际成本趋近于零；对云厂商而言，被替代的恰恰是调用量最大、单价最低的那部分推理。",
        "真正的分水岭不是模型大小，而是内存带宽和待机功耗——下一轮竞争会在芯片和系统调度层展开。",
      ],
      foot: GUIDE,
    },
    blocks: [
      {
        t: "p",
        text: "先把时间线捋一遍。三周前，苹果在开发者文档里悄悄放开了本地模型的第三个接口；两周前，三星把摘要功能从云端迁回了掌心；上周，一家国产厂商干脆把「离线可用」印在了发布会的第一屏。它们没有互相商量，但做的是同一件事：把最常用的推理放进设备里。",
      },
      { t: "h", id: "w1-1", num: "01", title: "发生了什么" },
      {
        t: "p",
        text: "被搬回本地的功能有共同点：短文本、高频、对延迟敏感、对隐私敏感。通知摘要、相册自然语言检索、输入法补全——这些请求如果走云端，单次成本可以忽略，但次数乘以十亿之后就不可忽略。更重要的是，用户一旦习惯了「立刻出结果」，任何一次网络往返都会被感知成卡顿。",
      },
      {
        t: "p",
        text: "端侧模型并不比云端聪明，它们只是更近。把 3B 到 8B 的量化模型塞进 12GB 内存的手机里，回答质量足够覆盖 80% 的日常请求；剩下 20% 的复杂问题，再回云端处理。这种「本地优先、云端兜底」的分层，正在成为系统级产品的默认架构。",
      },
      { t: "h", id: "w1-2", num: "02", title: "电费账本" },
      {
        t: "p",
        text: "把推理成本从「每千 token 多少钱」换算成「每瓦时多少钱」，整件事的性质就变了。云厂商卖的是算力加网络，手机厂商卖的是已经付过钱的电池和芯片。当推理的边际成本变成电费，价格战的形态也会变——免费额度不再是营销手段，而是硬件参数的一部分。",
      },
      { t: "quote", text: "云端的护城河，正在从算力规模变成电价和带宽。" },
      { t: "h", id: "w1-3", num: "03", title: "谁先受益" },
      {
        t: "p",
        text: "短期看，受益的是做系统调度的团队：谁能让 NPU 在待机时保持低功耗监听，谁就能把「随时可用」做成卖点。中期看，受益的是内存和封装供应链——带宽比算力更早成为瓶颈。长期看，受益的可能是一批现在还不存在的应用：它们默认模型就在手边，不需要登录、不需要联网，也不需要为每一次调用计价。",
      },
    ],
    toc: [
      { id: "w1-1", num: "01", label: "发生了什么" },
      { id: "w1-2", num: "02", label: "电费账本" },
      { id: "w1-3", num: "03", label: "谁先受益" },
    ],
    filed: ["端侧模型", "推理成本", "芯片"],
  },

  a2: {
    kind: "essay",
    kicker: "Strategy · Aggregation",
    title: "The aggregator's dilemma in an agent world",
    deck: "When the interface is an agent rather than a feed, who owns the relationship with the reader?",
    initials: "BT",
    author: "Ben Thompson",
    meta: "Stratechery · 8 min read",
    ai: {
      points: [
        "聚合器的护城河一直是「需求侧规模 + 供给侧零边际成本」，但代理式界面把「浏览」这一步整个跳过了。",
        "如果用户只对代理说「帮我读」，内容方失去的是曝光，聚合器失去的是广告位——两边同时被架空。",
        "作者认为出路在于接口：谁定义代理读取内容的协议与计价方式，谁就掌握下一轮的聚合权。",
      ],
      foot: GUIDE,
    },
    blocks: [
      {
        t: "p",
        text: "Aggregators work because they own demand. You go to one place, you get everything, and the suppliers line up at the back door because distribution is worth more than margin. The feed is the mechanism: it manufactures attention, and attention is what gets sold.",
      },
      { t: "h", id: "a2-1", num: "01", title: "The feed disappears" },
      {
        t: "p",
        text: "An agent doesn't browse. It is given an intent — summarise this, compare those, watch for changes — and it returns an answer. The page view, the scroll, the impression: all of it evaporates. For the first time, the aggregator's core asset is bypassed by its own users.",
      },
      { t: "quote", text: "Attention was the product. Now the product is an answer, and nobody agrees who sells it." },
      { t: "h", id: "a2-2", num: "02", title: "Protocols are the new front page" },
      {
        t: "p",
        text: "The interesting fight is not over models but over interfaces: structured feeds, licensing terms, per-fetch pricing. Whoever makes it trivial for an agent to read a source — and expensive to ignore it — becomes the default supplier. That is the aggregator role, rebuilt one API at a time.",
      },
    ],
    toc: [
      { id: "a2-1", num: "01", label: "The feed disappears" },
      { id: "a2-2", num: "02", label: "Protocols are the new front page" },
    ],
    filed: ["Aggregation", "Agents", "Media"],
  },

  a3: {
    kind: "essay",
    kicker: "Essay · On writing",
    title: "The shape of a good essay",
    deck: "Good essays start with a question the author does not yet know the answer to.",
    initials: "PG",
    author: "Paul Graham",
    meta: "January 2008 · 6 min read",
    ai: {
      points: [
        "好文章不是把已知结论写漂亮，而是从作者自己也没想清楚的问题出发。",
        "写作是把模糊的直觉逼成句子的过程；改稿的次数，往往等于想清楚的程度。",
        "读者能察觉作者是否真的在思考——句子里的犹豫和修正，正是可信度的来源。",
      ],
      foot: GUIDE,
    },
    blocks: [
      {
        t: "p",
        text: "I used to think essays were arguments. Now I think they are explorations with a direction. The direction is whatever you find interesting; the exploration is honest only if you don't already know where it ends.",
      },
      { t: "h", id: "a3-1", num: "01", title: "Start in the fog" },
      {
        t: "p",
        text: "If you can summarise the essay before writing it, you probably shouldn't write it — you should publish the summary. The essay exists to find the parts of the summary that turn out to be wrong.",
      },
      { t: "quote", text: "Writing is thinking made public, one wrong sentence at a time." },
      { t: "h", id: "a3-2", num: "02", title: "Revise until the fog lifts" },
      {
        t: "p",
        text: "Each rewrite removes a little of the uncertainty. When the fog lifts, stop — not when the draft is perfect, but when you can finally see the far shore. That view is the essay.",
      },
    ],
    toc: [
      { id: "a3-1", num: "01", label: "Start in the fog" },
      { id: "a3-2", num: "02", label: "Revise until the fog lifts" },
    ],
    filed: ["Writing", "Thinking"],
  },

  a4: {
    kind: "essay",
    kicker: "Letter · The reading room",
    title: "The quiet economics of reading slowly",
    deck: "Why reading apps optimise for saving rather than finishing, and what a slower interface could change.",
    initials: "LM",
    author: "L. Marchetti",
    meta: "The New Yorker · 8d ago · 9 min read",
    ai: {
      points: [
        "稍后读产品的 KPI 是「保存量」，而不是「读完量」，于是界面不断奖励收藏、惩罚停留。",
        "作者采访的研究显示，用户平均只读完收藏文章的 18%，但这种「囤积感」被产品当成了价值。",
        "一个把「读完」放在首位的界面需要反直觉的设计：更少的推荐、更慢的刷新、更强的完成信号。",
      ],
      foot: GUIDE,
    },
    blocks: [
      {
        t: "p",
        text: "Every reading app has the same dashboard: items saved, items read, a percentage that nobody looks at twice. The number that goes up is the one the business needs — saved. The number that matters to the reader — finished — is the one the interface makes hardest to see.",
      },
      { t: "h", id: "a4-1", num: "01", title: "The archive as a product" },
      {
        t: "p",
        text: "Saving feels like reading at a fraction of the cost. An inbox of unread articles is a promise to a future self; the product's job, quietly, is to keep that promise outstanding for as long as possible. Finished articles leave the loop. Saved ones feed it.",
      },
      { t: "h", id: "a4-2", num: "02", title: "What slowing down costs" },
      {
        t: "p",
        text: "A slower interface — one page at a time, no infinite scroll, a visible end — is measurably worse at engagement and measurably better at recall. The teams that build it are choosing a smaller number on purpose, betting that finishing, not saving, is the habit worth selling.",
      },
    ],
    toc: [
      { id: "a4-1", num: "01", label: "The archive as a product" },
      { id: "a4-2", num: "02", label: "What slowing down costs" },
    ],
    filed: ["Reading", "Product"],
  },

  w2: {
    kind: "essay",
    kicker: "公众号 · AI 前沿速递",
    title: "推理模型开始「思考」更长，答案却更简洁了",
    deck: "新的测试集显示：模型推理 token 数上升 40%，而最终答案长度下降 12%。长思考真的等于好思考吗？",
    initials: "A",
    author: "AI 前沿速递",
    meta: "昨天 · 10 分钟",
    ai: {
      points: [
        "推理 token 增加了 40%，可见回答反而变短 12%——多出来的算力花在了自我检查和删除上。",
        "在数学和代码任务上收益明显，在开放式写作上几乎没有差别。",
        "作者提醒：可观测的「思考长度」不等于推理质量，评测集本身可能诱导模型写得更多。",
      ],
      foot: GUIDE,
    },
    blocks: [
      {
        t: "p",
        text: "这份报告最反直觉的发现是：模型想得越久，说得越少。推理链变长了，最终输出的答案却更短、更确定。研究团队把这种现象称为「修剪式思考」——多出来的 token 被用来否定掉那些不该说出口的中间结论。",
      },
      { t: "h", id: "w2-1", num: "01", title: "数字看起来很好" },
      {
        t: "p",
        text: "在 GSM8K 和内部代码基准上，推理更长的版本分别提升了 6.1 和 4.8 个百分点；而在开放式写作评测里，差距落在噪声范围内。团队承认，写作类任务本身缺少可靠的「更好」定义。",
      },
      { t: "h", id: "w2-2", num: "02", title: "但是" },
      {
        t: "p",
        text: "需要警惕的是评测集设计：如果奖励函数偏好简洁答案，模型当然会学会在最后一步压缩。长思考是否等于好思考，取决于我们用什么标准去量它——而标准目前还是我们自己定的。",
      },
    ],
    toc: [
      { id: "w2-1", num: "01", label: "数字看起来很好" },
      { id: "w2-2", num: "02", label: "但是" },
    ],
    filed: ["推理模型", "评测"],
  },

  w3: {
    kind: "essay",
    kicker: "公众号 · 设计快讯日报",
    title: "玻璃拟态 2.0：从毛玻璃到「液态玻璃」的演化路径",
    deck: "各大系统发布会后，设计师们整理出了新材质语言的四个特征与落地清单。",
    initials: "设",
    author: "设计快讯日报",
    meta: "昨天 · 9 分钟",
    ai: {
      points: [
        "新材质语言的核心不是透明度，而是「会随背景变形的光源」：高光跟随、边缘折射、内容透射。",
        "四个落地特征：低对比遮罩、色散边缘、动态高光、分层的阴影深度。",
        "作者给出的检查清单里，最容易做错的是对比度——玻璃化之后，文字可读性必须单独验证。",
      ],
      foot: GUIDE,
    },
    blocks: [
      {
        t: "p",
        text: "上一代玻璃拟态只是把模糊和半透明叠在一起；这一代的不同在于「光」——高光会随设备倾斜移动，边缘出现轻微的色散，内容像是被一块真的玻璃压住，而不是被一层灰盖住。",
      },
      { t: "h", id: "w3-1", num: "01", title: "四个特征" },
      {
        t: "p",
        text: "低对比遮罩、色散边缘、动态高光、分层阴影。前两个决定「像不像玻璃」，后两个决定「有没有厚度」。缺了任何一半，效果都会退化成廉价的磨砂贴纸。",
      },
      { t: "h", id: "w3-2", num: "02", title: "落地清单" },
      {
        t: "p",
        text: "清单的第一条不是视觉，而是可访问性：玻璃背后的内容必须被限制在足够低的对比度，正文的对比度则要单独测。设计师最容易忽略的，恰恰是这一步。",
      },
    ],
    toc: [
      { id: "w3-1", num: "01", label: "四个特征" },
      { id: "w3-2", num: "02", label: "落地清单" },
    ],
    filed: ["Glassmorphism", "Design system"],
  },

  w4: {
    kind: "essay",
    kicker: "公众号 · 怪奇经济观察",
    title: "为什么外卖满减的「满 25 减 20」永远差一块钱",
    deck: "平台补贴的定价策略里，藏着二级价格歧视最朴素的实现。凑单那包纸巾，就是你的消费者剩余。",
    initials: "怪",
    author: "怪奇经济观察",
    meta: "昨天 · 11 分钟",
    ai: {
      points: [
        "满减门槛被精确设置在「再加一件才够」的位置，差的那一块钱不是巧合，是需求曲线的刻度。",
        "凑单商品（纸巾、饮料）的毛利率最高，补贴最终由凑单品找补回来。",
        "愿意凑单的人被筛选为价格敏感型，直接用满减的人被筛选为时间敏感型——同一张菜单，两类定价。",
      ],
      foot: GUIDE,
    },
    blocks: [
      {
        t: "p",
        text: "满 25 减 20，听起来像白送。但你的购物车里永远差一块钱——差的那一块，是平台对「你愿不愿意再多花五分钟」的一次定价实验。",
      },
      { t: "h", id: "w4-1", num: "01", title: "门槛是一门刻度" },
      {
        t: "p",
        text: "门槛定得太低，补贴白给；定得太高，没人凑。最优门槛落在「平均客单价上方一点点」的位置，刚好让大多数人犹豫，而犹豫的人会点开凑单页。凑单页里最靠前的，永远是毛利最高的那几件。",
      },
      { t: "h", id: "w4-2", num: "02", title: "谁在为补贴买单" },
      {
        t: "p",
        text: "补贴不是凭空来的：一部分来自商家让利，一部分来自凑单品的毛利，还有一部分来自「本来会原价下单」的你。二级价格歧视的精髓就在这里——同一份菜单，对不同的耐心收不同的价。",
      },
    ],
    toc: [
      { id: "w4-1", num: "01", label: "门槛是一门刻度" },
      { id: "w4-2", num: "02", label: "谁在为补贴买单" },
    ],
    filed: ["定价", "消费者剩余"],
  },

  w5: {
    kind: "essay",
    kicker: "公众号 · 第 138 期",
    title: "把工具链做小，把周末做大",
    deck: "一位独立开发者删掉了自己七成的基础设施，然后第一次在周六关掉了电脑。",
    initials: "科",
    author: "科技爱好者周刊",
    meta: "10 天前 · 8 分钟",
    ai: {
      points: [
        "作者把七个自建服务收敛成一个静态站点加一个数据库，运维时间从每周 6 小时降到 20 分钟。",
        "删掉的不是功能，而是「为了扩展性做的准备」——而这些准备从未派上用场。",
        "结论：基础设施的复杂度应该滞后于需求，而不是领先于想象。",
      ],
      foot: GUIDE,
    },
    blocks: [
      {
        t: "p",
        text: "他的服务器上曾经跑着消息队列、任务调度、对象存储网关和两套监控。半年后他数了数：没有任何一个组件的负载超过 2%。于是他把七成服务删了，换成一台便宜的机器和一份备份脚本。",
      },
      { t: "h", id: "w5-1", num: "01", title: "为想象做的准备" },
      {
        t: "p",
        text: "大部分复杂度的来源，不是当下需要，而是「以后可能会需要」。以后很少来；维护成本却每周都来。删掉基础设施的那一刻，他损失的是扩展性，拿回的是周六。",
      },
    ],
    toc: [{ id: "w5-1", num: "01", label: "为想象做的准备" }],
    filed: ["Infra", "Indie"],
  },
};

/* ── papers: each keeps its own structure, the view adapts ──────────────────── */

type PaperDraft = Omit<Paper, "toc">;

const PAPERS: Record<string, PaperDraft> = {
  p1: {
    kind: "paper",
    venue: "arXiv · cs.CL · 提交于 2 小时前",
    title: "Test-time compute scaling with verifier-guided search",
    authors: "A. Vasquez, M. Chen, J. Rao, et al.",
    affil: "Institute for Language Models · Stanford University",
    abstract:
      "We study how allocating inference budget across samples and verifiers trades off against model size on reasoning benchmarks. Across four model families, a small policy with a strong verifier and 32 sampled attempts matches a model ten times larger on grade-school math and code synthesis, while the same policy without search falls well behind. We characterise the crossover point where additional samples stop helping.",
    keywords: ["test-time compute", "verification", "reasoning"],
    ai: {
      points: [
        "结论先行：用「小模型 + 强验证器 + 多次采样」可以在数学与代码任务上追平大 10 倍的模型。",
        "收益在采样数超过 32 后迅速衰减，验证器的质量比采样数量更关键。",
        "局限：验证器在开放式任务上不可得，方法目前只适用于有可自动判分答案的领域。",
      ],
      foot: GUIDE,
    },
    body: [
      { t: "h", num: "1", title: "Introduction" },
      {
        t: "p",
        text: "Scaling model size has been the default lever for better reasoning, but inference-time search offers an orthogonal one: give a smaller model more attempts and a way to pick the best of them. The question is how far that trade can go, and what limits it.",
      },
      {
        t: "p",
        text: "We fix a total inference budget — the same number of generated tokens — and compare two allocations: one long generation from a large model, or many short generations from a small model reranked by a verifier. Across four families we find the second wins on tasks with programmatic checks and loses on tasks without them.",
      },
      { t: "h", num: "2", title: "Related Work" },
      {
        t: "p",
        text: "Verifier-guided decoding was introduced for code and mathematics, and later generalised with process reward models. Our contribution is the controlled budget comparison across sizes and the measurement of the crossover point where sampling stops paying.",
      },
      { t: "h", num: "3", title: "Method" },
      {
        t: "p",
        text: "Given a prompt x, the policy pθ samples k completions; the verifier v scores each; the highest-scoring completion is returned. Budget B is measured in generated tokens, so a sample-and-rerank run with k samples consumes k times the completion length.",
      },
      { t: "eq", num: "1", text: "ŷ = argmax_{y ∈ Y_k}  v(x, y) · g(y)" },
      { t: "h", num: "3.1", title: "Sampling", sub: true },
      {
        t: "p",
        text: "We sample independently at temperature 0.8 with no repetition penalty. Samples are drawn in parallel; the policy is not fine-tuned on verifier feedback in any of our runs.",
      },
      { t: "h", num: "3.2", title: "Verifier reranking", sub: true },
      {
        t: "p",
        text: "Three verifiers are compared: unit tests, formal checkers, and a discriminative model trained to predict correctness. The reranking score combines verifier confidence with a length penalty whose coefficient is fixed on a held-out split.",
      },
      { t: "h", num: "3.3", title: "Budget allocation", sub: true },
      {
        t: "p",
        text: "For a fixed budget, k and completion length trade off linearly. We evaluate k ∈ {1, 2, 4, 8, 32, 128} with the completion length adjusted so that total tokens stay constant.",
      },
      { t: "h", num: "4", title: "Experiments" },
      {
        t: "p",
        text: "Four model families (3B–70B) are evaluated on GSM8K, HumanEval and MBPP. All numbers are pass@1 after reranking, averaged over five seeds.",
      },
      {
        t: "table",
        head: ["Model", "Samples", "GSM8K", "HumanEval", "MBPP"],
        rows: [
          ["3B", "1", "61.2", "34.1", "38.7"],
          ["3B", "32", "89.4", "75.9", "71.2"],
          ["30B", "1", "89.1", "74.4", "70.8"],
          ["70B", "1", "92.6", "81.0", "76.5"],
        ],
        caption: "Table 1 — Accuracy (%) under a fixed token budget. A 3B policy with 32 samples tracks the 30B model on all three benchmarks.",
      },
      { t: "h", num: "5", title: "Results and Discussion" },
      {
        t: "p",
        text: "The gain from 8 to 32 samples is 11 points; from 32 to 128 it is 2. Verifier coverage is the binding constraint: errors the verifier misses are amplified by reranking, so the marginal value of another sample falls once the verifier saturates.",
      },
      { t: "h", num: "6", title: "Limitations" },
      {
        t: "p",
        text: "All tasks in this study admit automatic checking. For summarisation or argumentation, the verifier would itself need a verifier, and the gain chain breaks. We also ignore scheduling costs, which may dominate in multi-tenant serving.",
      },
      { t: "h", num: "7", title: "Conclusion" },
      {
        t: "p",
        text: "Inference budget is a first-class design choice. On checkable tasks a small model with search is a credible substitute for a much larger one; elsewhere, it is not — and knowing which regime you are in is the practical question.",
      },
    ],
    refs: [
      "Vasquez et al. (2025). Verifier-guided decoding for small models. arXiv:2504.01123.",
      "Chen & Rao (2024). Sampling budgets in reasoning models. NeurIPS 2024.",
      "Lightman et al. (2024). Let's verify step by step. ICLR 2024.",
    ],
  },

  p2: {
    kind: "paper",
    venue: "arXiv · cs.LG · a day ago",
    title: "Sparse attention at one million tokens: what survives",
    authors: "R. Li, K. Osei, S. Park",
    affil: "Learning Systems Group",
    abstract:
      "We compare eight sparse attention patterns at a context length of one million tokens under a fixed compute budget. Retrieval accuracy is dominated by the local window size, while long-range reasoning depends almost entirely on how the sparse pattern is trained rather than on its shape at inference. We release the evaluation harness and all checkpoints.",
    keywords: ["long context", "sparse attention", "retrieval"],
    ai: {
      points: [
        "在 100 万 token 下，检索准确率主要由局部窗口大小决定，与稀疏形状关系不大。",
        "长程推理的好坏更多取决于训练时如何使用稀疏模式，而不是推理时的图案。",
        "作者开源了评测工具和全部检查点，结果可复现。",
      ],
      foot: GUIDE,
    },
    body: [
      { t: "h", num: "1", title: "Introduction" },
      {
        t: "p",
        text: "Long-context models are evaluated on two very different abilities — finding one fact among millions of tokens, and using many facts together — and sparse attention affects them unevenly. This paper separates the two.",
      },
      { t: "h", num: "2", title: "Preliminaries" },
      {
        t: "p",
        text: "We consider attention patterns defined by a mask M over query-key pairs. A pattern is admissible if every query attends to at least w keys, the local window, and the mask is computable in O(1) per step.",
      },
      { t: "eq", num: "1", text: "A_sparse = softmax((QKᵀ / √d) ⊙ M) V" },
      { t: "h", num: "3", title: "Sparse Patterns" },
      {
        t: "p",
        text: "Eight patterns are compared, each with the same total sparsity of 1/16. They group into four families:",
      },
      {
        t: "list",
        items: [
          "Local + strided: a sliding window plus every s-th token.",
          "Block-sparse: contiguous blocks chosen by a router.",
          "BigBird-style: window, global tokens and random links.",
          "Learned: a top-k selector trained jointly with the model.",
        ],
      },
      { t: "h", num: "4", title: "Evaluation" },
      {
        t: "p",
        text: "All models are 7B parameters, trained on the same token count. Evaluation covers single-fact retrieval, multi-hop reasoning and standard short-context benchmarks.",
      },
      {
        t: "table",
        head: ["Pattern", "Recall @1M", "Multi-hop", "Short ctx"],
        rows: [
          ["Local+strided w=4k", "92.1", "38.4", "baseline"],
          ["Block-sparse", "88.7", "44.1", "−1.2%"],
          ["BigBird-style", "90.3", "41.8", "−0.4%"],
          ["Learned top-k", "93.4", "51.7", "−0.2%"],
        ],
        caption: "Table 2 — Retrieval follows the window size; multi-hop follows the training signal, not the pattern family.",
      },
      { t: "h", num: "5", title: "What Survives" },
      {
        t: "p",
        text: "At one million tokens most of the attention mass sits in the first few thousand keys regardless of pattern. What separates models is whether they were trained with the sparse mask from step zero; those trained dense and sparsified afterwards lose half their multi-hop accuracy.",
      },
      {
        t: "fig",
        bg: "linear-gradient(135deg, #d9d3c7 0%, #9aa6a2 45%, #3d4a4c 100%)",
        caption: "Figure 3 — Attention entropy at one million tokens. The sparse-trained model (right) keeps a flatter distribution across distant keys.",
      },
      { t: "h", num: "6", title: "Conclusion" },
      {
        t: "p",
        text: "The pattern you pick at inference matters less than the regime you train in. For retrieval, budget the local window; for reasoning, spend the budget on sparse training rather than on a cleverer mask.",
      },
    ],
    refs: [
      "Li et al. (2024). Curriculum sparsity for long context. ICLR 2024.",
      "Beltagy et al. (2020). Longformer: the long-document transformer. arXiv:2004.05150.",
    ],
  },

  p3: {
    kind: "paper",
    venue: "arXiv · cs.CV · 31 days ago",
    title: "What diffusion models memorise about faces",
    authors: "N. Ahmed, P. D'Souza",
    affil: "Vision & Privacy Lab",
    abstract:
      "Portrait diffusion models reproduce training faces more often than the literature suggests. Using a membership-inference attack calibrated on fifty thousand images, we find that 4.1% of generated portraits are near-copies of training identities, rising to 11.7% for identities with more than twenty images. We release a detection tool and discuss mitigation.",
    keywords: ["diffusion", "privacy", "membership inference"],
    ai: {
      points: [
        "用 5 万张图校准的成员推断攻击显示：4.1% 的生成肖像与训练身份高度相似；训练图超过 20 张的身份比例升至 11.7%。",
        "记忆程度与训练集中同一身份的照片数量强相关，与提示词关系不大。",
        "作者开源了检测工具，并建议对重复身份进行数据加权抑制。",
      ],
      foot: GUIDE,
    },
    body: [
      { t: "h", num: "1", title: "Introduction" },
      {
        t: "p",
        text: "Diffusion models do not store images, but they can regenerate them. For faces the stakes are personal: a regenerated portrait is a biometric identifier that the person never agreed to publish again.",
      },
      { t: "h", num: "2", title: "Threat Model" },
      {
        t: "p",
        text: "We assume an adversary with black-box access to the generator and a candidate image. The goal is to decide membership: was this identity in the training set, and can the model be prompted to reproduce it closely enough to match?",
      },
      { t: "h", num: "3", title: "Membership Inference" },
      {
        t: "p",
        text: "For a candidate image x and a caption c, we sample k generations and measure the minimum perceptual distance to x. Membership is declared when the distance falls below a threshold calibrated on shadow data.",
      },
      { t: "eq", num: "1", text: "d*(x, c) = min_{i ≤ k}  LPIPS(x, G(c, z_i))" },
      { t: "h", num: "4", title: "Experiments" },
      {
        t: "p",
        text: "We evaluate on sixty prompt families and 50k identities. Detection precision at 1% false positive rate is 0.93; recall varies sharply with the number of training images per identity.",
      },
      {
        t: "table",
        head: ["Images / identity", "1–4", "5–20", "21+"],
        rows: [
          ["Near-copy rate", "1.2%", "4.1%", "11.7%"],
          ["Detection recall", "0.61", "0.83", "0.96"],
        ],
        caption: "Table 4 — Memorisation scales with repetition, not with prompt specificity.",
      },
      {
        t: "fig",
        bg: "radial-gradient(120% 90% at 30% 20%, #e8c8b0 0%, #a8746a 45%, #2c1a1a 100%)",
        caption: "Figure 2 — Left: a held-out identity. Right: the nearest generation under our attack, at LPIPS 0.041.",
      },
      { t: "h", num: "5", title: "Ethics and Release" },
      {
        t: "p",
        text: "All identities are public figures or consenting volunteers. The detection tool outputs a score, not an image, and we withhold the attack checkpoints from public release.",
      },
      { t: "h", num: "6", title: "Conclusion" },
      {
        t: "p",
        text: "Memorisation in portrait models is a function of repetition. Capping the number of images per identity, or down-weighting them during training, is a cheap mitigation that practitioners can adopt today.",
      },
    ],
    refs: [
      "Carlini et al. (2023). Extracting training data from diffusion models. USENIX Security.",
      "Somepalli et al. (2023). Diffusion art or digital forgery? CVPR.",
    ],
  },
};

/* ── videos ──────────────────────────────────────────────────────────────────── */

const VIDEOS: Record<string, Video> = {
  v1: {
    kind: "video",
    channel: "Two Minute Papers",
    title: "This new world model dreams in real time",
    meta: "1.4M 次观看 · 5 小时前 · 14:12",
    poster: "radial-gradient(120% 90% at 18% 12%, #e8a49c 0%, #7d4a63 38%, #1a1420 78%)",
    duration: 852,
    ai: {
      points: [
        "视频演示了一类「实时生成世界」的模型：镜头在生成场景中自由移动，画面延迟低于 100ms。",
        "关键在于用少量潜变量约束长期一致性，而不是逐帧重新生成。",
        "作者认为这类模型最先落地的不是游戏，而是机器人与自动驾驶的仿真环境。",
      ],
      foot: GUIDE,
    },
    analysis: [
      {
        at: 0,
        label: "00:00",
        title: "开场：一个可以走动的新世界",
        body: "作者先展示 demo：镜头在一段生成的街景里连续行走七分钟，没有预渲染。画面会随视角变化实时重绘，光源、阴影和反光都保持一致。",
      },
      {
        at: 75,
        label: "01:15",
        title: "架构：为什么不走逐帧生成",
        body: "逐帧扩散无法满足延迟要求。这个模型维护一份稀疏的「世界状态」，只在视角变化时对需要的区域重新生成，其余部分沿用缓存。缓存失效的判断策略是整篇论文的核心贡献。",
      },
      {
        at: 400,
        label: "06:40",
        title: "失败案例：长镜头会漂移",
        body: "当镜头绕行超过 90 秒，远处立面的细节会逐渐漂移成另一栋建筑。作者承认这是长期一致性的固有代价，并提出用定期「回放校准」缓解。",
      },
      {
        at: 690,
        label: "11:30",
        title: "为什么说落地在仿真",
        body: "游戏需要可控性，仿真需要足够真实的随机性。作者认为机器人训练对「偶发的细节错误」容忍度更高，这类模型会先在仿真平台上规模化。",
      },
    ],
    toc: [
      { id: "v1-ai", num: "AI", label: "AI 摘要" },
      { id: "v1-an", num: "AN", label: "AI 分析" },
    ],
  },
};

/* ── podcasts ────────────────────────────────────────────────────────────────── */

const CASTS: Record<string, Podcast> = {
  c1: {
    kind: "podcast",
    show: "硅谷 101",
    title: "端侧 AI：下一个十年的操作系统之争",
    meta: "第 214 期 · 62 分钟 · 8 小时前",
    duration: 3720,
    ai: {
      points: [
        "三位工程师一致认为：端侧模型真正的瓶颈是内存带宽与待机功耗，不是参数规模。",
        "操作系统会成为端侧推理的调度者——决定什么时候用本地模型、什么时候回云端。",
        "嘉宾分歧：一方认为端侧会催生新的应用形态，另一方认为它只是把已有功能做得更稳。",
      ],
      foot: GUIDE,
    },
    analysis: [
      {
        at: 0,
        label: "00:00",
        title: "为什么端侧突然被认真对待",
        body: "主持人从 2019 年的端侧推理试水讲起：当时模型只有几 MB，效果勉强可用。这一轮的转折点是量化技术的成熟与手机 NPU 的带宽提升，让 3B 模型第一次能在待机状态下常驻。",
      },
      {
        at: 1120,
        label: "18:40",
        title: "内存带宽才是真瓶颈",
        body: "嘉宾用一组数字说明问题：推理时每个 token 都要把权重从内存搬进计算单元，带宽决定了理论速度上限。算力过剩而带宽不足，是这一代移动芯片的共同特征。",
      },
      {
        at: 2480,
        label: "41:20",
        title: "产品想象力比算力更稀缺",
        body: "三位嘉宾在这里出现分歧。谨慎一方认为端侧只是把已有的摘要、检索做得更快更稳；激进一方认为「模型常驻设备」会改变应用的默认形态——应用不再调用 AI，应用本身由 AI 驱动。",
      },
    ],
    transcript: [
      { at: 0, who: "主持人", text: "欢迎回到硅谷 101，今天这期我们聊端侧 AI。先请两位简单介绍下自己最近在做的事。" },
      { at: 42, who: "嘉宾 A", text: "我在一家手机厂商做系统侧的模型调度，简单说就是决定一个请求到底在本地跑还是上云。" },
      { at: 96, who: "嘉宾 B", text: "我在芯片公司做 NPU 的编译器，负责让模型在有限的带宽里跑得快一点。" },
      { at: 152, who: "主持人", text: "那我们从最朴素的问题开始：为什么是现在？三年前端侧模型也不是没人做。" },
      { at: 210, who: "嘉宾 A", text: "三年前的模型太小，效果不行；太大的模型跑不动。这一轮是量化把它拉到了可用的区间。" },
      { at: 286, who: "嘉宾 B", text: "还有一点是待机功耗。以前开着模型手机一天就没电，现在调度做得好的话，常驻监听的电量占比可以压到很低。" },
      { at: 372, who: "主持人", text: "你们都说瓶颈是带宽，能不能用数字解释一下？" },
      { at: 430, who: "嘉宾 B", text: "推理一个 token，要把模型的权重从内存搬到计算单元一次。3B 模型哪怕量化到 2GB，一秒生成十个 token 就是二十次搬运，带宽不够就是等。" },
      { at: 520, who: "主持人", text: "所以「更大的模型」在端侧其实是被带宽卡死的？" },
      { at: 574, who: "嘉宾 A", text: "对，参数变大，搬运量线性变大，延迟跟着涨。端侧的第一性原理不是参数量，是每秒能搬多少字节。" },
      { at: 668, who: "嘉宾 B", text: "这也是为什么大家开始做稀疏化和混合专家，只激活需要的那部分权重。" },
      { at: 742, who: "主持人", text: "好，那我们把视角拉高一点：端侧会不会催生新的应用形态？" },
      { at: 801, who: "嘉宾 A", text: "我的判断偏保守。大部分场景只是把已有功能做得更快、更稳、更省。" },
      { at: 872, who: "嘉宾 B", text: "我不同意。如果模型默认就在设备里，应用的设计起点会变——不是「加一个 AI 按钮」，而是整个交互由模型驱动。" },
      { at: 958, who: "主持人", text: "那操作系统在这个格局里扮演什么角色？" },
      { at: 1014, who: "嘉宾 A", text: "调度者。它知道电量、温度、网络，也最清楚哪个请求该走哪条路径。这会成为下一个十年的平台之争。" },
      { at: 1122, who: "嘉宾 B", text: "而且系统级的调度权限，决定了第三方应用能不能真正用上 NPU 的完整能力。" },
      { at: 1210, who: "主持人", text: "最后一个问题，未来三年你们最期待看到什么变化？" },
      { at: 1268, who: "嘉宾 A", text: "我期待「离线可用」成为默认预期，而不是卖点。" },
      { at: 1318, who: "嘉宾 B", text: "我期待出现一个只有在端侧才成立的应用。现在还没有。" },
      { at: 1382, who: "主持人", text: "好，我们把视角再往前推一点。三五年之后，这个格局会是什么样？" },
      { at: 1460, who: "嘉宾 A", text: "如果带宽每年只提升两成，那么端侧能跑的模型不会大幅变大，但会变得更快、更省、更便宜。" },
      { at: 1548, who: "嘉宾 B", text: "我反而觉得真正的变量是系统调度。当操作系统知道用户此刻在做什么，它能把推理塞进空闲的算力窗口。" },
      { at: 1640, who: "主持人", text: "这会给应用开发者带来什么变化？" },
      { at: 1702, who: "嘉宾 B", text: "他们第一次可以假设模型永远在线、不需要登录、不计费。这个假设会改变产品的默认形态。" },
      { at: 1790, who: "嘉宾 A", text: "但也要小心。模型常驻意味着数据常驻，隐私的边界会比现在更模糊，这需要产品团队提前设计。" },
      { at: 1885, who: "主持人", text: "那对普通用户来说，短期内能感知到的是什么？" },
      { at: 1950, who: "嘉宾 A", text: "输入法、相册、通知，这些高频又敏感的地方会先变。你会觉得「它怎么知道」，但同时也更省电、更快。" },
      { at: 2040, who: "嘉宾 B", text: "还有一个容易被忽略的：地铁、飞机、山区，这些没有信号的地方，体验会第一次和在线时一样完整。" },
      { at: 2135, who: "主持人", text: "聊到这儿，我们回过头看云厂商。它们的角色会被削弱吗？" },
      { at: 2210, who: "嘉宾 A", text: "不会消失，但会分层。端侧吃掉简单请求，云端专注复杂推理和训练，中间的边界会不断移动。" },
      { at: 2300, who: "嘉宾 B", text: "对，真正的竞争不在于谁取代谁，而在于谁定义这条边界——以及边界移动的节奏。" },
      { at: 2400, who: "主持人", text: "好，时间差不多了。最后请两位给听众一个能立刻执行的建议。" },
      { at: 2478, who: "嘉宾 A", text: "先把这个季度的电量预案做出来。端侧功能上了线才发现功耗失控，是这半年最常见的翻车方式。" },
      { at: 2570, who: "嘉宾 B", text: "试着关掉网络用一周本地模型，感受一下差别。你会对哪些场景真的需要云端有全新的判断。" },
      { at: 2660, who: "主持人", text: "好，今天的节目就到这里，感谢两位，也感谢大家的收听，我们下期再见。" },
    ],
    toc: [
      { id: "c1-ai", num: "AI", label: "AI 摘要" },
      { id: "c1-an", num: "AN", label: "AI 分析" },
      { id: "c1-tr", num: "TR", label: "转录" },
    ],
  },
};

/* ── X threads ───────────────────────────────────────────────────────────────── */

const THREADS: Record<string, Thread> = {
  x1: {
    kind: "thread",
    name: "Andrej Karpathy",
    handle: "@karpathy",
    ago: "3h",
    verified: true,
    tone: "#9aa3b5",
    title: "Small models, long context, and the case for boring infrastructure",
    tweets: [
      {
        text: "Most of next year's gains won't come from bigger pretraining runs. They'll come from boring infrastructure: evals that don't saturate, serving that doesn't fall over, context that stays cheap.",
        stats: { replies: "412", reposts: "1.8K", likes: "9.6K", views: "1.2M" },
      },
      {
        text: "A concrete example: a 7B model with good retrieval and a tight eval loop beats a 70B model with none, on every task I care about. The gap isn't the model — it's the loop around it.",
        media: [
          {
            kind: "image",
            bg: "linear-gradient(150deg, #1d2b3a 0%, #2f4a5e 45%, #7fa0b5 100%)",
            alt: "benchmark 对比图：7B+检索 与 70B 无检索 在三个任务上的得分",
          },
        ],
        stats: { replies: "186", reposts: "920", likes: "4.2K", views: "612K" },
      },
      {
        text: "This is the best one-line summary of the whole idea, from a conversation last week.",
        quote: {
          name: "Simon Willison",
          handle: "@simonw",
          ago: "6h",
          text: "The most valuable thing you can build right now might be a test suite.",
        },
        stats: { replies: "94", reposts: "580", likes: "3.1K", views: "402K" },
      },
      {
        text: "Full walkthrough, including the eval harness and the serving setup — 12 minutes, no slides:",
        media: [
          {
            kind: "video",
            bg: "radial-gradient(120% 90% at 25% 15%, #3b4a63 0%, #1a2230 55%, #0c0f16 100%)",
            duration: 744,
            alt: "讲解视频：评测框架与推理服务搭建",
          },
        ],
        stats: { replies: "71", reposts: "364", likes: "2.4K", views: "298K" },
      },
    ],
    ai: {
      points: [
        "核心观点：下一年的收益主要来自工程基础设施（评测、服务、上下文成本），而不是更大的预训练。",
        "经验法则：7B + 检索 + 严格评测，在大多数实际任务上优于没有这些的 70B。",
        "最不性感的建议也是最值钱的：先写测试集。",
      ],
      foot: GUIDE,
    },
    toc: [],
  },
};

/* ── Hacker News ─────────────────────────────────────────────────────────────── */

const HNS: Record<string, Hn> = {
  h1: {
    kind: "hn",
    by: "fogwalker",
    when: "3 hours ago",
    points: "412 points",
    comments: "138 comments",
    link: "showhn-film-lab.local",
    ask: "Show HN: A film-lab dashboard that runs entirely in the browser",
    body: [
      "I shoot a lot of 35mm and kept losing track of which rolls were exposed, which were in the tank, and which had come back from the lab. Every app I tried wanted an account.",
      "So I built a small local-first dashboard: rolls have three states (exposed, in the tank, scanned), the queue runs real countdowns for C-41 timings, and the contact sheet renders straight from the scan folder. Everything lives in IndexedDB — no server, no sign-up.",
      "It works offline, and timers derive from wall-clock time, so closing the tab doesn't lose a countdown. Feedback welcome, especially from people who actually run a lab.",
    ],
    ai: {
      points: [
        "作者把整套冲扫管理（曝光记录、队列计时、联系印样）做成了纯前端应用，数据存在 IndexedDB。",
        "讨论集中在两点：离线优先的同步策略，以及 06:32 这类计时器在后台标签页里会不会漂移。",
        "多数评论认可「无后端」的产品选择，但也有人质疑换设备后的迁移成本。",
      ],
      foot: GUIDE,
    },
    picks: [
      {
        who: "simonw",
        ago: "3h ago",
        text: "Love that this works with the tab closed and reopened — the timers clearly derive from wall-clock time rather than a tick count. More apps should do this.",
      },
      {
        who: "jgrahamc",
        ago: "4h ago",
        text: "The contact sheet rendering is gorgeous. Curious how the frames are painted without images — it looks like pure CSS gradients with a grain overlay?",
      },
      {
        who: "anon_filmlab",
        ago: "5h ago",
        text: "As someone who runs a real lab: the queue model matches how we actually work. Two tanks, a countdown per roll, and a phase label. Nicely done.",
      },
    ],
    toc: [
      { id: "h1-ai", num: "AI", label: "AI 摘要" },
      { id: "h1-picks", num: "CM", label: "讨论精选" },
    ],
  },

  h4: {
    kind: "hn",
    by: "quietread",
    when: "20 days ago",
    points: "611 points",
    comments: "402 comments",
    ask: "Ask HN: How do you keep a reading list you actually finish?",
    body: [
      "Every year I try to build a reading system that survives contact with a busy week. The ones that work have one thing in common: a hard limit.",
      "Mine is twelve items. Twelve is small enough that finishing feels possible and large enough to hold a good week. Everything else goes into a “later” folder that I delete wholesale every quarter.",
      "Curious what limits other people use — time-based, count-based, or none at all.",
    ],
    ai: {
      points: [
        "提问者的方法是「十二项上限」：超过就不保存，每季度整体清空一次「以后再看」。",
        "高赞回答普遍走得更极端：有人只保留当天的阅读，有人干脆取消全部订阅、只靠朋友转发。",
        "共识：完成率比容量更重要，删除是阅读系统里最被低估的功能。",
      ],
      foot: GUIDE,
    },
    picks: [
      {
        who: "dang",
        ago: "20 days ago",
        text: "I've kept a plain text file for fifteen years. The trick wasn't the tool, it was learning to delete lines without guilt.",
      },
      {
        who: "tptacek",
        ago: "20 days ago",
        text: "Time-based for me: 45 minutes a day, and whatever I'm in the middle of at the end of that time I either finish the next day or drop.",
      },
      {
        who: "pixelmonkey",
        ago: "19 days ago",
        text: "Unsubscribed from everything. Reading went from a backlog to a thing I do when someone sends me something good.",
      },
    ],
    toc: [
      { id: "h4-ai", num: "AI", label: "AI 摘要" },
      { id: "h4-picks", num: "CM", label: "讨论精选" },
    ],
  },
};

/* ── 小红书 notes ────────────────────────────────────────────────────────────── */

const NOTES: Record<string, Note> = {
  s1: {
    kind: "note",
    author: "胶片日记",
    ago: "4h ago",
    images: [
      "linear-gradient(160deg, #2b1a2e 0%, #7d3a34 40%, #e08a4f 75%, #3b1d18 100%)",
      "linear-gradient(180deg, #cfd0c8 0%, #8a8a66 60%, #3f4438 100%)",
      "radial-gradient(120% 90% at 60% 20%, #ffd9a1 0%, #c96a2e 45%, #5a2410 80%)",
    ],
    caption:
      "第一次自己冲卷，全程记录 📷 家用 C-41 套装 + 一个二手显影罐。显影 38°C、3 分 15 秒，每 30 秒翻转一次；停影 1 分钟，定影 6 分 30 秒，水洗 10 分钟。踩过的坑：① 药液温度差了 2 度，片子整体偏品红；② 显影罐没盖紧漏了液；③ 水洗时间不够，干了以后有残影。成片和扫描参数都在图里，欢迎交流～",
    tags: ["胶片", "C-41 冲洗", "彩色负片", "暗房日记"],
    likes: "2,431",
    saves: "876",
    ai: {
      points: [
        "这是一份家用 C-41 冲洗的完整流程记录：显影 38°C / 3:15、停影 1 分钟、定影 6:30、水洗 10 分钟。",
        "作者踩过的三个坑：温度偏差 2°C 导致偏色、罐盖没拧紧漏液、水洗不足留下残影。",
        "适合想入门自冲的彩色负片玩家，按图里的套装和参数可以复现。",
      ],
      foot: GUIDE,
    },
    toc: [],
  },

  s2: {
    kind: "note",
    author: "极简桌面",
    ago: "a day ago",
    video: { poster: "radial-gradient(110% 90% at 30% 10%, #c9d7e8 0%, #7d93b0 45%, #2a3648 100%)", duration: 168 },
    caption:
      "把我的通勤阅读流拍成了一条 3 分钟的视频 🎬 早上在地铁上看订阅，中午看收藏但只留一篇，晚上不再打开任何信息源。片子里把时间分配、工具链和「哪天该跳过」的规则都讲了一遍，评论区置顶了完整清单。",
    tags: ["信息整理", "通勤", "阅读方法", "效率"],
    likes: "5,208",
    saves: "1,943",
    ai: {
      points: [
        "视频记录了一条通勤阅读流：早高峰看订阅、午休只读一篇收藏、晚间不打开任何信息源。",
        "作者给出的规则很具体：每天最多保存三篇，未读超过一周的全部删除。",
        "适合想减少信息焦虑但不想戒断的人，3 分钟可完整看完。",
      ],
      foot: GUIDE,
    },
    toc: [],
  },
};

/* ── fallbacks for the items without a hand-written detail ───────────────────── */

const essayFallback = (a: Article): Essay => ({
  kind: "essay",
  kicker: a.cat === "wechat" ? `公众号 · ${a.source}` : `网页 · ${a.source}`,
  title: a.title,
  deck: a.summary,
  initials: a.mark,
  author: a.source,
  meta: relTime(a.age),
  // no body was extracted for this item: show the real deck only, invent nothing
  ai: { points: [], foot: GUIDE },
  blocks: [],
  toc: [],
  filed: [a.source],
});

const paperFallback = (a: Article): PaperDraft => ({
  kind: "paper",
  venue: `${a.source} · ${relTime(a.age)}`,
  title: a.title,
  authors: "",
  abstract: a.summary,
  ai: { points: [], foot: GUIDE },
  body: [],
  refs: [],
});

const videoFallback = (a: Article): Video => ({
  kind: "video",
  channel: a.source,
  title: a.title,
  meta: `${relTime(a.age)} · 视频`,
  poster: `radial-gradient(120% 90% at 20% 10%, ${a.tone} 0%, #4a3a44 42%, #17141a 80%)`,
  duration: 0,
  desc: a.summary,
  ai: { points: [], foot: GUIDE },
  analysis: [],
  toc: [],
});

const podcastFallback = (a: Article): Podcast => ({
  kind: "podcast",
  show: a.source,
  title: a.title,
  meta: relTime(a.age),
  duration: 0,
  notes: a.summary,
  ai: { points: [], foot: GUIDE },
  analysis: [],
  transcript: [],
  toc: [],
});

const threadFallback = (a: Article): Thread => ({
  kind: "thread",
  name: a.source.replace(/^@/, ""),
  handle: a.source.startsWith("@") ? a.source : `@${a.source.toLowerCase().replace(/\s+/g, "")}`,
  ago: relTime(a.age),
  tone: a.tone,
  title: a.title,
  tweets: [{ text: a.summary, stats: { replies: "", reposts: "", likes: "", views: "" } }],
  ai: { points: [], foot: GUIDE },
  toc: [],
});

const hnFallback = (a: Article): Hn => ({
  kind: "hn",
  by: "",
  when: relTime(a.age),
  points: "",
  comments: "",
  ask: a.originalTitle || a.title,
  titleZh: a.title,
  body: [],
  ai: { points: [], foot: GUIDE },
  picks: [],
  toc: [],
});

const noteFallback = (a: Article): Note => ({
  kind: "note",
  author: a.source.replace(/^小红书 · /, ""),
  ago: relTime(a.age),
  titleZh: a.title,
  images: a.image ? [a.image] : [],
  caption: a.summary,
  tags: [],
  likes: "",
  saves: "",
  ai: { points: [], foot: GUIDE },
  toc: [],
});

/** papers carry their own structure: number the top-level headings and derive the index from them */
function finishPaper(a: Article, p: PaperDraft): Paper {
  let n = 0;
  const toc: Toc[] = [];
  const body = p.body.map((b) => {
    if (b.t === "h" && !b.sub) {
      n += 1;
      const id = `${a.id}-s${n}`;
      toc.push({ id, num: b.num ?? String(n), label: b.title });
      return { ...b, id };
    }
    return b;
  });
  return { ...p, body, toc };
}

/** Some publishers split a section into a numeric heading and a short, bold subtitle.
 * Keep their numbers and anchors in both places without mutating the cached source. */
export function essaySections(view: Essay): Essay {
  const numbered = (label: string) => /^\d{1,3}$/.test(label);
  if (!Array.isArray(view.blocks) || !view.blocks.some((b) => b?.t === "h" && numbered(b.title))) return view;
  const labels = new Map<string, Toc>();
  const blocks: Block[] = [];
  for (let i = 0; i < view.blocks.length; i++) {
    const b = view.blocks[i];
    if (b?.t === "h" && (b.id === "analysis" || (b.id === "body-1" && ["原文", "双语正文"].includes(b.title)))) {
      blocks.push({ ...b, num: "" });
      labels.set(b.id, { id: b.id, num: "", label: b.title });
      continue;
    }
    if (b?.t !== "h" || !numbered(b.title) || (b.title_zh && b.title_zh !== b.title)) {
      blocks.push(b);
      continue;
    }
    const next = view.blocks[i + 1];
    let section = { ...b, num: "" };
    if (next?.t === "p" && typeof next.text === "string" && next.text.trim() && next.text.length <= 48
      && Array.isArray(next.inlines) && next.inlines.length && next.inlines.every((s) => s?.bold && !s.href && !s.code)
      && next.inlines.map((s) => s.text).join("") === next.text) {
      section = { ...b, num: b.title, title: next.text, title_zh: next.text_zh };
      i++;
    }
    blocks.push(section);
    labels.set(b.id, { id: b.id, num: section.num, label: section.title_zh || section.title });
  }
  const toc = view.toc.map((t) => labels.get(t.id) ?? t);
  return { ...view, blocks, toc };
}

/** pick the view for an item, by its source category; an English title also carries its Chinese headline */
export function buildView(a: Article): View {
  // the pipeline's extracted body wins when the snapshot carried one
  const live = liveView(a.id);
  if (live) {
    const v = live as View & { logo?: string | null };
    if (v.kind === "hn" && a.originalTitle === v.ask && a.title !== v.ask) {
      return { ...v, titleZh: a.title, logo: v.logo ?? a.logo };
    }
    if (v.kind === "essay") return essaySections({ ...v, logo: v.logo ?? a.logo ?? null });
    // views cached before embeds existed carry no videoId; the article URL still has it
    if (v.kind === "video" && !v.videoId) {
      const videoId = youtubeId(a.url);
      if (videoId) {
        return {
          ...v,
          videoId,
          poster: v.poster || `https://i.ytimg.com/vi/${videoId}/hqdefault.jpg`,
          logo: v.logo ?? a.logo ?? null,
        } as View;
      }
    }
    return (v.logo ? v : { ...v, logo: a.logo ?? null }) as View;
  }
  const raw = ((): View => {
    switch (a.cat) {
      case "article":
      case "wechat":
        return ESSAYS[a.id] ?? essayFallback(a);
      case "paper":
        return finishPaper(a, PAPERS[a.id] ?? paperFallback(a));
      case "video":
        return VIDEOS[a.id] ?? videoFallback(a);
      case "podcast":
        return CASTS[a.id] ?? podcastFallback(a);
      case "x":
        return THREADS[a.id] ?? threadFallback(a);
      case "hn":
        return hasLiveArticle(a.id) ? hnFallback(a) : HNS[a.id] ?? hnFallback(a);
      case "xhs":
        return hasLiveArticle(a.id) ? noteFallback(a) : NOTES[a.id] ?? noteFallback(a);
    }
  })();
  const zh = hasLiveArticle(a.id) ? undefined : zhTitle(a.id);
  const withTitle = zh ? { ...raw, titleZh: zh } : raw;
  const logo = (withTitle as { logo?: string | null }).logo ?? a.logo ?? null;
  return { ...withTitle, logo } as View;
}
