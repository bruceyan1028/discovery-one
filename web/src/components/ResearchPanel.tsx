import { useEffect, useRef, useState } from "react";
import { apiGet, needsToken, setAdminToken } from "../lib/api";
import {
  ask,
  emptyDraft,
  focusDraft,
  traceId,
  researchDuration,
  workflowPath,
  type Engine,
  type Exchange,
  type Prompt,
  type Source,
  type Step,
  type Thread,
  type Workflow,
} from "../lib/harness";
import s from "./ResearchPanel.module.css";

type Item = { signal_id: string; title: string };
const STORAGE = "discovery-one.harness.v1";
const prompts = ["对比 OpenAI 和 Anthropic 的智能体方案", "近期有哪些 AI 监管政策值得关注？"];

function loadThreads(): Thread[] {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE) ?? "[]");
    return Array.isArray(saved) ? saved.filter((t) => t?.turns?.length) : [];
  } catch {
    return [];
  }
}

function ResearchPath({ flow, live }: { flow?: Workflow; live?: boolean }) {
  const path = workflowPath(flow);
  if (!path || !flow) return null;
  return (
    <div className={s.flow} aria-live={live ? "polite" : undefined}>
      <strong>{path.engine}</strong>
      <ol aria-label="研究路径">
        {path.labels.map((label, i) => {
          const time = researchDuration(flow.elapsed_ms?.[flow.nodes[i]]);
          return (
            <li key={i} aria-current={live && i === path.labels.length - 1 ? "step" : undefined}>
              <span>{label}{time && <em>{time}</em>}</span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

function Steps({ steps }: { steps: Step[] }) {
  return (
    <ol className={s.steps}>
      {steps.map((step, i) => (
        <li key={i} data-status={step.status}>
          {step.label}
          {step.queries && " · " + step.queries.join(" / ")}
          {step.since && " 从 " + step.since}
          {step.until && " 至 " + step.until}
          {step.count !== undefined && " · " + step.count + " 条"}
          {step.depth && " · " + step.depth}
          {step.status === "error" && " · 失败"}
        </li>
      ))}
    </ol>
  );
}

function link(source?: Source) {
  return source && /^https?:\/\//i.test(source.url) ? source.url : undefined;
}

// Render only emphasis and server-resolved citations. Model text is never HTML.
function renderAnswer(text: string, sources: Source[] = []) {
  return text.split(/(\*\*[^\n]+?\*\*)/).map((part, i) => {
    const bold = i % 2 === 1;
    const content = (bold ? part.slice(2, -2) : part).split(/(\[\d+\])/).map((piece, j) => {
      const ref = sources.find((item) => "[" + item.id + "]" === piece);
      return link(ref) ? (
        <a key={j} href={link(ref)} target="_blank" rel="noreferrer" title={ref?.title}>
          {piece}
        </a>
      ) : (
        piece
      );
    });
    return bold ? <strong key={i}>{content}</strong> : content;
  });
}

function Result({ turn, onFocusSource }: { turn: Exchange; onFocusSource?: (id: number) => void }) {
  const report = turn.research;
  const trace = traceId(turn.trace_id);
  return (
    <article className={s.turn}>
      <p className={s.question}>{turn.question}</p>
      <ResearchPath flow={report?.workflow} />
      {report && (
        <details>
          <summary>
            研究过程 · 找到 {report.found} 条，核对 {report.sources.length} 条 ·{" "}
            {report.seconds === 0 && !report.workflow?.elapsed_ms
              ? "不足 0.1 秒"
              : researchDuration(report.seconds * 1000)}
          </summary>
          <Steps steps={report.steps} />
        </details>
      )}
      {turn.tools && turn.tools.length > 0 && <small>使用工具 · {turn.tools.join("、")}</small>}
      <div className={s.answer}>{renderAnswer(turn.answer, report?.sources)}</div>
      {report?.sources.map((item) => (
        <div className={s.source} key={item.id}>
          <a href={link(item)} target="_blank" rel="noreferrer">
            <b>[{item.id}]</b>
            <span>{item.title}</span>
          </a>
          <div className={s.meta}>
            <small>
              {item.source} · {item.date} · {item.depth}
              {!item.cited && " · 未引用"}
            </small>
            {onFocusSource && (
              <button aria-label={"只问这条资料 [" + item.id + "]"} onClick={() => onFocusSource(item.id)}>
                只问这条
              </button>
            )}
          </div>
        </div>
      ))}
      {trace && (
        <details className={s.trace}>
          <summary>LangSmith 追踪 ID</summary>
          <code>{trace}</code>
        </details>
      )}
    </article>
  );
}

export function ResearchPanel({ current }: { current?: Item }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const active = useRef<AbortController | null>(null);
  const [available, setAvailable] = useState(false);
  const [threads, setThreads] = useState(loadThreads);
  const [id, setId] = useState(threads[0]?.id ?? "");
  const turns = threads.find((t) => t.id === id)?.turns ?? [];
  const [mode, setMode] = useState<Prompt["mode"]>(turns.at(-1)?.mode ?? "research");
  const [engine, setEngine] = useState<Engine>(turns.at(-1)?.research?.workflow?.engine ?? "langgraph");
  const [flow, setFlow] = useState<Workflow>();
  const [text, setText] = useState("");
  const [quote, setQuote] = useState("");
  const [mentions, setMentions] = useState<Item[]>([]);
  const [items, setItems] = useState<Item[]>([]);
  const [busy, setBusy] = useState(false);
  const [partial, setPartial] = useState("");
  const [steps, setSteps] = useState<Step[]>([]);
  const [notice, setNotice] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const keyword = text.match(/(?:^|[^a-zA-Z0-9._+-])@([^@\s]*)$/)?.[1];

  useEffect(() => {
    void apiGet<{ harness_enabled: boolean }>("/api/health")
      .then((health) => setAvailable(Boolean(health?.harness_enabled)))
      .catch(() => {});
    return () => active.current?.abort();
  }, []);

  useEffect(() => {
    if (keyword === undefined || busy) return;
    let alive = true;
    const timer = setTimeout(() => {
      void apiGet<{ signals: Item[] }>("/api/signals?compact=true&limit=6&q=" + encodeURIComponent(keyword))
        .then((data) => {
          if (alive) setItems(data.signals);
        })
        .catch(() => {
          if (alive) setItems([]);
        });
    }, 180);
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [keyword, busy]);

  useEffect(() => {
    if (scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
  }, [partial, steps, flow, id, busy]);

  function persist(next: Thread[]) {
    setThreads(next);
    try {
      localStorage.setItem(STORAGE, JSON.stringify(next));
    } catch {
      setNotice("浏览器未能保存本次变更");
    }
  }

  function select(next: string) {
    setId(next);
    const last = threads.find((t) => t.id === next)?.turns.at(-1);
    setMode(last?.mode ?? "research");
    setEngine(last?.research?.workflow?.engine ?? "langgraph");
    setQuote("");
    setText("");
    setMentions([]);
    setNotice("");
    input.current?.focus();
  }

  function focusSource(number: number) {
    setText((draft) => focusDraft(draft, number));
    setMode("research");
    setNotice("");
    input.current?.focus();
  }

  async function send() {
    if (active.current || emptyDraft(text)) return;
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
    setPartial("");
    setFlow(undefined);
    setSteps([]);
    setNotice("");
    setBusy(true);
    try {
      const result = await ask(prompt, turns, controller.signal, (event) => {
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
      }, engine);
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
      input.current?.focus();
    }
  }

  if (!available) return null;
  const candidates = [...(current && !keyword ? [current] : []), ...items].filter(
    (item, i, all) =>
      all.findIndex((a) => a.signal_id === item.signal_id) === i &&
      !mentions.some((m) => m.signal_id === item.signal_id),
  );
  return (
    <>
      <button
        className={s.trigger}
        onMouseDown={(e) => e.preventDefault()}
        onClick={() => {
          const selected = window.getSelection()?.toString().trim();
          if (selected && !busy) setQuote(selected.slice(0, 4000));
          dialog.current?.showModal();
          input.current?.focus();
          if (scroll.current) scroll.current.scrollTop = scroll.current.scrollHeight;
        }}
      >
        <span aria-hidden>✦</span> AI 对话
      </button>
      <dialog ref={dialog} className={s.panel} aria-label="AI 对话" onClose={() => active.current?.abort()}>
        <div className={s.layout}>
          <header>
            <strong>AI 对话</strong>
            <select
              aria-label="本机历史会话"
              value={id}
              disabled={busy}
              onChange={(e) => select(e.target.value)}
            >
              <option value="">新对话</option>
              {threads.map((t) => (
                <option key={t.id} value={t.id}>
                  {t.turns[0].question.slice(0, 30)}
                </option>
              ))}
            </select>
            {id && (
              <button
                disabled={busy}
                onClick={() => {
                  if (confirm("删除此浏览器中的这段对话？")) {
                    select("");
                    persist(threads.filter((t) => t.id !== id));
                  }
                }}
              >
                删除
              </button>
            )}
            <button disabled={busy} onClick={() => select("")}>
              ＋ 新建
            </button>
            <button aria-label="关闭对话" className={s.close} onClick={() => dialog.current?.close()}>
              ×
            </button>
          </header>
          <div className={s.content} ref={scroll}>
            {!turns.length && !busy && (
              <div className={s.empty}>
                <span aria-hidden>✦</span>
                <h2>想了解什么？</h2>
                <p>从站内资料中查找证据，点击编号回看原文。</p>
                {prompts.map((p) => (
                  <button
                    key={p}
                    onClick={() => {
                      setText(p);
                      input.current?.focus();
                    }}
                  >
                    {p} ↗
                  </button>
                ))}
              </div>
            )}
            {turns.map((turn, i) => (
              <Result
                key={i}
                turn={turn}
                onFocusSource={!busy && i === turns.length - 1 ? focusSource : undefined}
              />
            ))}
            {busy && (
              <article className={s.turn}>
                <p className={s.question}>{text}</p>
                <ResearchPath flow={flow} live />
                <Steps steps={steps} />
                <div className={s.answer}>{partial || (!flow && !steps.length && "正在思考…")}</div>
              </article>
            )}
          </div>
          <footer>
            {notice && <p role="status">{notice}</p>}
            {token !== null && (
              <div className={s.row}>
                <input
                  type="password"
                  placeholder="管理令牌"
                  value={token}
                  onChange={(e) => setToken(e.target.value)}
                />
                <button
                  disabled={!token.trim()}
                  onClick={() => {
                    setAdminToken(token);
                    setToken(null);
                    setNotice("");
                  }}
                >
                  保存到本机
                </button>
              </div>
            )}
            {quote && (
              <button className={s.chip} disabled={busy} onClick={() => setQuote("")}>
                × 引文 · {quote.slice(0, 44)}
              </button>
            )}
            {mentions.map((item) => (
              <button
                key={item.signal_id}
                disabled={busy}
                className={s.chip}
                onClick={() => setMentions(mentions.filter((m) => m !== item))}
              >
                × {item.title}
              </button>
            ))}
            {keyword !== undefined && !busy && (
              <div className={s.picker}>
                {mentions.length >= 3
                  ? "最多指定三条资料"
                  : !candidates.length
                    ? "暂无匹配资料"
                    : candidates.map((item) => (
                        <button
                          key={item.signal_id}
                          onClick={() => {
                            setMentions([...mentions, { signal_id: item.signal_id, title: item.title }]);
                            setText(text.slice(0, text.lastIndexOf("@")));
                            input.current?.focus();
                          }}
                        >
                          {item.title}
                        </button>
                      ))}
              </div>
            )}
            <div className={s.compose}>
              <textarea
                ref={input}
                aria-label="问题"
                value={text}
                maxLength={4000}
                readOnly={busy}
                rows={3}
                placeholder={turns.length ? "继续追问，或用 @ 指定资料" : "输入问题，或用 @ 指定资料"}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                    e.preventDefault();
                    void send();
                  }
                }}
              />
              <div className={s.row}>
                <button disabled={busy} aria-pressed={mode === "chat"} onClick={() => setMode("chat")}>
                  普通问答
                </button>
                <button
                  disabled={busy}
                  aria-pressed={mode === "research"}
                  onClick={() => setMode("research")}
                >
                  深度研究
                </button>
                {mode === "research" && (
                  <select
                    aria-label="研究引擎"
                    title="研究引擎"
                    className={s.engine}
                    disabled={busy}
                    value={engine}
                    onChange={(event) => setEngine(event.target.value === "native" ? "native" : "langgraph")}
                  >
                    <option value="langgraph">LangGraph</option>
                    <option value="native">自研</option>
                  </select>
                )}
                <button
                  disabled={busy || mentions.length >= 3}
                  aria-label="指定资料"
                  onClick={() => {
                    setText(text.trimEnd() + " @");
                    input.current?.focus();
                  }}
                >
                  @
                </button>
                {busy ? (
                  <button className={s.send} onClick={() => active.current?.abort()}>
                    停止
                  </button>
                ) : (
                  <button className={s.send} disabled={emptyDraft(text)} onClick={() => void send()}>
                    发送 ↑
                  </button>
                )}
              </div>
            </div>
            <small>会话保存在此浏览器 · 提问及相关资料将发送给已配置的模型</small>
          </footer>
        </div>
      </dialog>
    </>
  );
}
