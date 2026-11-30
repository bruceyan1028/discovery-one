/* Channel Studio — local-first channel rule editor. No network calls. */
(function () {
  "use strict";

  const STORAGE_KEY = "dl.channels.workspace.v1";
  const SNAPSHOT_NODE = document.getElementById("channelSnapshot");
  const CONDITION_TYPES = [
    ["keyword", "keyword · 全文任意词"],
    ["keywordAll", "keywordAll · 全文全部词"],
    ["keywordTitle", "keywordTitle · 仅标题"],
    ["topic", "topic · 主题 id"],
    ["entity", "entity · 实体 id/名称"],
    ["region", "region · 地区代码"],
    ["sourceTier", "sourceTier · 来源层级"],
    ["sourceId", "sourceId · 来源 id"]
  ];
  const SOURCE_TIERS = ["official", "media", "research", "industry", "government", "policy", "community", "code"];

  const state = {
    base: [],
    channels: [],
    sources: [],
    signals: [],
    selectedId: "",
    signalId: "",
    signalQuery: "",
    baseGeneratedAt: "",
    channelsFile: ""
  };
  let toastTimer = 0;

  function $(id) { return document.getElementById(id); }
  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function clone(value) { return JSON.parse(JSON.stringify(value)); }
  function asArray(value) { return Array.isArray(value) ? value : value == null ? [] : [value]; }
  function splitTerms(value) {
    return String(value || "").split(",").map(function (item) { return item.trim(); }).filter(Boolean);
  }
  function slug(value) {
    return String(value || "").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 80);
  }
  function toast(message) {
    const node = $("toast");
    node.textContent = message;
    node.classList.add("show");
    window.clearTimeout(toastTimer);
    toastTimer = window.setTimeout(function () { node.classList.remove("show"); }, 2800);
  }
  function persist() {
    try {
      window.localStorage.setItem(STORAGE_KEY, JSON.stringify({
        version: 1,
        base_generated_at: state.baseGeneratedAt,
        saved_at: new Date().toISOString(),
        channels: state.channels
      }));
      return true;
    } catch (error) {
      toast("浏览器无法保存草稿；请直接导出 JSON。");
      return false;
    }
  }
  function readWorkspace() {
    try {
      const raw = window.localStorage.getItem(STORAGE_KEY);
      if (!raw) return null;
      const parsed = JSON.parse(raw);
      return parsed && Array.isArray(parsed.channels) ? parsed : null;
    } catch (error) { return null; }
  }
  function loadSnapshot() {
    const parsed = JSON.parse((SNAPSHOT_NODE && SNAPSHOT_NODE.textContent) || "{}");
    return {
      channels: Array.isArray(parsed.channels) ? parsed.channels : [],
      sources: Array.isArray(parsed.sources) ? parsed.sources : [],
      signals: Array.isArray(parsed.signals) ? parsed.signals : [],
      generated_at: String(parsed.generated_at || ""),
      channels_file: String(parsed.channels_file || "")
    };
  }
  function normalizeCondition(condition) {
    if (!condition || typeof condition !== "object" || Array.isArray(condition)) return null;
    return {
      type: String(condition.type || "keyword"),
      any: asArray(condition.any || condition.all || []).map(String)
    };
  }
  function normalizeConditions(raw) {
    if (Array.isArray(raw)) return raw.map(normalizeCondition).filter(Boolean);
    const one = normalizeCondition(raw);
    return one ? one : {};
  }
  function normalizeRule(raw, index) {
    return {
      rule_id: String(raw.rule_id || "rule-" + (index + 1)),
      name: String(raw.name || ""),
      mode: String(raw.mode || "include").toLowerCase() === "exclude" ? "exclude" : "include",
      priority: Number(raw.priority || index + 1),
      conditions: normalizeConditions(raw.conditions),
      sourceIds: asArray(raw.sourceIds || []).map(String),
      requireInclude: Array.isArray(raw.requireInclude) ? raw.requireInclude.map(normalizeCondition).filter(Boolean) : []
    };
  }
  function normalizeChannel(raw) {
    const dedicated = Array.isArray(raw.dedicated_sources) ? raw.dedicated_sources : [];
    return {
      channel_id: String(raw.channel_id || raw.id || ""),
      name: String(raw.name || ""),
      description: String(raw.description || ""),
      status: String(raw.status || "active") === "paused" ? "paused" : "active",
      regions: asArray(raw.regions || []).map(String),
      dedicated_sources: dedicated.map(function (item) {
        return typeof item === "string" ? { source_id: item, note: "" } : { source_id: String(item.source_id || ""), note: String(item.note || "") };
      }).filter(function (item) { return item.source_id; }),
      rules: (Array.isArray(raw.rules) ? raw.rules : []).map(normalizeRule)
    };
  }
  function boot() {
    const snapshot = loadSnapshot();
    state.base = snapshot.channels.map(normalizeChannel);
    state.sources = snapshot.sources;
    state.signals = snapshot.signals;
    state.baseGeneratedAt = snapshot.generated_at;
    state.channelsFile = snapshot.channels_file;
    const stored = readWorkspace();
    state.channels = stored ? stored.channels.map(normalizeChannel) : clone(state.base);
    state.selectedId = state.channels.length ? state.channels[0].channel_id : "";
    state.signalId = state.signals.length ? state.signals[0].signal_id : "";
  }
  function channelById(id) { return state.channels.find(function (channel) { return channel.channel_id === id; }) || null; }
  function sourceName(id) {
    const source = state.sources.find(function (item) { return item.source_id === id; });
    return source ? source.name : id;
  }
  function ruleCount(channel) { return channel ? channel.rules.length : 0; }
  function dirtyCount() {
    const base = new Map(state.base.map(function (channel) { return [channel.channel_id, JSON.stringify(channel)]; }));
    const current = new Set();
    let dirty = 0;
    state.channels.forEach(function (channel) {
      current.add(channel.channel_id);
      if (base.get(channel.channel_id) !== JSON.stringify(channel)) dirty += 1;
    });
    base.forEach(function (_value, id) { if (!current.has(id)) dirty += 1; });
    return dirty;
  }
  function renderStats() {
    const rules = state.channels.reduce(function (sum, channel) { return sum + channel.rules.length; }, 0);
    $("heroChannels").textContent = state.channels.length + " 个频道";
    $("heroCaption").textContent = "样例信号 " + state.signals.length + " 条" + (state.baseGeneratedAt ? " · " + state.baseGeneratedAt : "");
    $("statRules").textContent = String(rules);
    $("statSignals").textContent = String(state.signals.length);
    $("statDirty").textContent = String(dirtyCount());
    $("dirtyLabel").textContent = dirtyCount() ? dirtyCount() + " 个频道未导出" : "";
  }
  function renderChannelList() {
    $("channelList").innerHTML = state.channels.map(function (channel) {
      const active = channel.channel_id === state.selectedId;
      return '<button class="cs-channel ' + (active ? "active" : "") + '" type="button" data-channel="' + esc(channel.channel_id) + '">' +
        '<span><b><span class="cs-status-dot ' + esc(channel.status) + '"></span>' + esc(channel.name || channel.channel_id) + '</b>' +
        '<small>' + esc(channel.channel_id) + '</small></span><span class="n">' + channel.rules.length + 'R</span></button>';
    }).join("") || '<p class="cs-muted">还没有频道，点 ＋ 新增。</p>';
  }
  function conditionsToRows(conditions) {
    if (Array.isArray(conditions)) return conditions.map(normalizeCondition).filter(Boolean);
    const one = normalizeCondition(conditions);
    return one ? [one] : [];
  }
  function conditionRowsHtml(rows) {
    return rows.map(function (condition, index) {
      return '<div class="cs-cond" data-cond="' + index + '">' +
        '<select class="cs-cond-type" data-cond-field="type">' + CONDITION_TYPES.map(function (item) {
          return '<option value="' + item[0] + '"' + (item[0] === condition.type ? " selected" : "") + '>' + esc(item[1]) + '</option>';
        }).join("") + '</select>' +
        '<input data-cond-field="terms" value="' + esc((condition.any || []).join(", ")) + '" placeholder="词或 id，用逗号分隔">' +
        '<button class="cs-x-btn" type="button" data-action="remove-condition" aria-label="删除条件">×</button></div>';
    }).join("");
  }
  function ruleHtml(rule, index) {
    const rows = conditionsToRows(rule.conditions);
    return '<div class="cs-rule" data-rule="' + index + '">' +
      '<div class="cs-rule-head">' +
        '<input data-rule-field="name" value="' + esc(rule.name) + '" placeholder="规则名称">' +
        '<select class="cs-rule-mode" data-rule-field="mode"><option value="include"' + (rule.mode === "include" ? " selected" : "") + '>include</option><option value="exclude"' + (rule.mode === "exclude" ? " selected" : "") + '>exclude</option></select>' +
        '<input type="number" min="1" max="999" data-rule-field="priority" value="' + Number(rule.priority || 1) + '" aria-label="优先级">' +
        '<button class="cs-x-btn" type="button" data-action="remove-rule" aria-label="删除规则">×</button>' +
      '</div>' +
      '<div class="cs-conds">' + conditionRowsHtml(rows) + '</div>' +
      '<button class="cs-btn cs-quiet" type="button" data-action="add-condition">＋ 条件</button>' +
      '<details class="cs-rule-adv"><summary>高级：sourceIds / requireInclude</summary><div class="cs-grid">' +
        '<label class="cs-field"><span>sourceIds（逗号分隔）</span><input data-rule-field="sourceIds" value="' + esc((rule.sourceIds || []).join(", ")) + '"></label>' +
        '<label class="cs-field cs-span2"><span>requireInclude（条件数组 JSON）</span><textarea data-rule-field="requireInclude" spellcheck="false">' + esc(JSON.stringify(rule.requireInclude || [], null, 2)) + '</textarea></label>' +
      '</div></details></div>';
  }
  function renderEditor() {
    const channel = channelById(state.selectedId);
    if (!channel) {
      $("editor").innerHTML = '<div class="cs-empty">左侧选择一个频道，或新增一个。</div>';
      $("editorTitle").textContent = "选择一个频道";
      return;
    }
    $("editorTitle").textContent = channel.name || channel.channel_id;
    $("editor").innerHTML = '<div class="cs-grid">' +
      '<label class="cs-field"><span>频道名称</span><input data-field="name" value="' + esc(channel.name) + '"></label>' +
      '<label class="cs-field"><span>channel_id（固定）</span><input value="' + esc(channel.channel_id) + '" disabled></label>' +
      '<label class="cs-field cs-span2"><span>描述</span><textarea data-field="description">' + esc(channel.description) + '</textarea></label>' +
      '<label class="cs-field"><span>状态</span><select data-field="status"><option value="active"' + (channel.status === "active" ? " selected" : "") + '>active · 参与计算</option><option value="paused"' + (channel.status === "paused" ? " selected" : "") + '>paused · 暂停</option></select></label>' +
      '<label class="cs-field"><span>地区闸门（逗号分隔，留空不限）</span><input data-field="regions" value="' + esc(channel.regions.join(", ")) + '" placeholder="us, eu, cn"></label>' +
      '<label class="cs-field cs-span2"><span>专有源 source_id（逗号分隔）</span><input data-field="dedicated" list="sourceOptions" value="' + esc(channel.dedicated_sources.map(function (item) { return item.source_id; }).join(", ")) + '"><small>专有源直接进入频道，不受地区闸门限制。</small></label>' +
      '</div>' +
      '<div class="cs-section-head"><div><h3>规则</h3><p class="cs-hint">同一规则内条件 AND；规则之间 OR；exclude 优先。</p></div><button class="cs-btn" type="button" data-action="add-rule">＋ 规则</button></div>' +
      '<div id="rulesList">' + channel.rules.map(ruleHtml).join("") + '</div>' +
      '<div class="cs-section-head"><span class="cs-hint">channel_id 导出后作为主键，不在这里改名。</span><button class="cs-btn cs-danger" type="button" data-action="delete-channel">删除频道</button></div>' +
      '<datalist id="sourceOptions">' + state.sources.map(function (source) {
        return '<option value="' + esc(source.source_id) + '">' + esc(source.name) + '</option>';
      }).join("") + '</datalist>';
  }
  function renderSignalSelect() {
    const query = state.signalQuery.trim().toLowerCase();
    const options = state.signals.filter(function (signal) {
      if (!query) return true;
      return ((signal.title || "") + " " + ((signal.source || {}).name || "")).toLowerCase().indexOf(query) !== -1;
    });
    if (!options.some(function (signal) { return signal.signal_id === state.signalId; }) && options.length) {
      state.signalId = options[0].signal_id;
    }
    $("signalSelect").innerHTML = options.map(function (signal) {
      return '<option value="' + esc(signal.signal_id) + '"' + (signal.signal_id === state.signalId ? " selected" : "") + '>' +
        esc((signal.title || "").slice(0, 80)) + ' · ' + esc((signal.source || {}).name || "") + '</option>';
    }).join("") || '<option value="">没有匹配的样例信号</option>';
  }
  function render() {
    renderChannelList();
    renderEditor();
    renderSignalSelect();
    renderStats();
  }
  function selectChannel(id) {
    state.selectedId = id;
    renderChannelList();
    renderEditor();
    renderStats();
  }
  function updateChannelField(field, value) {
    const channel = channelById(state.selectedId);
    if (!channel) return;
    if (field === "regions") channel.regions = splitTerms(value);
    else if (field === "dedicated") {
      const previous = new Map(channel.dedicated_sources.map(function (item) { return [item.source_id, item.note]; }));
      channel.dedicated_sources = splitTerms(value).map(function (id) {
        return { source_id: id, note: previous.get(id) || "" };
      });
    } else if (field === "status") channel.status = value === "paused" ? "paused" : "active";
    else channel[field] = value;
    persist(); renderStats(); renderChannelList();
  }
  function updateRule(index, field, value) {
    const channel = channelById(state.selectedId);
    const rule = channel && channel.rules[index];
    if (!rule) return;
    if (field === "priority") rule.priority = Math.max(1, Number(value || 1));
    else if (field === "mode") rule.mode = value === "exclude" ? "exclude" : "include";
    else if (field === "sourceIds") rule.sourceIds = splitTerms(value);
    else if (field === "requireInclude") {
      try {
        const parsed = JSON.parse(value || "[]");
        if (!Array.isArray(parsed)) throw new Error("not array");
        rule.requireInclude = parsed.map(normalizeCondition).filter(Boolean);
      } catch (error) {
        rule.requireInclude = rule.requireInclude || [];
      }
    } else rule[field] = value;
    persist(); renderStats();
  }
  function updateCondition(ruleIndex, condIndex, field, value) {
    const channel = channelById(state.selectedId);
    const rule = channel && channel.rules[ruleIndex];
    if (!rule) return;
    const rows = conditionsToRows(rule.conditions);
    if (!rows[condIndex]) return;
    if (field === "type") rows[condIndex].type = value;
    else rows[condIndex].any = splitTerms(value);
    rule.conditions = rows.length === 1 ? rows[0] : rows;
    persist(); renderStats();
  }
  function addChannel() {
    let index = state.channels.length + 1;
    let id = "channel-" + index;
    while (channelById(id)) { index += 1; id = "channel-" + index; }
    const channel = {
      channel_id: id,
      name: "新频道 " + index,
      description: "",
      status: "active",
      regions: [],
      dedicated_sources: [],
      rules: []
    };
    state.channels.push(channel);
    state.selectedId = id;
    persist(); render();
    toast("已新增频道 " + id);
  }
  function addRule() {
    const channel = channelById(state.selectedId);
    if (!channel) return;
    let index = channel.rules.length + 1;
    let id = channel.channel_id + "-rule-" + index;
    const existing = new Set(state.channels.flatMap(function (item) { return item.rules.map(function (rule) { return rule.rule_id; }); }));
    while (existing.has(id)) { index += 1; id = channel.channel_id + "-rule-" + index; }
    channel.rules.push({ rule_id: id, name: "新规则", mode: "include", priority: index, conditions: { type: "keyword", any: [] }, sourceIds: [], requireInclude: [] });
    persist(); renderEditor(); renderStats();
  }
  function removeRule(index) {
    const channel = channelById(state.selectedId);
    if (!channel || !window.confirm("删除这条规则？")) return;
    channel.rules.splice(index, 1);
    persist(); renderEditor(); renderStats();
  }
  function addCondition(ruleIndex) {
    const channel = channelById(state.selectedId);
    const rule = channel && channel.rules[ruleIndex];
    if (!rule) return;
    const rows = conditionsToRows(rule.conditions);
    rows.push({ type: "keyword", any: [] });
    rule.conditions = rows;
    persist(); renderEditor(); renderStats();
  }
  function removeCondition(ruleIndex, condIndex) {
    const channel = channelById(state.selectedId);
    const rule = channel && channel.rules[ruleIndex];
    if (!rule) return;
    let rows = conditionsToRows(rule.conditions);
    if (rows.length <= 1) { toast("每条规则至少保留一个条件"); return; }
    rows.splice(condIndex, 1);
    rule.conditions = rows.length === 1 ? rows[0] : rows;
    persist(); renderEditor(); renderStats();
  }
  function deleteChannel() {
    const channel = channelById(state.selectedId);
    if (!channel || !window.confirm("删除频道 " + channel.channel_id + "？导出后才会影响数据库。")) return;
    state.channels = state.channels.filter(function (item) { return item.channel_id !== channel.channel_id; });
    state.selectedId = state.channels.length ? state.channels[0].channel_id : "";
    persist(); render();
    toast("已从草稿删除频道");
  }

  // --- evaluator (mirrors app/channels/engine.py closely) ---
  function escapeRegex(value) { return value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"); }
  function wordIn(text, term) {
    term = String(term || "").toLowerCase();
    if (!term) return false;
    if (/[㐀-鿿]/.test(term)) return text.indexOf(term) !== -1;
    return new RegExp("(^|[^a-z0-9])" + escapeRegex(term) + "([^a-z0-9]|$)", "i").test(text);
  }
  function signalContext(signal) {
    const source = signal.source || {};
    return {
      source_id: String(source.id || ""),
      tier: String(source.tier || "").toLowerCase(),
      content_type: signal.content_type || "",
      text: ((signal.title || "") + "\n" + (signal.summary || "")).toLowerCase(),
      title: (signal.title || "").toLowerCase(),
      topic_ids: new Set((signal.topics || []).map(function (item) { return String(item.id || ""); })),
      entity_ids: new Set((signal.entities || []).map(function (item) { return String(item.id || ""); })),
      entity_names: (signal.entities || []).map(function (item) { return String(item.name || ""); }),
      regions: new Set(signal.regions || [])
    };
  }
  function matchCondition(condition, ctx) {
    if (!condition || typeof condition !== "object") return { matched: false, hits: [] };
    const type = String(condition.type || "").toLowerCase();
    const terms = asArray(condition.any || []).map(function (term) { return String(term).toLowerCase(); }).filter(Boolean);
    if (!terms.length) return { matched: false, hits: [] };
    let hits = [];
    if (type === "keyword" || type === "keywordall") hits = terms.filter(function (term) { return wordIn(ctx.text, term); });
    else if (type === "keywordtitle") hits = terms.filter(function (term) { return wordIn(ctx.title, term); });
    else if (type === "topic") hits = terms.filter(function (term) { return ctx.topic_ids.has(term); });
    else if (type === "entity") {
      hits = terms.filter(function (term) {
        return ctx.entity_ids.has(term) || ctx.entity_names.indexOf(term) !== -1 || wordIn(ctx.text, term);
      });
    } else if (type === "region") hits = terms.filter(function (term) { return ctx.regions.has(term); });
    else if (type === "sourcetier") hits = terms.filter(function (term) { return term === ctx.tier; });
    else if (type === "sourceid") hits = terms.filter(function (term) { return term === ctx.source_id.toLowerCase(); });
    const matched = type === "keywordall" ? hits.length === terms.length : hits.length > 0;
    return { matched: matched, hits: hits.slice(0, 8) };
  }
  function conditionsMatch(conditions, ctx) {
    if (!conditions) return { matched: false, details: [] };
    if (Array.isArray(conditions)) {
      const details = [];
      for (const condition of conditions) {
        const result = matchCondition(condition, ctx);
        if (!result.matched) return { matched: false, details: [] };
        details.push({ type: condition.type, hits: result.hits });
      }
      return { matched: details.length > 0, details: details };
    }
    const result = matchCondition(conditions, ctx);
    return { matched: result.matched, details: result.matched ? [{ type: conditions.type, hits: result.hits }] : [] };
  }
  function matchSignal(channel, signal) {
    const ctx = signalContext(signal);
    const dedicated = new Set(channel.dedicated_sources.map(function (item) { return item.source_id; }));
    const isDedicated = dedicated.has(ctx.source_id);
    for (const rule of channel.rules) {
      if (rule.mode !== "exclude") continue;
      if (rule.requireInclude && rule.requireInclude.length) {
        const targets = rule.sourceIds && rule.sourceIds.length ? new Set(rule.sourceIds) : dedicated;
        if (targets.has(ctx.source_id)) {
          const passed = rule.requireInclude.some(function (condition) { return matchCondition(condition, ctx).matched; });
          if (!passed) return [];
        }
      }
      if (rule.conditions && conditionsMatch(rule.conditions, ctx).matched) return [];
    }
    if (channel.regions.length && !isDedicated) {
      if (!channel.regions.some(function (region) { return ctx.regions.has(region); })) return [];
    }
    const via = [];
    if (isDedicated) via.push({ kind: "dedicated", sourceId: ctx.source_id });
    for (const rule of channel.rules) {
      if (rule.mode === "exclude" || !rule.conditions) continue;
      const result = conditionsMatch(rule.conditions, ctx);
      if (result.matched) via.push({ kind: "rule", ruleId: rule.rule_id, ruleName: rule.name, details: result.details });
    }
    return via;
  }
  function viaHtml(via) {
    return '<ul class="cs-via">' + via.map(function (item) {
      if (item.kind === "dedicated") return '<li>专有源 · ' + esc(item.sourceId) + '</li>';
      const hits = (item.details || []).flatMap(function (detail) { return detail.hits || []; });
      return '<li>规则 · ' + esc(item.ruleName || item.ruleId) + ' · ' + esc(hits.join(", ") || "命中") + '</li>';
    }).join("") + '</ul>';
  }
  function testOne() {
    const channel = channelById(state.selectedId);
    const signal = state.signals.find(function (item) { return item.signal_id === state.signalId; });
    if (!channel || !signal) { toast("先选择频道和样例信号"); return; }
    const via = matchSignal(channel, signal);
    $("testResult").innerHTML = '<div><span class="cs-verdict ' + (via.length ? "yes" : "no") + '">' +
      (via.length ? "命中" : "不进入") + '</span></div>' +
      '<p class="cs-muted" style="margin:8px 0 0">' + esc(signal.title) + '</p>' +
      (via.length ? viaHtml(via) : '<p class="cs-muted" style="margin:8px 0 0">没有专有源或规则命中，或被 exclude / 地区闸门排除。</p>');
  }
  function testAll() {
    const channel = channelById(state.selectedId);
    if (!channel) { toast("先选择一个频道"); return; }
    const matched = state.signals.filter(function (signal) { return matchSignal(channel, signal).length > 0; });
    const ruleCounts = {};
    matched.forEach(function (signal) {
      matchSignal(channel, signal).forEach(function (item) {
        if (item.kind === "rule") ruleCounts[item.ruleName || item.ruleId] = (ruleCounts[item.ruleName || item.ruleId] || 0) + 1;
      });
    });
    $("testResult").innerHTML = '<div class="cs-summary-row"><span class="cs-pill">样例 ' + state.signals.length + '</span>' +
      '<span class="cs-pill">命中 ' + matched.length + '</span><span class="cs-pill">未命中 ' + (state.signals.length - matched.length) + '</span></div>' +
      (Object.keys(ruleCounts).length ? '<div class="cs-summary-row">' + Object.keys(ruleCounts).sort().map(function (name) {
        return '<span class="cs-pill">' + esc(name) + ' · ' + ruleCounts[name] + '</span>';
      }).join("") + '</div>' : '') +
      '<ul class="cs-match-list">' + (matched.slice(0, 20).map(function (signal) {
        return '<li>' + esc(signal.title) + '</li>';
      }).join("") || '<li>没有样例信号命中。</li>') + '</ul>';
  }

  function buildSeed() {
    return state.channels.map(function (channel) {
      return {
        channel_id: channel.channel_id,
        name: channel.name,
        description: channel.description,
        status: channel.status,
        regions: channel.regions,
        dedicated_sources: channel.dedicated_sources.filter(function (item) { return item.source_id; }),
        rules: channel.rules.map(function (rule) {
          const out = {
            rule_id: rule.rule_id,
            name: rule.name,
            mode: rule.mode,
            priority: Number(rule.priority || 1),
            conditions: rule.conditions
          };
          if (rule.sourceIds && rule.sourceIds.length) out.sourceIds = rule.sourceIds;
          if (rule.requireInclude && rule.requireInclude.length) out.requireInclude = rule.requireInclude;
          return out;
        })
      };
    });
  }
  function validateSeed(seed) {
    const errors = [];
    const ids = new Set();
    const ruleIds = new Set();
    seed.forEach(function (channel) {
      if (!/^[a-z0-9][a-z0-9._-]{0,119}$/.test(channel.channel_id)) errors.push("channel_id 非法：" + channel.channel_id);
      if (ids.has(channel.channel_id)) errors.push("channel_id 重复：" + channel.channel_id);
      ids.add(channel.channel_id);
      if (!channel.name) errors.push(channel.channel_id + " 缺少名称");
      channel.rules.forEach(function (rule) {
        if (ruleIds.has(rule.rule_id)) errors.push("rule_id 重复：" + rule.rule_id);
        ruleIds.add(rule.rule_id);
        if (!rule.name) errors.push(rule.rule_id + " 缺少名称");
        if (rule.mode !== "include" && rule.mode !== "exclude") errors.push(rule.rule_id + " mode 非法");
        if (!rule.conditions || (Array.isArray(rule.conditions) && rule.conditions.length === 0)) errors.push(rule.rule_id + " 没有条件");
      });
    });
    return errors;
  }
  function exportTarget() { return state.channelsFile || "seeds/channels.demo.json"; }
  function exportFilename() {
    const parts = exportTarget().split(/[\\/]/);
    return parts[parts.length - 1] || "channels.json";
  }
  function openExport() {
    const seed = buildSeed();
    const errors = validateSeed(seed);
    if (errors.length) { toast("导出前请修复：" + errors.slice(0, 2).join("；")); return; }
    $("exportJson").textContent = JSON.stringify(seed, null, 2);
    $("exportStats").innerHTML = '<span class="cs-pill">' + seed.length + ' 个频道</span><span class="cs-pill">' +
      seed.reduce(function (sum, channel) { return sum + channel.rules.length; }, 0) + ' 条规则</span>';
    $("exportTarget").innerHTML = "建议保存到 <code>" + esc(exportTarget()) + "</code>（即当前 CHANNELS_FILE）。";
    $("exportDialog").showModal();
  }
  function downloadText(filename, text) {
    const blob = new Blob([text], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url; anchor.download = filename;
    document.body.appendChild(anchor); anchor.click(); document.body.removeChild(anchor);
    window.setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }
  function saveFile() {
    const json = $("exportJson").textContent;
    if (!window.showSaveFilePicker) { downloadText(exportFilename(), json); toast("已改为下载"); return; }
    window.showSaveFilePicker({ suggestedName: exportFilename(), types: [{ description: "JSON", accept: { "application/json": [".json"] } }] })
      .then(function (handle) {
        return handle.createWritable().then(function (writable) {
          return writable.write(json).then(function () { return writable.close(); });
        }).then(function () { return handle.name; });
      }).then(function (name) { toast("已保存到 " + name); })
      .catch(function (error) {
        if (error && error.name === "AbortError") return;
        downloadText(exportFilename(), json); toast("无法直接写文件，已改为下载");
      });
  }
  function importFile(file) {
    const reader = new FileReader();
    reader.onload = function () {
      let parsed;
      try { parsed = JSON.parse(String(reader.result || "")); } catch (error) { toast("导入失败：不是有效 JSON"); return; }
      const rows = Array.isArray(parsed) ? parsed : parsed && Array.isArray(parsed.channels) ? parsed.channels : null;
      if (!rows) { toast("导入失败：需要频道数组或包含 channels 的对象"); return; }
      const next = rows.map(normalizeChannel);
      const errors = validateSeed(buildSeedFor(next));
      if (errors.length) { toast("导入失败：" + errors[0]); return; }
      if (!window.confirm("将用 " + next.length + " 个频道替换当前草稿，继续？")) return;
      state.channels = next;
      state.selectedId = next.length ? next[0].channel_id : "";
      persist(); render(); toast("已导入 " + next.length + " 个频道");
    };
    reader.readAsText(file);
  }
  function buildSeedFor(channels) {
    const saved = state.channels;
    state.channels = channels;
    const seed = buildSeed();
    state.channels = saved;
    return seed;
  }
  function resetWorkspace() {
    if (!window.confirm("放弃本地频道草稿，恢复为站点快照？")) return;
    state.channels = clone(state.base);
    state.selectedId = state.channels.length ? state.channels[0].channel_id : "";
    persist(); render(); toast("已恢复站点快照");
  }
  function copyText(text) {
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).then(function () { return true; }, function () { return false; });
    const node = document.createElement("textarea");
    node.value = text; node.style.position = "fixed"; node.style.opacity = "0";
    document.body.appendChild(node); node.select();
    let ok = false; try { ok = document.execCommand("copy"); } catch (error) { ok = false; }
    document.body.removeChild(node); return Promise.resolve(ok);
  }
  function bind() {
    $("addChannel").addEventListener("click", addChannel);
    $("exportBtn").addEventListener("click", openExport);
    $("resetBtn").addEventListener("click", resetWorkspace);
    $("importBtn").addEventListener("click", function () { $("importFile").click(); });
    $("importFile").addEventListener("change", function (event) {
      const file = event.target.files && event.target.files[0];
      if (file) importFile(file);
      event.target.value = "";
    });
    $("signalSelect").addEventListener("change", function (event) { state.signalId = event.target.value; });
    $("signalSearch").addEventListener("input", function (event) { state.signalQuery = event.target.value; renderSignalSelect(); });
    $("testOneBtn").addEventListener("click", testOne);
    $("testAllBtn").addEventListener("click", testAll);
    $("copyExportBtn").addEventListener("click", function () {
      copyText($("exportJson").textContent).then(function (ok) { toast(ok ? "已复制频道 JSON" : "复制失败"); });
    });
    $("downloadBtn").addEventListener("click", function () { downloadText(exportFilename(), $("exportJson").textContent); });
    $("saveFileBtn").addEventListener("click", saveFile);
    document.addEventListener("click", function (event) {
      const channelButton = event.target.closest("[data-channel]");
      if (channelButton) { selectChannel(channelButton.dataset.channel); return; }
      const action = event.target.closest("[data-action]");
      if (!action) return;
      const ruleCard = action.closest("[data-rule]");
      const ruleIndex = ruleCard ? Number(ruleCard.dataset.rule) : -1;
      if (action.dataset.action === "add-rule") addRule();
      else if (action.dataset.action === "remove-rule") removeRule(ruleIndex);
      else if (action.dataset.action === "add-condition") addCondition(ruleIndex);
      else if (action.dataset.action === "remove-condition") {
        const cond = action.closest("[data-cond]");
        removeCondition(ruleIndex, cond ? Number(cond.dataset.cond) : -1);
      } else if (action.dataset.action === "delete-channel") deleteChannel();
    });
    $("editor").addEventListener("input", function (event) {
      const field = event.target.closest("[data-field]");
      if (field) { updateChannelField(field.dataset.field, field.value); return; }
      const ruleCard = event.target.closest("[data-rule]");
      if (!ruleCard) return;
      const ruleIndex = Number(ruleCard.dataset.rule);
      const ruleField = event.target.closest("[data-rule-field]");
      if (ruleField) { updateRule(ruleIndex, ruleField.dataset.ruleField, ruleField.value); return; }
      const cond = event.target.closest("[data-cond]");
      const condField = event.target.closest("[data-cond-field]");
      if (cond && condField) updateCondition(ruleIndex, Number(cond.dataset.cond), condField.dataset.condField, event.target.value);
    });
    $("editor").addEventListener("change", function (event) {
      const field = event.target.closest("[data-field]");
      if (field) { updateChannelField(field.dataset.field, field.value); return; }
      const ruleCard = event.target.closest("[data-rule]");
      const ruleField = event.target.closest("[data-rule-field]");
      if (ruleCard && ruleField) updateRule(Number(ruleCard.dataset.rule), ruleField.dataset.ruleField, event.target.value);
      const cond = event.target.closest("[data-cond]");
      const condField = event.target.closest("[data-cond-field]");
      if (cond && condField) updateCondition(Number(ruleCard.dataset.rule), Number(cond.dataset.cond), condField.dataset.condField, event.target.value);
    });
    ["exportDialog"].forEach(function (id) {
      const dialog = $(id);
      dialog.addEventListener("click", function (event) { if (event.target === dialog) dialog.close(); });
    });
  }
  function init() {
    boot();
    bind();
    render();
    window.__CHANNEL_STUDIO_READY__ = true;
    window.ChannelStudio = { state: state, buildSeed: buildSeed, matchSignal: matchSignal };
  }
  init();
})();
