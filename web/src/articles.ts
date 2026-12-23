/** The middle column's words: eight source categories and the articles listed under them */

export type CatId = "article" | "wechat" | "paper" | "video" | "podcast" | "x" | "hn" | "xhs";

export const DEFAULT_PLATFORM: CatId = "wechat";

/** the tab order: 网页, 公众号, 论文, 视频, 播客, X, Hacker News, 小红书 */
export const CATS: { id: CatId; label: string; mark: string; color: string }[] = [
  { id: "article", label: "网页", mark: "读", color: "#3b7de0" },
  { id: "wechat", label: "公众号", mark: "微", color: "#4fb868" },
  { id: "paper", label: "论文", mark: "文", color: "#a32a22" },
  { id: "video", label: "视频", mark: "▶", color: "#ee3b2b" },
  { id: "podcast", label: "播客", mark: "♪", color: "#8e4bb0" },
  { id: "x", label: "X", mark: "X", color: "#111111" },
  { id: "hn", label: "Hacker News", mark: "Y", color: "#ff6600" },
  { id: "xhs", label: "小红书", mark: "红", color: "#f2455a" },
];

export type Article = {
  id: string;
  cat: CatId;
  source: string;
  mark: string;
  tone: string;
  /** the source's avatar under public/logos/sources, when one is known */
  logo?: string | null;
  /** hours ago: the time filter reads this, the meta line prints it */
  age: number;
  title: string;
  /** the source-language headline, kept so a bad translation can be rejected */
  originalTitle?: string;
  summary: string;
  unread: boolean;
  /** the story's own page, when the data pipeline knows it */
  url?: string;
  /** the story's cover image, when the pipeline found one */
  image?: string | null;
  /** channel ids this source is dedicated to: hidden from platform and daily feeds */
  dedicated?: string[] | null;
  /** Extra archive cards beyond the platform window. */
  channelOnly?: boolean;
};

/** "10 min ago" under an hour, then "3h ago", then "2d ago" — never "0h ago" */
export const relTime = (age: number) => {
  if (age < 1) {
    const min = age <= 0 ? 10 : Math.max(1, Math.round(age * 60));
    return `${min} min ago`;
  }
  return age < 24 ? `${Math.round(age)}h ago` : `${Math.round(age / 24)}d ago`;
};

/** Chinese readings of the English-titled items: the translation is the headline, the original stays as the kicker */
export const TITLE_ZH: Record<string, string> = {
  a1: "慢光",
  a2: "代理时代的聚合器困境",
  a3: "好文章的形状",
  a4: "慢读的隐秘经济学",
  p1: "以验证器引导搜索扩展推理期计算",
  p2: "百万 token 下的稀疏注意力：什么活了下来",
  p3: "扩散模型记住了哪些人脸",
  v1: "这个新的世界模型可以实时「做梦」",
  v3: "胶片颗粒为何在数码时代幸存",
  c2: "智能体一年后的现状",
  c3: "晶体管的历史（上）",
  x1: "小模型、长上下文，以及「无聊基础设施」的价值",
  x2: "让智能体操作自己文件系统的笔记",
  x3: "一份不会「刷满」的评测阅读清单",
  x4: "每个应用都变成信息流、习惯，最后变成杂务",
  h1: "秀一下：一个完全跑在浏览器里的胶片实验室面板",
  h2: "我们为什么又一次离开了微服务",
  h3: "再谈把 SQLite 当作应用文件格式",
  h4: "问 HN：怎样维护一份你真的会读完的书单？",
};

/** the Chinese headline for an item, if its original title is English */
export const zhTitle = (id: string) => TITLE_ZH[id];

