import { useEffect, useMemo, useRef, useState } from "react";
import type { Article } from "../articles";
import { apiGet, needsToken, setAdminToken } from "../lib/api";
import { isGitHubPages } from "../lib/hosting";
import {
  ask,
  emptyDraft,
  focusDraft,
  type Engine,
  type Exchange,
  type Prompt,
  type Step,
  type Thread,
  type Workflow,
} from "../lib/harness";
import { localMentions, localResearch } from "../lib/localResearch";
import type { ResearchView } from "../lib/researchView";
import { Icon } from "./Icon";
import { Glyph } from "./ResearchIcons";
import list from "./ArticleList.module.css";
import frame from "./DiscoveryOneApp.module.css";
import { AnswerBody, ResearchPath, Result, Steps } from "./ResearchResult";
import s from "./ResearchPanel.module.css";

type Item = { signal_id: string; title: string };
type Props = {
  view: ResearchView;
  navigate: (next: ResearchView) => void;
  articles: readonly Article[];
  demo: boolean;
  current?: Item;
};

// A local search must never become part of model history after the API comes online.
const storageKey = (online: boolean) =>
  online ? "discovery-one.harness.v1" : "discovery-one.local-search.v1";
const historyDrawer = "(max-width: 1080px)";
const prompts = [
  ["chip", "端侧 AI 推理成本下降，哪些应用最先受益？"],
  ["compare", "对比模型量化和蒸馏，各自有哪些取舍？"],
  ["shield", "AI Agent 调用工具时，如何控制权限？"],
] as const;

const readingPrompts = [
  ["book", "概括这篇文章的核心观点"],
  ["search", "哪些说法有数据支持？"],
  ["compare", "和其他来源的结论有什么不同？"],
] as const;
const quotePrompts = [
  ["quote", "用通俗的话解释这段引文"],
  ["search", "这段话有哪些值得核实的地方？"],
  ["compare", "找出支持或质疑这一观点的资料"],
] as const;
const snapshotPrompts = [
  ["source", "查看当前文章的摘要和来源"],
  ["search", "查找与当前标题相关的资料"],
] as const;

function loadThreads(online: boolean): Thread[] {
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey(online)) ?? "[]");
    return Array.isArray(saved)
      ? saved.filter(
          (t) =>
            Array.isArray(t?.turns) &&
            t.turns.length &&
            t.turns.every(
              (turn: Exchange) => typeof turn?.question === "string" && typeof turn?.answer === "string",
            ),
        )
      : [];
  } catch {
    return [];
  }
}

