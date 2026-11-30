/* Source manager — a local-first browser module. No network calls. */
(function () {
  "use strict";

  const STORAGE_KEY = "dl.sources.workspace.v1";
  const SNAPSHOT_NODE = document.getElementById("sourceSnapshot");

  const TYPE_META = {
    rss: {
      label: "RSS / Atom",
      short: "RSS",
      color: "#116b5e",
      hint: "直接抓取公开 RSS/Atom。播客等大 feed 可在 config 里加 max_bytes（如 8388608）和 timeout（如 30）。"
    },
    jsonapi: {
      label: "JSON API",
      short: "JSON",
      color: "#2f6f63",
      hint: "公开 JSON 列表。用 items_path 指定数组位置，title_field / url_field 指定字段名。"
    },
    html_list: {
      label: "HTML 列表",
      short: "HTML",
      color: "#6b6a2b",
      hint: "静态 HTML 列表。用 item_selector、link_selector、title_selector 等 CSS 选择器解析。"
    },
    sitemap: {
      label: "Sitemap",
      short: "Map",
      color: "#5b5f73",
      hint: "从 sitemap.xml 取 URL。可用 url_pattern 正则只保留需要的路径。"
    },
    jina: {
      label: "Jina Reader",
      short: "Jina",
      color: "#7b4a8c",
      hint: "需要 JINA_API_KEY 或匿名配额；Jina 负责抓取 JS 页面，robots.txt 仍会在本地校验。"
    },
    x_api: {
      label: "X API v2",
      short: "X",
      color: "#1f5f8b",
      hint: "需要 X_BEARER_TOKEN。config.handle 填不带 @ 的用户名；默认排除转推和回复。"
    },
    youtube_api: {
      label: "YouTube API",
      short: "YT",
      color: "#a33b2b",
      hint: "需要 YOUTUBE_API_KEY。config.channel_id 以 UC 开头；只取标题和链接，不抓字幕。"
    },
    browser: {
      label: "浏览器渲染",
      short: "Web",
      color: "#b07a18",
      hint: "需要 browser extra 和 Chromium。适合 JS 渲染的列表页；无浏览器时会回退直连 HTML。"
    }
  };

  const TIERS = [
    ["official", "官方"],
    ["media", "媒体"],
    ["research", "研究"],
    ["industry", "产业"],
    ["government", "政府"],
    ["policy", "政策"],
    ["community", "社区"],
    ["code", "代码"]
  ];

  const DEPENDENCY_META = {
    rss: {
      level: "none",
      summary: "无需额外凭证；URL 可达且 robots.txt 允许即可。大播客 feed 可在 config 里放宽 max_bytes / timeout。",
      env: [],
      alternatives: [
        { name: "403 / Cloudflare", detail: "改用 Jina Reader（需 JINA_API_KEY）或浏览器渲染。" },
        { name: "连接超时", detail: "给运行采集器的机器配代理 / 网络出口；Lite 本身不内置代理。" }
      ]
    },
    jsonapi: {
      level: "none",
      summary: "公开 JSON 端点通常无需凭证；请确认接口允许自动读取。",
      env: [],
      alternatives: [
        { name: "接口需要登录", detail: "优先找公开 RSS/JSON；否则用浏览器渲染或人工录入。" }
      ]
    },
    html_list: {
      level: "none",
      summary: "静态 HTML 用 CSS 选择器解析，无需凭证。",
      env: [],
      alternatives: [
        { name: "内容由 JS 渲染", detail: "改用 Jina Reader 或浏览器渲染。" },
        { name: "页面有反爬", detail: "改用 Jina Reader；不要尝试绕过登录或验证码。" }
      ]
    },
    sitemap: {
      level: "none",
      summary: "公开 sitemap.xml 无需凭证。",
      env: [],
      alternatives: [
        { name: "sitemap 被限制", detail: "改用 RSS 或人工维护。" }
      ]
    },
    jina: {
      level: "key-optional",
      summary: "Jina Reader 负责抓取 JS / 反爬页面；匿名可用但限流，生产环境建议自备 key。",
      env: ["JINA_API_KEY"],
      alternatives: [
        { name: "浏览器渲染", detail: "用本地 Playwright + Chromium 渲染，无需 Jina；需要安装可选依赖。" },
        { name: "直连 HTML", detail: "页面其实是静态 HTML 时，用 CSS 选择器解析，完全无凭证。" }
      ]
    },
    x_api: {
      level: "key-required",
      summary: "X 官方 API v2 需要 bearer token；Lite 不共享凭证，也不会内置绕过方案。",
      env: ["X_BEARER_TOKEN"],
      alternatives: [
        {
          name: "Grok Bot 常驻服务",
          detail: "用已登录的 bot 常驻监听目标账号，把条目推给 Lite 的 JSON/API。适合拿不到 API 或额度不足时，需自行确认账号与平台条款。"
        },
        { name: "手动录入", detail: "把重要推文人工加入 data 种子；不依赖 token。" }
      ]
    },
    youtube_api: {
      level: "key-required",
      summary: "YouTube Data API v3 需要 key；只取标题和链接，不抓字幕。",
      env: ["YOUTUBE_API_KEY"],
      alternatives: [
        {
          name: "频道 RSS（无需 key）",
          detail: "已知 channel_id 时改用 https://www.youtube.com/feeds/videos.xml?channel_id=UC...，Lite 用 rss 类型即可。"
        },
        { name: "yt-dlp / 常驻任务", detail: "需要字幕或批量归档时，放在 Lite 之外的独立任务里。" }
      ]
    },
    browser: {
      level: "package",
      summary: "浏览器渲染需要 Playwright 和 Chromium；没有浏览器时会回退直连 HTML。",
      env: [],
      install: ['pip install -e ".[browser]"', "playwright install chromium"],
      alternatives: [
        { name: "Jina Reader", detail: "不想装 Chromium 时用 Jina 抓 JS 页面（需 JINA_API_KEY 或匿名配额）。" },
        { name: "直连 HTML", detail: "页面在源码里已有列表时，改用 HTML 选择器。" }
      ]
    }
  };

  const CONTENT_TYPES = ["article", "paper", "product", "policy", "page", "podcast", "video"];
  const ID_RE = /^[a-z0-9][a-z0-9._-]{0,119}$/;

  const DEFAULT_CONFIG = {
    rss: { content_type: "article", max_items: 30 },
    jsonapi: {
      items_path: "",
      title_field: "title",
      url_field: "url",
      summary_field: "summary",
      published_field: "published_at",
      content_type: "article",
      max_items: 30
    },
    html_list: {
      item_selector: "",
      link_selector: "a",
      content_type: "article",
      max_items: 30
    },
    sitemap: { url_pattern: "", content_type: "page", max_items: 60 },
    jina: { content_type: "article", max_items: 30 },
    x_api: { handle: "", max_items: 20, include_replies: false },
    youtube_api: { channel_id: "", max_items: 20 },
    browser: { content_type: "article", max_items: 20, fallback_direct: true }
  };

  const state = {
    base: [],
    sources: [],
    query: "",
    type: "all",
    status: "all",
    tier: "all",
    selected: new Set(),
    editingId: null,
    idTouched: false,
    typeTouched: false,
    baseGeneratedAt: "",
    sourcesFile: "",
    snapshotCount: 0
  };

  let toastTimer = 0;

  function $(id) {
    return document.getElementById(id);
  }

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function clone(value) {
    return JSON.parse(JSON.stringify(value));
  }

  function parseJson(text, fallback) {
    try {
      return JSON.parse(text);
    } catch (error) {
      return fallback;
    }
  }

  function normalizeConfig(config) {
    if (typeof config === "string") config = parseJson(config, {});
    return config && typeof config === "object" && !Array.isArray(config) ? config : {};
  }

  function normalizeSource(raw) {
    const type = TYPE_META[raw.type] ? raw.type : "rss";
    return {
      source_id: String(raw.source_id || "").trim(),
      name: String(raw.name || "").trim(),
      type: type,
      url: String(raw.url || "").trim(),
      tier: TIERS.some(function (item) { return item[0] === raw.tier; }) ? raw.tier : "community",
      enabled: raw.enabled !== false && raw.enabled !== 0 && raw.enabled !== "0",
      license: String(raw.license || "terms-review-required"),
      notes: String(raw.notes || ""),
      config: normalizeConfig(raw.config),
      last_status: String(raw.last_status || ""),
      last_fetched_at: String(raw.last_fetched_at || ""),
      last_error: String(raw.last_error || "")
    };
  }

  function seedShape(source) {
    return {
      source_id: source.source_id,
      name: source.name,
      type: source.type,
      url: source.url,
      tier: source.tier,
      license: source.license || "terms-review-required",
      notes: source.notes || "",
      config: normalizeConfig(source.config),
      enabled: source.enabled !== false
    };
  }

  function signature(source) {
    return JSON.stringify(seedShape(source));
  }

  function baseMap() {
    const map = new Map();
    state.base.forEach(function (source) {
      map.set(source.source_id, source);
    });
    return map;
  }

  function isNewDraft(source, base) {
    return !base.has(source.source_id);
  }

  function isEdited(source, base) {
    const original = base.get(source.source_id);
    return original ? signature(original) !== signature(source) : false;
  }

  function diff() {
    const base = baseMap();
    const current = new Map();
    state.sources.forEach(function (source) {
      current.set(source.source_id, source);
    });
    let added = 0;
    let changed = 0;
    state.sources.forEach(function (source) {
      if (!base.has(source.source_id)) added += 1;
      else if (signature(base.get(source.source_id)) !== signature(source)) changed += 1;
    });
    let removed = 0;
    base.forEach(function (_source, id) {
      if (!current.has(id)) removed += 1;
    });
    return { added: added, changed: changed, removed: removed, total: added + changed + removed };
  }

  function toast(message) {
    const node = $("toast");
    node.textContent = message;
    node.classList.add("show");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(function () {
      node.classList.remove("show");
    }, 2800);
  }

  function persist() {
    try {
      window.localStorage.setItem(
        STORAGE_KEY,
        JSON.stringify({
          version: 1,
          base_generated_at: state.baseGeneratedAt,
          saved_at: new Date().toISOString(),
          sources: state.sources
        })
      );
      return true;
    } catch (error) {
      toast("浏览器无法保存本地草稿；请直接导出 JSON。");
      return false;
    }
  }

  function readWorkspace() {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      if (!parsed || !Array.isArray(parsed.sources)) return null;
      return parsed;
    } catch (error) {
      return null;
    }
  }

  function loadSnapshot() {
    if (!SNAPSHOT_NODE) return { sources: [], generated_at: "", sources_file: "" };
    const parsed = parseJson(SNAPSHOT_NODE.textContent || "{}", {});
    if (Array.isArray(parsed)) return { sources: parsed, generated_at: "", sources_file: "" };
    return {
      sources: Array.isArray(parsed.sources) ? parsed.sources : [],
      generated_at: String(parsed.generated_at || ""),
      sources_file: String(parsed.sources_file || "")
    };
  }

  function mergeLiveStatus() {
    const base = baseMap();
    state.sources.forEach(function (source) {
      const live = base.get(source.source_id);
      if (!live) return;
      source.last_status = live.last_status;
      source.last_fetched_at = live.last_fetched_at;
      source.last_error = live.last_error;
    });
  }

  function bootSources() {
    const snapshot = loadSnapshot();
    state.base = snapshot.sources.map(normalizeSource);
    state.snapshotCount = state.base.length;
    state.baseGeneratedAt = snapshot.generated_at;
    state.sourcesFile = snapshot.sources_file;
    const stored = readWorkspace();
    if (stored) {
      state.sources = stored.sources.map(normalizeSource);
      mergeLiveStatus();
    } else {
      state.sources = clone(state.base);
    }
  }

  function tierLabel(value) {
    const found = TIERS.find(function (item) { return item[0] === value; });
    return found ? found[1] : value || "—";
  }

  function typeMeta(type) {
    return TYPE_META[type] || TYPE_META.rss;
  }

  function defaultConfig(type) {
    return clone(DEFAULT_CONFIG[type] || DEFAULT_CONFIG.rss);
  }

  function urlInfo(raw) {
    try {
      const parsed = new URL(String(raw || "").trim());
      if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return null;
      return {
        host: parsed.hostname.replace(/^www\./, "").toLowerCase(),
        path: parsed.pathname,
        href: parsed.href
      };
    } catch (error) {
      return null;
    }
  }

  function validHttpUrl(raw) {
    const info = urlInfo(raw);
    return info ? info.href : "";
  }

  function websiteUrl(source) {
    const configured = validHttpUrl(source.config && source.config.website);
    if (configured) return configured;
    const config = source.config || {};
    const info = urlInfo(source.url);
    if (source.type === "x_api") {
      const handle =
        String(config.handle || "").replace(/^@/, "").trim() ||
        (info ? (info.path.split("/").filter(Boolean)[0] || "").replace(/^@/, "") : "");
      if (handle && ["i", "home", "search", "intent"].indexOf(handle) === -1) {
        return "https://x.com/" + handle;
      }
      return info ? "https://x.com/" : "";
    }
    if (source.type === "youtube_api") {
      const channelId =
        String(config.channel_id || "").trim() ||
        (info && info.path.match(/\/channel\/(UC[0-9A-Za-z_-]{10,})/)
          ? info.path.match(/\/channel\/(UC[0-9A-Za-z_-]{10,})/)[1]
          : "");
      if (channelId) return "https://www.youtube.com/channel/" + channelId;
      return info ? "https://www.youtube.com/" : "";
    }
    if (!info) return "";
    if (source.type === "jina" || source.type === "html_list" || source.type === "browser") {
      return info.href;
    }
    try {
      return new URL(info.href).origin + "/";
    } catch (error) {
      return info.href;
    }
  }

  function websiteLabel(url) {
    const info = urlInfo(url);
    return info ? info.host : String(url || "");
  }

  function detectAdvisor(raw) {
    const info = urlInfo(raw);
    if (!info) return null;
    const host = info.host;
    if (host === "x.com" || host === "twitter.com" || host === "mobile.twitter.com") {
      return {
        title: "检测到 X 链接",
        text: "X 直连抓取不稳定，推荐使用官方 X API v2。它需要 X_BEARER_TOKEN；如果拿不到 token，可以用 Grok Bot 常驻服务转发，或手动录入重要推文。",
        actions: [{ label: "使用 X API v2", type: "x_api" }]
      };
    }
    if (host === "youtube.com" || host === "m.youtube.com" || host === "youtu.be") {
      if (/\/feeds\/videos\.xml/.test(info.path)) {
        return {
          title: "这是 YouTube 频道 RSS",
          text: "可以直接用 RSS 类型，无需 API key。",
          actions: [{ label: "使用 RSS 类型", type: "rss" }]
        };
      }
      const match = info.path.match(/\/channel\/(UC[0-9A-Za-z_-]{10,})/);
      if (match) {
        return {
          title: "检测到 YouTube 频道",
          text: "官方 API 需要 YOUTUBE_API_KEY；也可以直接改用频道 RSS，不需要任何 key。",
          code: "https://www.youtube.com/feeds/videos.xml?channel_id=" + match[1],
          actions: [
            {
              label: "改用频道 RSS（无 key）",
              type: "rss",
              url: "https://www.youtube.com/feeds/videos.xml?channel_id=" + match[1]
            },
            { label: "仍用 YouTube API", type: "youtube_api" }
          ]
        };
      }
      return {
        title: "检测到 YouTube 链接",
        text: "官方 API 需要 YOUTUBE_API_KEY。若拿到频道 channel_id（UC 开头），可以改用频道 RSS，完全不需要 key。",
        actions: [{ label: "使用 YouTube API", type: "youtube_api" }]
      };
    }
    if (host === "mp.weixin.qq.com") {
      return {
        title: "检测到公众号链接",
        text: "Lite 不直接采集公众号。建议走 AIHOT 公众号桥接，或人工录入；不要把登录态或 cookie 放进公开部署。",
        actions: []
      };
    }
    if (/\.(rss|atom|xml)$/i.test(info.path) || /\/(feed|rss|atom)\/?$/i.test(info.path)) {
      return {
        title: "URL 看起来是 feed",
        text: "建议使用 RSS 类型：无需凭证，Lite 会按 robots.txt 和 SSRF 规则抓取。",
        actions: [{ label: "使用 RSS 类型", type: "rss" }]
      };
    }
    if (host.endsWith(".substack.com")) {
      const feedUrl = info.href.replace(/\/+$/, "") + "/feed";
      return {
        title: "检测到 Substack",
        text: "Substack 提供公开 RSS。可以直接使用 feed 地址，无需登录。",
        code: feedUrl,
        actions: [{ label: "改用 RSS feed", type: "rss", url: feedUrl }]
      };
    }
    return null;
  }

  function dependencyNote(type) {
    if (type === "x_api") return "依赖：X_BEARER_TOKEN；替代：Grok Bot 常驻服务或手动录入。";
    if (type === "youtube_api") return "依赖：YOUTUBE_API_KEY；替代：频道 RSS（需 channel_id）。";
    if (type === "jina") return "依赖：JINA_API_KEY（匿名可用但限流）；替代：浏览器渲染。";
    if (type === "browser") return "依赖：browser extra + Chromium；替代：Jina Reader。";
    return "依赖：无（直连）。";
  }

  function dependencyShort(type) {
    if (type === "x_api") return "需 X token";
    if (type === "youtube_api") return "需 YT key";
    if (type === "jina") return "需 Jina key";
    if (type === "browser") return "需 Chromium";
    return "";
  }

  function dependencyTitle(type) {
    const meta = DEPENDENCY_META[type];
    if (!meta) return "";
    if (meta.env && meta.env.length) return "需要环境变量：" + meta.env.join(" / ");
    if (meta.install && meta.install.length) return "需要安装：" + meta.install.join("；");
    return "";
  }

  function dependencyBlock(type, prefix) {
    const meta = DEPENDENCY_META[type] || DEPENDENCY_META.rss;
    const needs = meta.env.length > 0 || (meta.install && meta.install.length > 0);
    const status = meta.env.length
      ? "需要凭证"
      : meta.install && meta.install.length
        ? "需要安装依赖"
        : "无需凭证";
    const env = meta.env.length
      ? '<div class="sm-env-list">' + meta.env.map(function (key) {
          return '<span class="sm-env">' + esc(key) + '=<button class="sm-env-copy" type="button" data-copy-env="' +
            esc(key) + '=" aria-label="复制 ' + esc(key) + '">复制</button></span>';
        }).join("") + "</div>"
      : "";
    const install = meta.install && meta.install.length
      ? '<div class="sm-env-list">' + meta.install.map(function (command) {
          return '<span class="sm-env">' + esc(command) + '<button class="sm-env-copy" type="button" data-copy-env="' +
            esc(command) + '" aria-label="复制安装命令">复制</button></span>';
        }).join("") + "</div>"
      : "";
    const alternatives = (meta.alternatives || []).length
      ? '<div class="sm-alt-list">' + meta.alternatives.map(function (item) {
          return '<div class="sm-alt"><b>' + esc(item.name) + "</b>" + esc(item.detail) + "</div>";
        }).join("") + "</div>"
      : "";
    return '<div class="sm-dep">' +
      '<div class="sm-dep-head"><h3>' + esc(prefix) + '依赖与替代方案</h3><span class="sm-dep-status' +
      (needs ? " needs" : "") + '">' + status + "</span></div>" +
      "<p>" + esc(meta.summary) + "</p>" + env + install + alternatives +
      "</div>";
  }

  function renderDependencies(type) {
    const advice = state.editingId ? null : detectAdvisor($("fUrl").value);
    const recommended = advice && advice.actions && advice.actions.length ? advice.actions[0].type : null;
    const blocks = [];
    if (recommended && recommended !== type) {
      blocks.push(dependencyBlock(recommended, "推荐 · " + typeMeta(recommended).label + " · "));
    }
    blocks.push(
      dependencyBlock(type, blocks.length ? "当前 · " + typeMeta(type).label + " · " : "")
    );
    $("dependencyPanel").innerHTML = blocks.join("");
  }

  function renderAdvisor() {
    const node = $("advisorTip");
    const advice = state.editingId ? null : detectAdvisor($("fUrl").value);
    if (!advice) {
      node.hidden = true;
      node.innerHTML = "";
      return;
    }
    const currentType = $("fType").value;
    const actions = (advice.actions || []).filter(function (action) {
      return action.type !== currentType || (action.url && action.url !== $("fUrl").value);
    });
    node.innerHTML =
      "<strong>" + esc(advice.title) + "</strong> " + esc(advice.text) +
      (advice.code ? ' <code>' + esc(advice.code) + "</code>" : "") +
      (actions.length
        ? '<div class="sm-advisor-actions">' + actions.map(function (action, index) {
            return '<button class="sm-btn" type="button" data-advice="' + index + '">' +
              esc(action.label) + "</button>";
          }).join("") + "</div>"
        : "");
    node.hidden = false;
    node.dataset.actions = JSON.stringify(actions);
  }

  function applyAdvice(index) {
    const node = $("advisorTip");
    const actions = parseJson(node.dataset.actions || "[]", []);
    const action = actions[index];
    if (!action) return;
    if (action.url) {
      $("fUrl").value = action.url;
      state.idTouched = false;
      autoName();
    }
    $("fType").value = action.type;
    state.typeTouched = true;
    syncType();
    renderAdvisor();
  }

  function updateTypeAdvice() {
    setTypeHint($("fType").value);
    renderDependencies($("fType").value);
    renderAdvisor();
  }

  function sourceById(id) {
    return state.sources.find(function (source) { return source.source_id === id; }) || null;
  }

  function statusOf(source) {
    if (source.last_status === "ok") return { cls: "ok", label: "最近成功" };
    if (source.last_status === "error") return { cls: "error", label: "最近失败" };
    if (source.last_status) return { cls: "", label: source.last_status };
    return { cls: "", label: "未采集" };
  }

  function visibleSources() {
    const query = state.query.trim().toLowerCase();
    return state.sources
      .filter(function (source) {
        if (state.type !== "all" && source.type !== state.type) return false;
        if (state.tier !== "all" && source.tier !== state.tier) return false;
        if (state.status === "enabled" && !source.enabled) return false;
        if (state.status === "disabled" && source.enabled) return false;
        if (!query) return true;
        return [source.source_id, source.name, source.url, source.notes]
          .join(" ")
          .toLowerCase()
          .indexOf(query) !== -1;
      })
      .sort(function (a, b) {
        if (a.enabled !== b.enabled) return a.enabled ? -1 : 1;
        return a.source_id.localeCompare(b.source_id);
      });
  }

  function renderStats() {
    const enabled = state.sources.filter(function (source) { return source.enabled; }).length;
    const draft = diff();
    $("statTotal").textContent = String(state.sources.length);
    $("statEnabled").textContent = String(enabled);
    $("statDisabled").textContent = String(state.sources.length - enabled);
    $("statDraft").textContent = String(draft.total);
    $("heroTotal").textContent = state.sources.length + " 个信源";
    $("heroCaption").textContent = state.snapshotCount
      ? "站点快照 " + state.snapshotCount + " 个" + (state.baseGeneratedAt ? " · " + state.baseGeneratedAt : "")
      : "尚未导入站点快照";
    $("draftState").textContent = draft.total
      ? "本地草稿：" + [draft.added ? "新增 " + draft.added : "", draft.changed ? "修改 " + draft.changed : "", draft.removed ? "移除 " + draft.removed : ""].filter(Boolean).join(" · ")
      : "与站点快照一致";
  }

  function filterButton(kind, value, label, count) {
    const pressed = state[kind] === value;
    return (
      '<button class="sm-filter" type="button" data-filter="' + kind + '" data-value="' + esc(value) +
      '" aria-pressed="' + (pressed ? "true" : "false") + '">' +
      "<span>" + esc(label) + '</span><span class="n">' + count + "</span></button>"
    );
  }

  function renderFilters() {
    const statuses = [
      ["all", "全部", state.sources.length],
      ["enabled", "已启用", state.sources.filter(function (source) { return source.enabled; }).length],
      ["disabled", "已停用", state.sources.filter(function (source) { return !source.enabled; }).length]
    ];
    $("statusFilters").innerHTML = statuses
      .map(function (row) { return filterButton("status", row[0], row[1], row[2]); })
      .join("");

    const counts = {};
    state.sources.forEach(function (source) {
      counts[source.type] = (counts[source.type] || 0) + 1;
    });
    const typeRows = [["all", "全部类型", state.sources.length]].concat(
      Object.keys(TYPE_META)
        .filter(function (type) { return counts[type]; })
        .map(function (type) { return [type, TYPE_META[type].label, counts[type]]; })
    );
    $("typeFilters").innerHTML = typeRows
      .map(function (row) { return filterButton("type", row[0], row[1], row[2]); })
      .join("");
  }

  function renderRows() {
    const rows = visibleSources();
    const base = baseMap();
    const tbody = $("sourceRows");
    tbody.innerHTML = rows
      .map(function (source) {
        const meta = typeMeta(source.type);
        const status = statusOf(source);
        const selected = state.selected.has(source.source_id);
        const fresh = isNewDraft(source, base);
        const edited = isEdited(source, base);
        const draftLabel = fresh ? "新草稿" : edited ? "已修改" : "";
        const last = source.last_fetched_at || (fresh ? "未导出" : "—");
        const errorTitle = source.last_error ? ' title="' + esc(source.last_error) + '"' : "";
        const depShort = dependencyShort(source.type);
        const depTitle = dependencyTitle(source.type);
        const siteUrl = websiteUrl(source);
        const siteLabel = websiteLabel(siteUrl);
        return (
          '<tr data-id="' + esc(source.source_id) + '" class="' +
          (source.enabled ? "" : "is-off ") + (selected ? "is-selected" : "") + '">' +
          '<td><input class="sm-check" type="checkbox" data-select="' + esc(source.source_id) +
          '" aria-label="选择 ' + esc(source.name) + '"' + (selected ? " checked" : "") + "></td>" +
          '<td class="sm-name-cell"><a class="sm-name" href="#edit" data-edit="' + esc(source.source_id) + '">' +
          esc(source.name) + "</a><span class=\"sm-id\">" + esc(source.source_id) + "</span>" +
          (siteUrl
            ? '<a class="sm-url sm-site-link" href="' + esc(siteUrl) +
              '" target="_blank" rel="noopener noreferrer" title="打开原站：' + esc(siteUrl) + '">' +
              esc(siteLabel) + " ↗</a>"
            : '<span class="sm-url">—</span>') + "</td>" +
          '<td><span class="sm-type" style="--type-color:' + meta.color + '">' + esc(meta.short) +
          "</span>" +
          (depShort ? '<span class="sm-dep-warn" title="' + esc(depTitle) + '">' + esc(depShort) + "</span>" : "") +
          "</td>" +
          '<td class="sm-col-tier">' + esc(tierLabel(source.tier)) + "</td>" +
          '<td><div class="sm-status"><button class="sm-toggle" type="button" role="switch" aria-checked="' +
          (source.enabled ? "true" : "false") + '" data-toggle="' + esc(source.source_id) +
          '" aria-label="' + (source.enabled ? "停用" : "启用") + " " + esc(source.name) + '"></button>' +
          "<span>" + (source.enabled ? "启用" : "停用") + "</span></div>" +
          '<span class="sm-last"' + errorTitle + "><span class=\"sm-dot " + status.cls + '"></span> ' +
          esc(draftLabel || status.label) + "</span></td>" +
          '<td class="sm-col-last"><span class="sm-last">' + esc(last) +
          (source.last_status === "error" ? " · 失败" : "") + "</span></td>" +
          '<td><div class="sm-actions"><button class="sm-row-edit" type="button" data-edit="' +
          esc(source.source_id) + '" aria-label="编辑 ' + esc(source.name) + '">✎</button></div></td></tr>'
        );
      })
      .join("");
    $("emptyState").hidden = rows.length > 0;
    $("visibleCount").textContent = "显示 " + rows.length + " / " + state.sources.length + " 个信源";
    const visibleSelected = rows.filter(function (source) { return state.selected.has(source.source_id); }).length;
    const selectAll = $("selectAll");
    selectAll.checked = rows.length > 0 && visibleSelected === rows.length;
    selectAll.indeterminate = visibleSelected > 0 && visibleSelected < rows.length;
  }

  function renderBulk() {
    const count = state.selected.size;
    $("bulkBar").hidden = count === 0;
    $("bulkCount").textContent = "已选 " + count + " 项";
  }

  function render() {
    renderStats();
    renderFilters();
    renderRows();
    renderBulk();
  }

  function setFilter(kind, value) {
    state[kind] = value;
    render();
  }

  function toggleSelection(id, checked) {
    if (checked) state.selected.add(id);
    else state.selected.delete(id);
    renderRows();
    renderBulk();
  }

  function updateEnabled(id, enabled) {
    const source = sourceById(id);
    if (!source) return;
    source.enabled = enabled;
    persist();
    render();
    toast(enabled ? "已启用 " + source.name : "已停用 " + source.name);
  }

  function bulkSetEnabled(enabled) {
    if (!state.selected.size) return;
    state.sources.forEach(function (source) {
      if (state.selected.has(source.source_id)) source.enabled = enabled;
    });
    persist();
    render();
    toast((enabled ? "已启用 " : "已停用 ") + state.selected.size + " 个信源");
  }

  function slugify(value) {
    return String(value || "")
      .toLowerCase()
      .replace(/^https?:\/\//, "")
      .replace(/^www\./, "")
      .replace(/[^a-z0-9]+/g, "-")
      .replace(/^-+|-+$/g, "")
      .slice(0, 90);
  }

  function candidateId(name, url, type) {
    let base = "";
    try {
      const parsed = new URL(url);
      base = slugify(parsed.hostname);
    } catch (error) {
      base = slugify(name);
    }
    if (!base) base = slugify(name) || "source";
    base = (base + "-" + type).slice(0, 110);
    let id = base;
    let suffix = 2;
    while (sourceById(id) && id !== state.editingId) {
      id = (base + "-" + suffix).slice(0, 120);
      suffix += 1;
    }
    return id;
  }

  function fillSelect(select, rows, selected) {
    select.innerHTML = rows
      .map(function (row) {
        return '<option value="' + esc(row[0]) + '">' + esc(row[1]) + "</option>";
      })
      .join("");
    select.value = selected;
  }

  function initStaticOptions() {
    fillSelect($("fType"), Object.keys(TYPE_META).map(function (type) {
      return [type, TYPE_META[type].label];
    }), "rss");
    fillSelect($("fTier"), TIERS, "community");
    fillSelect($("fContentType"), CONTENT_TYPES.map(function (type) { return [type, type]; }), "article");
    fillSelect($("tierFilter"), [["all", "全部层级"]].concat(TIERS), "all");
  }

  function configForEditor(config) {
    const copy = clone(config || {});
    delete copy.content_type;
    delete copy.max_items;
    delete copy.website;
    return copy;
  }

  function setTypeHint(type) {
    const meta = typeMeta(type);
    $("typeHint").innerHTML = "<b>" + esc(meta.label) + "</b> · " + esc(meta.hint);
  }

  function openEditor(id) {
    state.editingId = id || null;
    state.idTouched = Boolean(id);
    state.typeTouched = Boolean(id);
    const source = id ? sourceById(id) : null;
    const draft = source
      ? clone(source)
      : {
          source_id: "",
          name: "",
          type: "rss",
          url: "",
          tier: "community",
          enabled: true,
          license: "terms-review-required",
          notes: "",
          config: defaultConfig("rss"),
          last_status: "",
          last_fetched_at: "",
          last_error: ""
        };
    $("editorTitle").textContent = source ? "编辑信源" : "新增信源";
    $("editorSubtitle").textContent = source
      ? "只修改浏览器草稿；导出后才会影响本地数据库。"
      : "先存为浏览器草稿，导出后再应用到本地数据库。";
    $("fName").value = draft.name;
    $("fId").value = draft.source_id;
    $("fId").disabled = Boolean(source);
    $("fUrl").value = draft.url;
    $("fWebsite").value = String(draft.config.website || "");
    $("fType").value = draft.type;
    $("fTier").value = draft.tier;
    $("fContentType").value = String(draft.config.content_type || "article");
    $("fMaxItems").value = String(draft.config.max_items || 30);
    $("fEnabled").checked = draft.enabled;
    $("fConfig").value = JSON.stringify(configForEditor(draft.config), null, 2);
    $("formError").classList.remove("show");
    $("formError").textContent = "";
    setTypeHint(draft.type);
    renderDependencies(draft.type);
    renderAdvisor();
    $("editorDialog").showModal();
    window.setTimeout(function () { $("fName").focus(); }, 30);
  }

  function closeDialog(id) {
    const dialog = $(id);
    if (dialog && dialog.open) dialog.close();
  }

  function formError(messages) {
    const node = $("formError");
    node.textContent = messages.join("；");
    node.classList.add("show");
  }

  function readConfigTextarea() {
    const raw = $("fConfig").value.trim();
    if (!raw) return {};
    const parsed = parseJson(raw, null);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new Error("高级 config 必须是 JSON 对象");
    }
    return parsed;
  }

  function deriveHandle(url) {
    try {
      const parts = new URL(url);
      const host = parts.hostname.replace(/^www\./, "").toLowerCase();
      if (host !== "x.com" && host !== "twitter.com") return "";
      return parts.pathname.split("/").filter(Boolean)[0] || "";
    } catch (error) {
      return "";
    }
  }

  function validateDraft(draft) {
    const errors = [];
    if (!draft.name) errors.push("名称不能为空");
    else if (draft.name.length > 200) errors.push("名称不能超过 200 字符");
    if (!draft.source_id) errors.push("source_id 不能为空");
    else if (!ID_RE.test(draft.source_id)) errors.push("source_id 只能用小写字母、数字、点、下划线或连字符");
    const duplicate = state.sources.some(function (source) {
      return source.source_id === draft.source_id && source.source_id !== state.editingId;
    });
    if (duplicate) errors.push("source_id 已存在");
    if (!draft.url) {
      errors.push("URL 不能为空");
    } else {
      try {
        const parsed = new URL(draft.url);
        if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
          errors.push("URL 只支持 http/https");
        }
      } catch (error) {
        errors.push("URL 格式不正确");
      }
    }
    if (!TYPE_META[draft.type]) errors.push("未知的信源类型");
    if (draft.type === "x_api" && !String(draft.config.handle || "").trim()) {
      errors.push("X API 需要 config.handle（不带 @）");
    }
    if (draft.type === "youtube_api" && !String(draft.config.channel_id || "").trim()) {
      errors.push("YouTube API 需要 config.channel_id（以 UC 开头）");
    }
    const maxItems = Number(draft.config.max_items);
    if (!Number.isFinite(maxItems) || maxItems < 1 || maxItems > 200) {
      errors.push("max_items 需在 1–200 之间");
    }
    return errors;
  }

  function collectDraft() {
    let config;
    try {
      config = readConfigTextarea();
    } catch (error) {
      formError([error.message]);
      return null;
    }
    config.content_type = $("fContentType").value;
    config.max_items = Number($("fMaxItems").value || 30);
    const websiteRaw = $("fWebsite").value.trim();
    if (websiteRaw) {
      const website = validHttpUrl(websiteRaw);
      if (!website) {
        formError(["原站链接必须是 http/https URL"]);
        return null;
      }
      config.website = website;
    } else {
      delete config.website;
    }
    const type = $("fType").value;
    const existing = sourceById(state.editingId || "") || {};
    let notes = existing.notes || "通过信源工作台添加；请自行核对发布方条款与 robots.txt。";
    notes = notes.replace(/(?:^|\s)依赖：[^。]*。/g, " ").replace(/\s+/g, " ").trim();
    notes = (notes + " " + dependencyNote(type)).trim();
    const draft = {
      source_id: $("fId").value.trim(),
      name: $("fName").value.trim(),
      type: type,
      url: $("fUrl").value.trim(),
      tier: $("fTier").value,
      enabled: $("fEnabled").checked,
      license: existing.license || "terms-review-required",
      notes: notes,
      config: config,
      last_status: existing.last_status || "",
      last_fetched_at: existing.last_fetched_at || "",
      last_error: existing.last_error || ""
    };
    if (type === "x_api" && !draft.config.handle) {
      const handle = deriveHandle(draft.url);
      if (handle) draft.config.handle = handle.replace(/^@/, "");
    }
    const errors = validateDraft(draft);
    if (errors.length) {
      formError(errors);
      return null;
    }
    $("formError").classList.remove("show");
    return draft;
  }

  function saveFromForm(event) {
    event.preventDefault();
    const draft = collectDraft();
    if (!draft) return;
    if (state.editingId) {
      const index = state.sources.findIndex(function (source) {
        return source.source_id === state.editingId;
      });
      if (index >= 0) state.sources[index] = draft;
    } else {
      state.sources.push(draft);
    }
    persist();
    render();
    closeDialog("editorDialog");
    toast(state.editingId ? "已更新 " + draft.name : "已加入草稿：" + draft.name);
    state.editingId = null;
  }

  function autoId() {
    if (state.idTouched || state.editingId) return;
    const id = candidateId($("fName").value, $("fUrl").value, $("fType").value);
    $("fId").value = id;
  }

  function autoName() {
    if (state.editingId || $("fName").value.trim()) return;
    try {
      const parsed = new URL($("fUrl").value);
      $("fName").value = parsed.hostname.replace(/^www\./, "");
    } catch (error) {
      /* keep empty */
    }
  }

  function syncType() {
    const type = $("fType").value;
    setTypeHint(type);
    let current = {};
    try {
      current = readConfigTextarea();
    } catch (error) {
      current = {};
    }
    const defaults = defaultConfig(type);
    const merged = state.editingId ? Object.assign({}, defaults, current) : defaults;
    $("fConfig").value = JSON.stringify(configForEditor(merged), null, 2);
    $("fMaxItems").value = String(merged.max_items || 30);
    if (CONTENT_TYPES.indexOf(String(merged.content_type)) !== -1) {
      $("fContentType").value = merged.content_type;
    }
    autoId();
    renderDependencies(type);
    renderAdvisor();
  }

  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) {
      return navigator.clipboard.writeText(text).then(function () { return true; }).catch(function () { return false; });
    }
    const node = document.createElement("textarea");
    node.value = text;
    node.setAttribute("readonly", "");
    node.style.position = "fixed";
    node.style.opacity = "0";
    document.body.appendChild(node);
    node.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch (error) {
      ok = false;
    }
    document.body.removeChild(node);
    return Promise.resolve(ok);
  }

  function copyProbe() {
    const url = $("fUrl").value.trim();
    if (!url) {
      formError(["先填写 URL，再复制探测命令"]);
      return;
    }
    const command = 'python -m app.cli onboard "' + url + '"';
    copyText(command).then(function (ok) {
      toast(ok ? "已复制探测命令" : "复制失败，请手动复制：" + command);
    });
  }

  function buildSeed() {
    return state.sources
      .slice()
      .sort(function (a, b) { return a.source_id.localeCompare(b.source_id); })
      .map(seedShape);
  }

  function exportTargetPath() {
    return state.sourcesFile || ".local/seeds/sources.private.json";
  }

  function exportFilename() {
    const parts = exportTargetPath().split(/[\\/]/);
    return parts[parts.length - 1] || "sources.private.json";
  }

  function exportStats(seed) {
    const enabled = seed.filter(function (source) { return source.enabled; }).length;
    const types = {};
    seed.forEach(function (source) { types[source.type] = (types[source.type] || 0) + 1; });
    return (
      '<span class="sm-pill">' + seed.length + " 个源</span>" +
      '<span class="sm-pill">' + enabled + " 启用 / " + (seed.length - enabled) + " 停用</span>" +
      '<span class="sm-pill">' + Object.keys(types).sort().map(function (type) {
        return type + " " + types[type];
      }).join(" · ") + "</span>"
    );
  }

  function openExport() {
    const seed = buildSeed();
    const json = JSON.stringify(seed, null, 2);
    $("exportJson").textContent = json;
    $("exportStats").innerHTML = exportStats(seed);
    $("exportTarget").innerHTML =
      "建议保存到 <code>" + esc(exportTargetPath()) + "</code>（即当前 SOURCES_FILE）；不确定时先下载备份。";
    $("exportDialog").showModal();
  }

  function downloadText(filename, text) {
    const blob = new Blob([text], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    document.body.appendChild(anchor);
    anchor.click();
    document.body.removeChild(anchor);
    window.setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }

  function saveSeedFile() {
    const json = $("exportJson").textContent;
    if (!window.showSaveFilePicker) {
      downloadText(exportFilename(), json);
      toast("当前浏览器不支持直接写文件，已改为下载");
      return;
    }
    window.showSaveFilePicker({
      suggestedName: exportFilename(),
      types: [{ description: "JSON", accept: { "application/json": [".json"] } }]
    }).then(function (handle) {
      return handle.createWritable().then(function (writable) {
        return writable.write(json).then(function () { return writable.close(); });
      }).then(function () { return handle.name; });
    }).then(function (name) {
      toast("已保存到 " + name);
    }).catch(function (error) {
      if (error && error.name === "AbortError") return;
      downloadText(exportFilename(), json);
      toast("无法直接写文件，已改为下载");
    });
  }

  function importFile(file) {
    const reader = new FileReader();
    reader.onload = function () {
      let parsed;
      try {
        parsed = JSON.parse(String(reader.result || ""));
      } catch (error) {
        toast("导入失败：不是有效 JSON");
        return;
      }
      const rows = Array.isArray(parsed) ? parsed : parsed && Array.isArray(parsed.sources) ? parsed.sources : null;
      if (!rows) {
        toast("导入失败：需要种子数组或包含 sources 的对象");
        return;
      }
      const next = rows.map(normalizeSource);
      const bad = next.filter(function (source, index) {
        const rawType = rows[index] && rows[index].type;
        let validUrl = false;
        try {
          const parsed = new URL(source.url);
          validUrl = parsed.protocol === "http:" || parsed.protocol === "https:";
        } catch (error) {
          validUrl = false;
        }
        return (
          !source.source_id ||
          !ID_RE.test(source.source_id) ||
          !source.name ||
          !validUrl ||
          (rawType && !TYPE_META[rawType])
        );
      });
      if (bad.length) {
        toast("导入失败：" + bad.length + " 条记录缺少 id、名称、有效 URL 或类型无法识别");
        return;
      }
      const ids = new Set();
      const duplicate = next.find(function (source) {
        if (ids.has(source.source_id)) return true;
        ids.add(source.source_id);
        return false;
      });
      if (duplicate) {
        toast("导入失败：source_id 重复（" + duplicate.source_id + "）");
        return;
      }
      if (!window.confirm("将用 " + next.length + " 个源替换当前浏览器草稿，继续？")) return;
      state.sources = next;
      state.selected.clear();
      persist();
      render();
      toast("已导入 " + next.length + " 个源");
    };
    reader.readAsText(file);
  }

  function resetWorkspace() {
    if (!window.confirm("放弃本地草稿，恢复为站点快照？")) return;
    state.sources = clone(state.base);
    state.selected.clear();
    persist();
    render();
    toast("已恢复站点快照");
  }

  function bindEvents() {
    $("searchInput").addEventListener("input", function (event) {
      state.query = event.target.value;
      renderRows();
    });
    $("tierFilter").addEventListener("change", function (event) {
      state.tier = event.target.value;
      renderRows();
    });
    document.addEventListener("click", function (event) {
      const filter = event.target.closest("[data-filter]");
      if (filter) {
        setFilter(filter.dataset.filter, filter.dataset.value);
        return;
      }
      const edit = event.target.closest("[data-edit]");
      if (edit) {
        event.preventDefault();
        openEditor(edit.dataset.edit);
        return;
      }
      const toggle = event.target.closest("[data-toggle]");
      if (toggle) {
        const source = sourceById(toggle.dataset.toggle);
        if (source) updateEnabled(source.source_id, !source.enabled);
        return;
      }
      const bulk = event.target.closest("[data-bulk]");
      if (bulk) {
        const action = bulk.dataset.bulk;
        if (action === "enable") bulkSetEnabled(true);
        else if (action === "disable") bulkSetEnabled(false);
        else if (action === "clear") {
          state.selected.clear();
          renderRows();
          renderBulk();
        }
        return;
      }
      const advice = event.target.closest("[data-advice]");
      if (advice) {
        applyAdvice(Number(advice.dataset.advice));
        return;
      }
      const copyEnv = event.target.closest("[data-copy-env]");
      if (copyEnv) {
        copyText(copyEnv.dataset.copyEnv).then(function (ok) {
          toast(ok ? "已复制：" + copyEnv.dataset.copyEnv : "复制失败，请手动输入");
        });
        return;
      }
      const close = event.target.closest("[data-close]");
      if (close) closeDialog(close.dataset.close);
    });

    $("sourceRows").addEventListener("change", function (event) {
      const box = event.target.closest("[data-select]");
      if (box) toggleSelection(box.dataset.select, box.checked);
    });
    $("selectAll").addEventListener("change", function (event) {
      const visible = visibleSources();
      if (event.target.checked) visible.forEach(function (source) { state.selected.add(source.source_id); });
      else visible.forEach(function (source) { state.selected.delete(source.source_id); });
      renderRows();
      renderBulk();
    });

    $("addBtn").addEventListener("click", function () { openEditor(null); });
    $("exportBtn").addEventListener("click", openExport);
    $("resetBtn").addEventListener("click", resetWorkspace);
    $("importBtn").addEventListener("click", function () { $("importFile").click(); });
    $("importFile").addEventListener("change", function (event) {
      const file = event.target.files && event.target.files[0];
      if (file) importFile(file);
      event.target.value = "";
    });

    $("editorForm").addEventListener("submit", saveFromForm);
    $("fType").addEventListener("change", function () {
      state.typeTouched = true;
      syncType();
    });
    $("fId").addEventListener("input", function () { state.idTouched = true; });
    $("fUrl").addEventListener("input", function () {
      autoName();
      autoId();
      renderDependencies($("fType").value);
      renderAdvisor();
    });
    $("fName").addEventListener("input", autoId);
    $("copyProbeBtn").addEventListener("click", copyProbe);

    $("copyExportBtn").addEventListener("click", function () {
      copyText($("exportJson").textContent).then(function (ok) {
        toast(ok ? "已复制完整种子 JSON" : "复制失败，请手动选择文本");
      });
    });
    $("downloadBtn").addEventListener("click", function () {
      downloadText(exportFilename(), $("exportJson").textContent);
    });
    $("saveFileBtn").addEventListener("click", saveSeedFile);

    ["editorDialog", "exportDialog"].forEach(function (id) {
      const dialog = $(id);
      dialog.addEventListener("click", function (event) {
        if (event.target === dialog) dialog.close();
      });
    });
  }

  function init() {
    initStaticOptions();
    bootSources();
    bindEvents();
    render();
    window.__SOURCE_MANAGER_READY__ = true;
    window.SourceManager = {
      state: state,
      buildSeed: buildSeed,
      normalizeSource: normalizeSource,
      defaultConfig: defaultConfig,
      validateDraft: validateDraft
    };
  }

  init();
})();