export const ARTICLES: Article[] = [
  // 文章
  { id: "a1", cat: "article", source: "Discovery One Journal", mark: "S", tone: "#9ab8e0", age: 0.17, title: "Slow light", summary: "胶片把等待写进流程本身：显影、定影，和一位陌生人的冲扫排期。慢不是效率的反面，而是另一种量词。", unread: true },
  { id: "a2", cat: "article", source: "Stratechery", mark: "S", tone: "#a3b8c9", age: 5, title: "The aggregator's dilemma in an agent world", summary: "When the interface is an agent rather than a feed, who owns the relationship with the reader?", unread: true },
  { id: "a3", cat: "article", source: "Paul Graham", mark: "P", tone: "#b5b0a3", age: 26, title: "The shape of a good essay", summary: "Good essays start with a question the author does not yet know the answer to.", unread: false },
  { id: "a4", cat: "article", source: "The New Yorker", mark: "N", tone: "#a3a3b8", age: 192, title: "The quiet economics of reading slowly", summary: "Why reading apps optimize for saving rather than finishing, and what a slower interface could change.", unread: false },

  // 公众号
  { id: "w1", cat: "wechat", source: "科技爱好者周刊", mark: "科", tone: "#c79ad6", age: 22, title: "第 142 期：端侧模型正在吃掉云推理的市场", summary: "本周最值得关注的变化，是三大手机厂商不约而同地在系统层集成了本地大模型。当推理成本变成电费，云厂商的护城河还剩什么。", unread: false },
  { id: "w2", cat: "wechat", source: "AI 前沿速递", mark: "A", tone: "#c49a82", age: 26, title: "推理模型开始「思考」更长，答案却更简洁了", summary: "新的测试集显示：模型推理 token 数上升 40%，而最终答案长度下降 12%。长思考真的等于好思考吗？", unread: false },
  { id: "w3", cat: "wechat", source: "设计快讯日报", mark: "设", tone: "#c9a79a", age: 30, title: "玻璃拟态 2.0：从毛玻璃到「液态玻璃」的演化路径", summary: "各大系统发布会后，设计师们整理出了新材质语言的四个特征与落地清单。", unread: true },
  { id: "w4", cat: "wechat", source: "怪奇经济观察", mark: "怪", tone: "#8fd0c0", age: 20, title: "为什么外卖满减的「满 25 减 20」永远差一块钱", summary: "平台补贴的定价策略里，藏着二级价格歧视最朴素的实现。凑单那包纸巾，就是你的消费者剩余。", unread: true },
  { id: "w5", cat: "wechat", source: "科技爱好者周刊", mark: "科", tone: "#c79ad6", age: 160, title: "第 138 期：把工具链做小，把周末做大", summary: "一位独立开发者删掉了自己七成的基础设施，然后第一次在周六关掉了电脑。", unread: false },

  // 论文
  { id: "p1", cat: "paper", source: "arXiv · cs.CL", mark: "ar", tone: "#d49a94", age: 2, title: "Test-time compute scaling with verifier-guided search", summary: "We study how allocating inference budget across samples and verifiers trades off against model size on reasoning benchmarks.", unread: true },
  { id: "p2", cat: "paper", source: "arXiv · cs.LG", mark: "ar", tone: "#d49a94", age: 26, title: "Sparse attention at one million tokens: what survives", summary: "A controlled comparison of eight sparse patterns on retrieval and long-range reasoning tasks.", unread: false },
  { id: "p3", cat: "paper", source: "arXiv · cs.CV", mark: "ar", tone: "#d49a94", age: 744, title: "What diffusion models memorise about faces", summary: "A membership-inference study of portrait models, and the training-set artefacts that leak into generations.", unread: false },

  // 视频
  { id: "v1", cat: "video", source: "Two Minute Papers", mark: "2", tone: "#e8a49c", age: 5, title: "This new world model dreams in real time", summary: "A 14-minute walk through the architecture, the failure cases, and the demo everyone is sharing.", unread: true },
  { id: "v2", cat: "video", source: "影视飓风", mark: "飓", tone: "#a3b0d4", age: 30, title: "我们把 35mm 胶片重新冲洗了一遍", summary: "从显影、停影到定影，一卷过期十年的胶片到底能不能救。", unread: false },
  { id: "v3", cat: "video", source: "Veritasium", mark: "V", tone: "#a3b5b0", age: 140, title: "Why film grain survived the digital camera", summary: "The physics of silver halide, and why some photographers still choose the slower path.", unread: false },

  // 播客
  { id: "c1", cat: "podcast", source: "硅谷 101", mark: "硅", tone: "#c9a3d8", age: 8, title: "端侧 AI：下一个十年的操作系统之争", summary: "和三位芯片与系统工程师聊聊，本地模型真正的瓶颈是内存带宽还是产品想象力。", unread: true },
  { id: "c2", cat: "podcast", source: "Latent Space", mark: "L", tone: "#b5a3d8", age: 50, title: "The state of agents, one year in", summary: "A long conversation on what shipped, what quietly died, and what still needs a better harness.", unread: false },
  { id: "c3", cat: "podcast", source: "Acquired", mark: "A", tone: "#a3a3d8", age: 220, title: "The history of the transistor, part one", summary: "Three hours on the room, the metal and the misunderstanding that started the semiconductor age.", unread: false },

  // X
  { id: "x1", cat: "x", source: "@karpathy", mark: "K", tone: "#9aa3b5", age: 3, title: "Small models, long context, and the case for boring infrastructure", summary: "A thread on why most of the next year's gains will come from plumbing, not from bigger pretraining runs.", unread: true },
  { id: "x2", cat: "x", source: "@simonw", mark: "S", tone: "#b5a39a", age: 6, title: "Notes on running an agent against your own filesystem", summary: "What broke, what the permission prompts actually caught, and the three defaults I would change.", unread: false },
  { id: "x3", cat: "x", source: "@lilianweng", mark: "L", tone: "#a3b5a6", age: 28, title: "A reading list on evaluation that does not saturate", summary: "Twelve papers and two blog posts, grouped by what they try to measure.", unread: false },
  { id: "x4", cat: "x", source: "@danshipper", mark: "D", tone: "#b5b5a3", age: 160, title: "Every app becomes a feed, then a habit, then a chore", summary: "The lifecycle is predictable. The interesting question is what you build after the chore.", unread: false },

  // Hacker News
  { id: "h1", cat: "hn", source: "news.ycombinator.com", mark: "Y", tone: "#f0b27a", age: 1, title: "Show HN: A film-lab dashboard that runs entirely in the browser", summary: "412 points · 138 comments. The author walks through the rendering approach and the trade-offs.", unread: true },
  { id: "h2", cat: "hn", source: "news.ycombinator.com", mark: "Y", tone: "#f0b27a", age: 4, title: "Why we moved off microservices, again", summary: "287 points · 201 comments. A postmortem on a three-year detour and what the monolith bought back.", unread: false },
  { id: "h3", cat: "hn", source: "news.ycombinator.com", mark: "Y", tone: "#f0b27a", age: 7, title: "SQLite as an application file format, revisited", summary: "356 points · 97 comments. Thoughts on versioning, migrations and sharing a database as a document.", unread: false },
  { id: "h4", cat: "hn", source: "news.ycombinator.com", mark: "Y", tone: "#f0b27a", age: 480, title: "Ask HN: How do you keep a reading list you actually finish?", summary: "611 points · 402 comments. The answers are mostly about deleting, which is not what anyone expected.", unread: true },

  // 小红书
  { id: "s1", cat: "xhs", source: "胶片日记", mark: "胶", tone: "#f0a3ab", age: 4, title: "第一次自己冲卷：C-41 家用套装全记录", summary: "温度、时间、搅拌节奏，还有我踩过的三个坑。附成片和扫描参数。", unread: true },
  { id: "s2", cat: "xhs", source: "极简桌面", mark: "简", tone: "#f0c0a3", age: 28, title: "把阅读流整理成一条通勤路线", summary: "早上看订阅，中午看收藏，晚上只留一篇长文。我的信息节食方案。", unread: false },
];