export function ResearchPanel({ current, articles, view, navigate, demo }: Props) {
  const input = useRef<HTMLTextAreaElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const active = useRef<AbortController | null>(null);
  const panel = useRef<HTMLElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const following = useRef(true);
  const [available, setAvailable] = useState<boolean | null>(isGitHubPages() ? false : null);
  const [threads, setThreads] = useState<Thread[]>(() => (isGitHubPages() ? loadThreads(false) : []));
  const [id, setId] = useState("");
  const [collapsed, setCollapsed] = useState(false);
  const [drawerView, setDrawerView] = useState<ResearchView>();
  const drawer = drawerView === view;
  if (drawerView && !drawer) setDrawerView(undefined);
  const [filter, setFilter] = useState("");
  const [selection, setSelection] = useState("");
  const [cursor, setCursor] = useState(0);
  const [narrow, setNarrow] = useState(() => matchMedia(historyDrawer).matches);
  const docked = view === "copilot";
  const overlay = docked || narrow;
  const showHistory = overlay ? drawer : !collapsed;
  const turns = threads.find((t) => t.id === id)?.turns ?? [];
  const [mode, setMode] = useState<Prompt["mode"]>(turns.at(-1)?.mode ?? "research");
  const [engine, setEngine] = useState<Engine>(turns.at(-1)?.research?.workflow?.engine ?? "langgraph");
  const [flow, setFlow] = useState<Workflow>();
  const [text, setText] = useState("");
  const [quote, setQuote] = useState("");
  const [mentions, setMentions] = useState<Item[]>([]);
  const [matches, setMatches] = useState<{ keyword: string; items: Item[] }>();
  const [busy, setBusy] = useState(false);
  const [partial, setPartial] = useState("");
  const [steps, setSteps] = useState<Step[]>([]);
  const [notice, setNotice] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const keyword = text.match(/(?:^|[^a-zA-Z0-9._+-])@([^@\s]*)$/)?.[1];

  useEffect(() => {
    if (isGitHubPages()) return;
    let alive = true;
    function start(online: boolean) {
      if (!alive) return;
      setAvailable(online);
      setThreads(loadThreads(online));
    }
    void apiGet<{ harness_enabled: boolean; llm_enabled?: boolean }>("/api/health")
      .then((health) => start(Boolean(health?.harness_enabled && health.llm_enabled !== false)))
      .catch(() => start(false));
    return () => {
      alive = false;
      active.current?.abort();
    };
  }, []);

  const items = useMemo(() => {
    if (keyword === undefined || busy || available === null) return [];
    if (!available) return localMentions(articles, keyword);
    return matches?.keyword === keyword ? matches.items : [];
  }, [available, keyword, busy, matches, articles]);

  useEffect(() => {
    if (!available || keyword === undefined || busy) return;
    let alive = true;
    const timer = setTimeout(() => {
      void apiGet<{ signals: Item[] }>("/api/signals?compact=true&limit=6&q=" + encodeURIComponent(keyword))
        .then((data) => {
          if (alive) setMatches({ keyword, items: data.signals });
        })
        .catch(() => {
          if (alive) setMatches(undefined);
        });
    }, 180);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [keyword, busy, available]);

  useEffect(() => {
    const box = scroll.current;
    if (!box || !following.current) return;
    // Position the new question at the top when a complete answer arrives.
    if (busy) box.scrollTop = box.scrollHeight;
    else box.lastElementChild?.scrollIntoView({ block: "start" });
  }, [partial, steps, flow, id, busy, view, threads]);

  useEffect(() => {
    const media = matchMedia(historyDrawer);
    const changed = () => {
      setNarrow(media.matches);
      setDrawerView(undefined);
    };
    media.addEventListener("change", changed);
    return () => media.removeEventListener("change", changed);
  }, []);
  useEffect(() => {
    if (view !== "page") return;
    const prev = document.title;
    document.title = "AI 对话 · Discovery One";
    return () => {
      document.title = prev;
    };
  }, [view]);
  useEffect(() => {
    following.current = true;
    if (view !== "closed" && !narrow) input.current?.focus({ preventScroll: true });
  }, [view, narrow]);
  useEffect(() => {
    if (view === "page") return;
    const update = () => {
      const range = window.getSelection();
      if (!range || range.isCollapsed || panel.current?.contains(range.anchorNode)) setSelection("");
      else setSelection(range.toString().trim().slice(0, 4000));
    };
    document.addEventListener("selectionchange", update);
    update();
    return () => document.removeEventListener("selectionchange", update);
  }, [view]);
  useEffect(() => {
    if (view === "closed") return;
    function handleKeys(e: KeyboardEvent) {
      if (e.defaultPrevented || e.isComposing) return;
      if (docked && e.target !== document.body && !panel.current?.contains(e.target as Node)) return;
      if (e.key === "Escape") {
        if (drawer) setDrawerView(undefined);
        else {
          navigate("closed");
          requestAnimationFrame(() => trigger.current?.focus());
        }
      } else if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        if (overlay) setDrawerView(view);
        else setCollapsed(false);
        requestAnimationFrame(() => search.current?.focus());
      }
    }
    window.addEventListener("keydown", handleKeys);
    return () => window.removeEventListener("keydown", handleKeys);
  }, [drawer, docked, navigate, overlay, view]);

  function persist(next: Thread[]) {
    setThreads(next);
    try {
      localStorage.setItem(storageKey(!!available), JSON.stringify(next));
    } catch {
      setNotice("浏览器未能保存本次变更");
    }
  }

  function select(next: string) {
    if (busy) return;
    following.current = true;
    setDrawerView(undefined);
    setFilter("");
    setId(next);
    const last = threads.find((t) => t.id === next)?.turns.at(-1);
    setMode(last?.mode ?? "research");
    setEngine(last?.research?.workflow?.engine ?? "langgraph");
    setQuote("");
    setText("");
    setMentions([]);
    setNotice("");
    requestAnimationFrame(() => input.current?.focus());
  }

  function edit(t: Exchange) {
    setText(t.question);
    setMode(t.mode);
    setQuote(t.quote);
    setEngine(t.research?.workflow?.engine ?? "langgraph");
    setMentions(
      (t.mentions ?? []).map((signal_id) => ({
        signal_id,
        title:
          articles.find((a) => a.id === signal_id)?.title ??
          t.research?.sources.find((a) => a.recordId === signal_id)?.title ??
          signal_id,
      })),
    );
    setNotice("");
    input.current?.focus();
  }

  function add(item: Item) {
    if (mentions.length >= 3 || busy) return;
    setCursor(0);
    setMentions([...mentions, { signal_id: item.signal_id, title: item.title }]);
    if (keyword !== undefined) setText(text.slice(0, text.lastIndexOf("@")));
    setNotice("");
    input.current?.focus();
  }

  function focusSource(number: number) {
    setText((draft) => focusDraft(draft, number));
    setQuote("");
    setMentions([]);
    setMode("research");
    setNotice("");
    input.current?.focus();
  }

  async function send() {
    if (available === null || active.current || emptyDraft(text)) return;
    if (keyword !== undefined) {
      setNotice("请先选择资料，或删除末尾的 @");
      return;
    }
    if (text.length > 4000) {
      setNotice("问题不能超过 4000 字");
      return;
    }
    const prompt = { mode, question: text.trim(), quote, mentions: mentions.map((item) => item.signal_id) };
    const controller = new AbortController();
    active.current = controller;
    following.current = true;
    setPartial("");
    setFlow(undefined);
    setSteps([]);
    setNotice("");
    setBusy(true);
    try {
      const result = available
        ? await ask(
            prompt,
            turns,
            controller.signal,
            (event) => {
              if (event.type === "workflow") setFlow(event);
              if (event.type === "step")
                setSteps((old) => {
                  const next = [...old];
                  next[event.index] = event;
                  return next;
                });
              if (event.type === "delta") setPartial((old) => old + event.text);
              if (event.type === "notice") setNotice(event.text);
              if (event.type === "tool") {
                setPartial("");
                setSteps((old) => [...old, { label: event.name, status: "running" }]);
              }
              if (event.type === "tool_result")
                setSteps((old) => [
                  ...old.slice(0, -1),
                  { label: event.name, status: event.ok ? "done" : "error" },
                ]);
            },
            engine,
          )
        : localResearch(articles, prompt, turns);
      if (controller.signal.aborted) return;
      const next = {
        id: id || (crypto.randomUUID?.() ?? crypto.getRandomValues(new Uint32Array(4)).join("-")),
        turns: [...turns, { ...prompt, ...result }].slice(-30),
      };
      persist([next, ...threads.filter((t) => t.id !== next.id)].slice(0, 20));
      setId(next.id);
      setText("");
      setQuote("");
      setMentions([]);
    } catch (err) {
      if (needsToken(err)) {
        setToken("");
        setNotice("请输入管理令牌后重新发送");
      } else
        setNotice(
          controller.signal.aborted ? "已停止，本轮未保存" : err instanceof Error ? err.message : "请求失败",
        );
    } finally {
      active.current = null;
      setBusy(false);
      if (panel.current?.contains(document.activeElement))
        requestAnimationFrame(() => input.current?.focus());
    }
  }

  const candidates = [...(current && !keyword ? [current] : []), ...items].filter(
    (item, i, all) =>
      all.findIndex((a) => a.signal_id === item.signal_id) === i &&
      !mentions.some((m) => m.signal_id === item.signal_id),
  );

  if (view === "closed")
    return (
      <button
        ref={trigger}
        className={s.trigger}
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => {
          const selected = window.getSelection()?.toString().trim() || selection;
          if (selected && !busy) setQuote(selected.slice(0, 4000));
          navigate("copilot");
        }}
      >
        <Icon glyph="ai" width={20} height={20} color="currentColor" aria-hidden />
        Copilot
      </button>
    );

  const filtered = threads.filter(
    (t) =>
      !filter.trim() ||
      t.turns.some((turn) =>
        [turn.question, turn.answer].some((value) =>
          value.toLowerCase().includes(filter.trim().toLowerCase()),
        ),
      ),
  );
  const empty = !turns.length && !busy;
  const choosing = keyword !== undefined && !busy;
  const canAdd =
    !!current && !mentions.some((item) => item.signal_id === current.signal_id) && mentions.length < 3;
  // An explicit attachment keeps its suggestions when the panel moves or
  // the reader opens another story. Only an empty draft follows the reader.
  const reading = mentions.length === 1 ? mentions[0] : docked && !mentions.length ? current : undefined;
  const suggestions = quote
    ? available ? quotePrompts : ([["search", "查找包含这段文字的资料"]] as const)
    : reading ? available ? readingPrompts : snapshotPrompts : prompts;
  const heading = quote
    ? available ? "想了解这段话的什么？" : "查找这段文字"
    : reading ? "一起读这篇文章" : docked ? "有什么可以帮你？" : "今天想研究什么？";

  function choosePrompt(question: string) {
    if (reading && !quote && !available && question === snapshotPrompts[1][1]) {
      setMentions([]);
      setText(reading.title.slice(0, 160));
    } else {
      if (reading && empty && !quote && !mentions.length) add(reading);
      setText(question);
    }
    setNotice("");
    input.current?.focus();
  }

  const composer = (
    <div className={s.composer}>
      {notice && (
        <p className={s.notice} role="status">
          {notice}
        </p>
      )}
      {token !== null && (
        <div className={s.token}>
          <input
            type="password"
            aria-label="管理令牌"
            placeholder="管理令牌"
            value={token}
            onChange={(e) => setToken(e.target.value)}
          />
          <button
            disabled={!token.trim()}
            onClick={() => {
              try {
                setAdminToken(token);
                setToken(null);
                setNotice("");
              } catch {
                setNotice("浏览器未能保存管理令牌");
              }
            }}
          >
            保存到本机
          </button>
        </div>
      )}
      {docked && !busy && (canAdd || (selection && quote !== selection)) && (
        <div className={s.context}>
          {canAdd && (
            <button onClick={() => add(current)} title={current.title}>
              <Glyph name="add" size={15} />
              <span>当前资料 · {current.title}</span>
            </button>
          )}
          {!!selection && quote !== selection && (
            <button
              onMouseDown={(e) => e.preventDefault()}
              onClick={() => {
                setQuote(selection);
                input.current?.focus();
              }}
            >
              <Glyph name="quote" size={15} />
              引用划选
            </button>
          )}
        </div>
      )}
      <div className={s.compose}>
        {(quote || mentions.length > 0) && (
          <div className={s.chips}>
            {quote && (
              <button disabled={busy} title={quote} aria-label="移除划选文字" onClick={() => setQuote("")}>
                <Glyph name="quote" size={15} />
                <span>{quote.slice(0, 70)}</span>
                <Glyph name="close" size={14} />
              </button>
            )}
            {mentions.map((item) => (
              <button
                disabled={busy}
                key={item.signal_id}
                title={item.title}
                aria-label={"移除资料 " + item.title}
                onClick={() => setMentions(mentions.filter((m) => m !== item))}
              >
                <Glyph name="source" size={14} />
                <span>{item.title}</span>
                <Glyph name="close" size={14} />
              </button>
            ))}
          </div>
        )}
        <textarea
          ref={input}
          aria-label="问题"
          value={busy ? "" : text}
          maxLength={4000}
          readOnly={busy}
          rows={empty && !docked ? 3 : 2}
          placeholder={
            busy ? "回答生成中…" : empty ? "输入问题，或用 @ 指定资料" : "继续追问，或用 @ 指定资料"
          }
          onChange={(e) => {
            setCursor(0);
            setText(e.target.value);
          }}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing || busy) return;
            if (choosing) {
              if (e.key === "Escape") {
                e.preventDefault();
                setText(text.slice(0, text.lastIndexOf("@")));
                return;
              }
              if (candidates.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
                e.preventDefault();
                const next =
                  (cursor + (e.key === "ArrowDown" ? 1 : -1) + candidates.length) % candidates.length;
                setCursor(next);
                document.getElementById("research-choice-" + next)?.scrollIntoView({ block: "nearest" });
                return;
              }
            }
            if (e.key === "Enter" && !e.shiftKey) {
              e.preventDefault();
              if (choosing && candidates[cursor] && mentions.length < 3) add(candidates[cursor]);
              else void send();
            }
          }}
        />
        <div className={s.toolbar}>
          {available === null ? (
            <span className={s.local}>连接中…</span>
          ) : available ? (
            <>
              <div className={s.modes} role="group" aria-label="对话模式">
                <button
                  disabled={busy}
                  className={s.mode}
                  aria-pressed={mode === "research"}
                  onClick={() => setMode("research")}
                >
                  <Glyph name="research" size={16} />
                  深度研究
                </button>
                <button
                  disabled={busy}
                  className={s.mode}
                  aria-pressed={mode === "chat"}
                  onClick={() => setMode("chat")}
                >
                  <Glyph name="chat" size={16} />
                  普通问答
                </button>
              </div>
              {mode === "research" && (
                <label className={s.engine}>
                  {engine === "langgraph" ? "LangGraph" : "自研"}
                  <Glyph name="down" size={13} />
                  <select
                    aria-label="研究引擎"
                    title="研究引擎"
                    disabled={busy}
                    value={engine}
                    onChange={(event) => setEngine(event.target.value === "native" ? "native" : "langgraph")}
                  >
                    <option value="langgraph">LangGraph</option>
                    <option value="native">自研</option>
                  </select>
                </label>
              )}
            </>
          ) : (
            <>
              <span className={s.local}>
                <Glyph name="search" size={16} />
                本地检索
              </span>
              <span className={s.info}>{demo ? "示例索引" : "快照索引"} · 未调用模型</span>
            </>
          )}
          <button
            className={s.mention}
            disabled={busy || mentions.length >= 3}
            title="指定资料"
            aria-label="指定资料"
            aria-expanded={choosing}
            onClick={() => {
              setText(
                choosing
                  ? text.slice(0, text.lastIndexOf("@"))
                  : text.trimEnd() + (text.trim() ? " " : "") + "@",
              );
              input.current?.focus();
            }}
          >
            <Glyph name="at" size={19} />
          </button>
          {busy ? (
            <button className={s.send} aria-label="停止" title="停止" onClick={() => active.current?.abort()}>
              <Glyph name="stop" />
            </button>
          ) : (
            <button
              className={s.send}
              aria-label="发送"
              title="发送 (Enter)"
              disabled={available === null || emptyDraft(text) || choosing}
              onClick={() => void send()}
            >
              <Glyph name="send" size={21} />
            </button>
          )}
        </div>
      </div>
      {choosing && (
        <div className={s.picker} role="group" aria-label="选择资料">
          {mentions.length >= 3
            ? "最多指定三条资料"
            : !candidates.length
              ? "暂无匹配资料"
              : candidates.map((item, i) => (
                  <button
                    key={item.signal_id}
                    id={"research-choice-" + i}
                    data-focused={cursor === i || undefined}
                    onClick={() => add(item)}
                  >
                    <Glyph name="source" size={16} />
                    <span>{item.title}</span>
                  </button>
                ))}
        </div>
      )}
      {available && (
        <small className={s.disclosure}>对话保存在此浏览器 · 提问及相关资料将发送给已配置的模型</small>
      )}
    </div>
  );

  return (
    <section
      ref={panel}
      className={s.shell}
      data-dock={docked || undefined}
      aria-label={docked ? "Copilot" : "AI 对话"}
    >
      {showHistory && (
        <>
          {overlay && (
            <button aria-label="收起对话历史" className={s.scrim} onClick={() => setDrawerView(undefined)} />
          )}
          <aside className={`${list.col} ${s.sidebar}`} aria-label="对话历史">
            <div className={list.head}>
              <div className={list.titleRow}>
                <h2>对话历史</h2>
                <span className={list.total}>{threads.length}</span>
              </div>
              <button
                className={list.act}
                title="收起对话历史栏"
                aria-label="收起对话历史栏"
                onClick={() => (overlay ? setDrawerView(undefined) : setCollapsed(true))}
              >
                <Glyph name="sidebar" />
              </button>
            </div>
            <button className={s.new} disabled={busy} onClick={() => select("")}>
              <Glyph name="add" size={19} />
              新对话
            </button>
            <label className={s.search}>
              <Glyph name="search" size={17} />
              <input
                ref={search}
                type="search"
                placeholder="搜索历史"
                aria-label="搜索历史"
                value={filter}
                onChange={(e) => setFilter(e.target.value)}
              />
              {!filter && <kbd>{/Mac|iPhone|iPad/.test(navigator.platform) ? "⌘ K" : "Ctrl K"}</kbd>}
            </label>
            <h3>最近对话</h3>
            <div className={s.recent}>
              {!filtered.length && <p>{filter ? "没有匹配的对话" : "暂无对话"}</p>}
              {filtered.map((thread) => (
                <div key={thread.id} data-active={thread.id === id || undefined}>
                  <button
                    title={thread.turns[0].question}
                    disabled={busy}
                    aria-current={id === thread.id ? "page" : undefined}
                    onClick={() => select(thread.id)}
                  >
                    {thread.turns[0].question}
                  </button>
                  <button
                    title="删除对话"
                    aria-label={"删除对话 " + thread.turns[0].question}
                    disabled={busy}
                    onClick={() => {
                      if (!confirm("删除此浏览器中的这段对话？")) return;
                      if (thread.id === id) select("");
                      persist(threads.filter((t) => t.id !== thread.id));
                    }}
                  >
                    <Glyph name="trash" size={15} />
                  </button>
                </div>
              ))}
            </div>
            <button className={s.back} onClick={() => navigate("closed")}>
              <Glyph name="back" />
              返回工作台
            </button>
          </aside>
        </>
      )}
      <div className={`${frame.emptyReader} ${s.main}`} inert={overlay && drawer}>
        <header className={s.header}>
          {!docked && (
            <button
              className={s.menu}
              aria-label="打开导航菜单"
              title="打开导航菜单"
              onClick={() => window.dispatchEvent(new Event("discovery-one-expand"))}
            >
              <Glyph name="menu" />
            </button>
          )}
          {!showHistory && (
            <button
              title="对话历史"
              aria-label="对话历史"
              onClick={() => {
                if (overlay) {
                  setDrawerView(view);
                  requestAnimationFrame(() => search.current?.focus());
                } else setCollapsed(false);
              }}
            >
              <Glyph name="history" size={19} />
            </button>
          )}
          {docked && <Icon glyph="ai" width={21} height={21} color="var(--accent)" aria-hidden />}
          <strong>{docked ? "Copilot" : "AI 对话"}</strong>
          {(docked || !showHistory) && (
            <button title="新对话" aria-label="新对话" disabled={busy} onClick={() => select("")}>
              <Glyph name="add" size={20} />
            </button>
          )}
          {docked ? (
            <>
              <button title="全屏 AI 对话" aria-label="全屏 AI 对话" onClick={() => navigate("page")}>
                <Glyph name="expand" />
              </button>
              <button title="关闭 Copilot" aria-label="关闭 Copilot" onClick={() => navigate("closed")}>
                <Glyph name="close" size={20} />
              </button>
            </>
          ) : (
            <button className={s.dock} title="停靠到工作台" onClick={() => navigate("copilot")}>
              <Glyph name="dock" size={17} />
              Copilot
            </button>
          )}
        </header>
        {empty ? (
          <div className={s.stage}>
            <div className={s.intro}>
              <div className={s.hero}>
                {!docked && <Icon glyph="ai" width={46} height={46} strokeWidth={1.25} color="var(--accent)" aria-hidden />}
                <h1>{heading}</h1>
              </div>
              {!docked && composer}
              {!choosing && (
                <div className={s.prompts}>
                  <h3>建议问题</h3>
                  {suggestions.map(([icon, question]) => (
                    <button key={question} onClick={() => choosePrompt(question)}>
                      <Glyph name={icon} size={17} />
                      <span>{question}</span>
                      <Glyph name="arrow" size={16} />
                    </button>
                  ))}
                </div>
              )}
            </div>
          </div>
        ) : (
          <>
            <div
              className={s.conversation}
              ref={scroll}
              onScroll={(e) => {
                const box = e.currentTarget;
                following.current = box.scrollHeight - box.clientHeight - box.scrollTop < 75;
              }}
            >
              {turns.map((turn, i) => (
                <Result
                  key={id + "-" + i}
                  turn={turn}
                  local={!available}
                  onEdit={!busy ? edit : undefined}
                  onFollowUp={available && !busy && i === turns.length - 1 ? choosePrompt : undefined}
                  onFocusSource={!busy && i === turns.length - 1 ? focusSource : undefined}
                />
              ))}
              {busy && (
                <article className={s.turn} aria-busy>
                  <h2 className={s.question}>{text}</h2>
                  <ResearchPath flow={flow} live />
                  <Steps steps={steps} />
                  <AnswerBody text={partial || (!flow && !steps.length ? "正在思考…" : "")} />
                </article>
              )}
            </div>
          </>
        )}
        {(!empty || docked) && <footer className={s.footer}>{composer}</footer>}
      </div>
    </section>
  );
}
