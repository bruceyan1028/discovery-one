import { chat, model, modelPanel } from "../lib/pages";
import { appendFiles, encodeFiles, fileTypes } from "../lib/uploads";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Article } from "../articles";
import { apiGet, needsToken } from "../lib/api";
import {
  commandsFor,
  composerMode,
  createThreadStore,
  historyScope,
  modeHints,
  modeLabels,
  responderNames,
  responders,
  type Health,
  type HistoryScope,
  type Item,
  type Responder,
} from "../lib/copilot";
import { CopilotShelf } from "./CopilotShelf";
import { CopilotResize } from "./CopilotResize";

import { hostedWorkbench, isGitHubPages, publicWorkbench } from "../lib/hosting";
import {
  ask,
  emptyDraft,
  focusDraft,
  toolLabel,
  type Exchange,
  type Progress,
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

type Draft = {
  quote: string;
  choice?: Prompt["mode"];
  draftMode?: Prompt["mode"];
  text: string;
  mentions: Item[];
  id: string;
  detached: boolean;
};
type Props = {
  view: ResearchView;
  navigate: (next: ResearchView) => void;
  articles: readonly Article[];
  demo: boolean;
  onMcp: () => void;
  current?: Item;
};

const historyDrawer = "(max-width: 1080px)";
const unsaved = "浏览器未能保存本次变更，仅在当前标签页保留";

export function ResearchPanel({ current, articles, view, navigate, demo, onMcp }: Props) {
  const input = useRef<HTMLTextAreaElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const active = useRef<AbortController | null>(null);
  const panel = useRef<HTMLElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const following = useRef(true);
  const drafts = useRef(new Map<HistoryScope, Draft>());
  const [store] = useState(createThreadStore);
  const [health, setHealth] = useState<Health | null>(isGitHubPages() ? {} : null);

  const picker = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [profile, setProfile] = useState("");
  const [chosen, setChosen] = useState<Responder>();
  const options = responders(health ?? undefined, chosen);
  const responder = chosen && options.includes(chosen) ? chosen : options[0];
  const externalAgent = responder === "codex" || responder === "claude";
  const workspaceOffline = responder === "workspace" && health?.workbench && !health.login_required &&
    !(health.harness_enabled && health.llm_enabled);
  const available = health === null ? null : responder !== "local" && !externalAgent;
  const profiles = health?.profiles ?? [];
  const scope = historyScope(responder, health);
  const simulated = scope === "simulation";
  const [threads, setThreads] = useState<Thread[]>(() => (isGitHubPages() ? store.load("local") : []));
  const [detached, setDetached] = useState(false);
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
  const turns = externalAgent ? [] : threads.find((t) => t.id === id)?.turns ?? [];
  const [choice, setChoice] = useState<Prompt["mode"]>();
  const [draftMode, setDraftMode] = useState<Prompt["mode"]>();
  const [flow, setFlow] = useState<Workflow>();
  const [text, setText] = useState("");
  const [quote, setQuote] = useState("");
  const [mentions, setMentions] = useState<Item[]>([]);
  const [busy, setBusy] = useState(false);
  // A pristine composer follows the view. A typed draft keeps the mode in which it began.
  const hasDraft = !!(text || quote || mentions.length || files.length);
  const mode = composerMode(view, choice ?? turns.at(-1)?.mode, hasDraft ? draftMode : undefined);
  const effectiveProfile = profiles.some(p => p.id === profile) ? profile :
    health?.routes?.[files.length ? "chat" : mode] || health?.default_profile || "";
  if (hasDraft !== !!draftMode) setDraftMode(hasDraft ? mode : undefined);
  // Follow the reader only for a fresh, visible draft. Typing pins the chip to
  // that article. CLI calls only include context explicitly added by the user.
  const implicit =
    docked && !detached && !mentions.length && !turns.length && !quote && !text && !busy
      ? current
      : undefined;
  const attached = implicit ? [implicit] : mentions;
  const [matches, setMatches] = useState<{ keyword: string; items: Item[] }>();
  const [partial, setPartial] = useState("");
  const [steps, setSteps] = useState<Step[]>([]);
  const [notice, setNotice] = useState("");

  const slash = !busy && /^\/[^\s/]*$/.test(text);
  const commands = commandsFor(responder, !!(quote || attached.length)).filter(([key, label]) =>
    (key + label).includes(text.slice(1)),
  );
  const keyword = text.match(/(?:^|[^a-zA-Z0-9._+-])@([^@\s]*)$/)?.[1];

  useEffect(() => {
    if (import.meta.env.MODE === "pages" || isGitHubPages()) {
      const refresh = () => {
        active.current?.abort();
        setHealth({workbench:true,harness_enabled:!!model,llm_enabled:!!model,...modelPanel()});
        setChosen(model ? "workspace" : "local");
        setProfile("");
        setThreads(store.load(model ? "workspace" : "local"));
        setId("");
        setText("");
        setQuote("");
        setMentions([]);
      };
      refresh();
      window.addEventListener("discovery-model-saved", refresh);
      return () => {
        window.removeEventListener("discovery-model-saved", refresh);
        active.current?.abort();
      };
    }
    let alive = true;
    function start(info: Health) {
      if (!alive) return;
      setHealth(info);
      if (!info.login_required) setThreads(store.load(historyScope(responders(info)[0], info)));
    }
    if (hostedWorkbench()) {
      let initialized = false;
      const refresh = () => {
        void fetch("/api/workbench/ai/health", { cache: "no-store", redirect: "error" })
          .then((response) => {
            if (response.status === 401 || response.status === 403) return { workbench:true, login_required:true };
            if (!response.ok) throw new Error();
            return response.json();
          })
          .then((info: Health) => {
            if (!info.workbench) throw new Error();
            if (alive) {
              if (initialized) setHealth(info);
              else start(info);
              initialized = true;
            }
          })
          .catch(() => {
            if (alive && !initialized) {
              start({ workbench: true, model_unavailable: true });
              initialized = true;
            }
          });
      };
      refresh();
      window.addEventListener("focus", refresh);
      window.addEventListener("discovery-model-saved", refresh);
      return () => {
        alive = false;
        window.removeEventListener("focus", refresh);
        window.removeEventListener("discovery-model-saved", refresh);
        active.current?.abort();
      };
    }
    void apiGet<Health>("/api/health")
      .then((response) => start(response ?? {}))
      .catch(() => start({}));
    return () => {
      alive = false;
      active.current?.abort();
    };
  }, [store]);

  const items = useMemo(() => {
    if (keyword === undefined || busy || available === null) return [];
    if (!available || publicWorkbench() || hostedWorkbench()) return localMentions(articles, keyword);
    return matches?.keyword === keyword ? matches.items : [];
  }, [available, keyword, busy, matches, articles]);

  useEffect(() => {
    if (publicWorkbench() || hostedWorkbench() || !available || keyword === undefined || busy) return;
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
    if (!store.save(scope, next)) setNotice(unsaved);
  }

  function switchTo(next: Responder) {
    if (busy || responder === next || !options.includes(next)) return;
    drafts.current.set(scope, { id, text, mentions, choice, draftMode, quote, detached });
    const nextScope = historyScope(next, health);
    const draft = drafts.current.get(nextScope);
    setFiles([]);
    setChosen(next);
    setThreads(store.load(nextScope));
    setId(draft?.id ?? "");
    setText(draft?.text ?? "");
    setMentions(draft?.mentions ?? []);
    setChoice(draft?.choice);
    setDraftMode(draft?.draftMode);
    setQuote(draft?.quote ?? "");
    setDetached(!!draft?.detached);

    setNotice(store.hasPending(nextScope) ? unsaved : "");
    if (next === "codex" || next === "claude") {
      setNotice(`${responderNames[next]} 需要先在 MCP 接入中完成配置。`);
    }
    setFilter("");
    setCursor(0);
    setMatches(undefined);
    following.current = true;
    input.current?.focus();
  }

  function select(next: string) {
    if (busy) return;
    following.current = true;
    setDrawerView(undefined);
    setFilter("");
    setId(next);
    setFiles([]);
    setChoice(undefined);
    setDraftMode(undefined);
    setDetached(false);
    setQuote("");
    setText("");
    setMentions([]);
    setNotice("");
    requestAnimationFrame(() => input.current?.focus());
  }

  function edit(t: Exchange) {
    setFiles([]);
    setDetached(true);
    setText(t.question);
    setChoice(t.mode);
    setQuote(t.quote);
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
    if (attached.length >= 3 || busy || attached.some((m) => m.signal_id === item.signal_id)) return;
    setCursor(0);
    setMentions([...attached, { signal_id: item.signal_id, title: item.title }]);
    if (keyword !== undefined) setText(text.slice(0, text.lastIndexOf("@")));
    setNotice("");
    input.current?.focus();
  }

  function focusSource(number: number) {
    setText((draft) => focusDraft(draft, number));
    setQuote("");
    setMentions([]);
    setChoice("research");
    setNotice("");
    input.current?.focus();
  }

  function attach(incoming: FileList | null) {
    if (isGitHubPages() || !available || busy || !incoming?.length) return;
    try {
      setFiles(appendFiles(files, incoming));
      setNotice("");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "无法读取附件");
    }
  }

  async function send() {
    if (available === null || active.current || (!files.length && emptyDraft(text))) return;
    if (externalAgent) {
      setNotice(`${responderNames[responder]} 需要先在 MCP 接入中完成配置。`);
      return;
    }
    if (health?.login_required) {
      setNotice("请先通过下方的飞书入口登录，登录后再发送。");
      return;
    }
    if (workspaceOffline) return;
    if (keyword !== undefined) {
      setNotice("请先选择资料，或删除末尾的 @");
      return;
    }
    if (text.length > 4000) {
      setNotice("问题不能超过 4000 字");
      return;
    }
    if (files.length && !available) return setNotice("请连接支持附件的助手");
    const prompt: Prompt = {
      mode: files.length ? "chat" : mode,
      question: text.trim() || "请概括所附资料的主要内容。",
      quote,
      mentions: attached.map((item) => item.signal_id),
    };
    const controller = new AbortController();
    active.current = controller;
    following.current = true;
    setPartial("");
    setFlow(undefined);
    setSteps([]);
    setNotice("");
    setBusy(true);
    try {
      const uploads = await encodeFiles(files);
      const progress = (event: Progress) => {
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
          setSteps((old) => [...old, { label: toolLabel(event.name), status: "running" }]);
        }
        if (event.type === "tool_result")
          setSteps((old) => [
            ...old.slice(0, -1),
            { label: toolLabel(event.name), status: event.ok ? "done" : "error" },
          ]);
      };
      const result = available
        ? import.meta.env.MODE === "pages"
          ? await chat(articles, prompt, turns, controller.signal, effectiveProfile)
          : await ask(prompt, turns, controller.signal, progress, uploads, effectiveProfile)
        : localResearch(articles, prompt, turns);
      if (controller.signal.aborted) return;
      const next = {
        id: id || (crypto.randomUUID?.() ?? crypto.getRandomValues(new Uint32Array(4)).join("-")),
        turns: [...turns, { ...prompt, ...result, responder, simulated,
          attachmentNames: files.map(f => f.name),
          modelLabel: profiles.find(p => p.id === effectiveProfile)?.label }].slice(-30),
      };
      persist([next, ...threads.filter((t) => t.id !== next.id)].slice(0, 20));
      setId(next.id);
      setFiles([]);
      setText("");
      setQuote("");
      setMentions([]);
    } catch (err) {
      if (needsToken(err)) {
        setHealth((old) => ({ ...old, login_required: true }));
        setNotice("请重新登录飞书。");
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
      !attached.some((m) => m.signal_id === item.signal_id),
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
    !!current && !attached.some((item) => item.signal_id === current.signal_id) && attached.length < 3;
  const reading = attached.length === 1 ? attached[0] : undefined;
  const heading = quote
    ? available
      ? "想了解这段话的什么？"
      : "查找这段文字"
    : reading
      ? "一起读这篇文章"
      : docked
        ? "有什么可以帮你？"
        : "今天想研究什么？";

  function choosePrompt(question: string) {
    if (implicit) setMentions([implicit]);
    setText(question);
    setNotice("");
    input.current?.focus();
  }

  function startMention() {
    if (implicit) setMentions([implicit]);
    setCursor(0);
    setText(
      choosing
        ? text.slice(0, text.lastIndexOf("@"))
        : (slash ? "" : text.trimEnd() + (text.trim() ? " " : "")) + "@",
    );
    input.current?.focus();
  }

  function applyCommand(index: number) {
    const command = commands[index];
    if (!command) return;
    if (responder === "local") {
      if (command[0] === "检索") {
        setMentions([]);
        setDetached(true);
        setText("");
      } else startMention();
    } else setText(command[2]);
    setCursor(0);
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
      <div className={s.compose}
        onDragOver={(e) => { if (available && e.dataTransfer.types.includes("Files")) e.preventDefault(); }}
        onDrop={(e) => { if (e.dataTransfer.files.length) { e.preventDefault(); attach(e.dataTransfer.files); } }}
        onPaste={(e) => { if (e.clipboardData.files.length) { e.preventDefault(); attach(e.clipboardData.files); } }}>
        {!!files.length && <div className={s.uploads}>
          {files.map((file, i) => <button key={i} disabled={busy} title={file.name}
            aria-label={"移除附件 " + file.name} onClick={() => setFiles(files.filter((_, n) => n !== i))}>
            <span>{file.name}</span> {Math.ceil(file.size / 1024)} KB ×</button>)}
        </div>}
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
        {(quote || attached.length > 0) && (
          <div className={s.chips}>
            {quote && (
              <button disabled={busy} title={quote} aria-label="移除划选文字" onClick={() => setQuote("")}>
                <Glyph name="quote" size={15} />
                <span>{quote.slice(0, 70)}</span>
                <Glyph name="close" size={14} />
              </button>
            )}
            {attached.map((item) => (
              <button
                disabled={busy}
                key={item.signal_id}
                title={item.title}
                aria-label={"移除资料 " + item.title}
                onClick={() => {
                  setDetached(true);
                  setMentions(attached.filter((m) => m !== item));
                }}
              >
                <Glyph name="source" size={14} />
                <span>{item.title}</span>
                {item.signal_id === current?.signal_id && <small>当前</small>}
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
            busy ? "回答生成中…" : (empty ? "输入问题" : "继续追问") + " · @ 添加资料 · / 快捷指令"
          }
          onChange={(e) => {
            setCursor(0);
            if (implicit) setMentions([implicit]);
            setText(e.target.value);
          }}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing || busy) return;
            if (slash) {
              if (e.key === "Escape") {
                e.preventDefault();
                setText("");
              } else if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                applyCommand(cursor);
              } else if (commands.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
                e.preventDefault();
                setCursor((cursor + (e.key === "ArrowDown" ? 1 : -1) + commands.length) % commands.length);
              }
              return;
            }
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
              if (choosing && candidates[cursor] && attached.length < 3) add(candidates[cursor]);
              else void send();
            }
          }}
        />
        {available && profiles.length > 0 && <div className={s.profile}>
          <select aria-label="站内模型" disabled={busy} value={effectiveProfile} onChange={e => setProfile(e.target.value)}>
            {profiles.map(p => <option key={p.id} value={p.id}>{p.label}</option>)}
          </select>
        </div>}
        <div className={s.toolbar}>
          {available && <>
            <input ref={picker} type="file" multiple hidden accept={fileTypes}
              onChange={e => { attach(e.target.files); e.target.value = ""; }} />
            <button className={s.upload} type="button" onClick={() => picker.current?.click()} disabled={busy || isGitHubPages()}
              aria-label="添加附件" title={isGitHubPages()?"附件服务未连接":"上传、拖入或粘贴图片和文档 · 最多 5 个，共 6 MB"}>
              <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round"><path d="M20 11 11 20a6 6 0 1 1-8-9l9-9a4.3 4.3 0 0 1 6 6l-9 9a2 2 0 1 1-3-3l8-8"/></svg>
            </button>
          </>}
          <button
            className={s.mention}
            disabled={busy || attached.length >= 3}
            title="指定资料"
            aria-label="指定资料"
            aria-expanded={choosing}
            onClick={startMention}
          >
            <Glyph name="at" size={19} />
          </button>
          {externalAgent ? (
            <span className={s.local}>
              <Glyph name="link" size={16} />
              {responderNames[responder]} · MCP 配置
            </span>
          ) : available === null ? (
            <span className={s.local}>连接中…</span>
          ) : available ? (
            <div className={s.modes} role="group" aria-label="对话模式">
              <button
                disabled={busy || !!files.length}
                className={s.mode}
                title={modeHints.research}
                aria-pressed={!files.length && mode === "research"}
                onClick={() => setChoice("research")}
              >
                <Glyph name="research" size={16} />
                {modeLabels.research}
              </button>
              <button
                disabled={busy}
                className={s.mode}
                title={modeHints.chat}
                aria-pressed={!!files.length || mode === "chat"}
                onClick={() => setChoice("chat")}
              >
                <Glyph name="chat" size={16} />
                {modeLabels.chat}
              </button>
            </div>
          ) : (
            <>
              <span className={s.local}>
                <Glyph name="search" size={16} />
                本地检索
              </span>
              <span className={s.info}>{demo ? "示例索引" : "快照索引"} · {isGitHubPages() ? "在设置中启用模型" : "未调用模型"}</span>
            </>
          )}
          {busy ? (
            <button className={s.send} aria-label="停止" title="停止" onClick={() => active.current?.abort()}>
              <Glyph name="stop" />
            </button>
          ) : (
            <button
              className={s.send}
              aria-label="发送"
              title="发送 (Enter)"
              disabled={externalAgent || workspaceOffline || available === null || (!files.length && emptyDraft(text)) || choosing || slash}
              onClick={() => void send()}
            >
              <Glyph name="send" size={21} />
            </button>
          )}
        </div>
      </div>
      {slash && (
        <div className={s.picker} role="group" aria-label="快捷指令">
          {!commands.length && "没有匹配的指令，按 Esc 取消"}
          {commands.map(([name, label], i) => (
            <button key={name} data-focused={cursor === i || undefined} onClick={() => applyCommand(i)}>
              <b>/{name}</b> {label}
            </button>
          ))}
        </div>
      )}
      {choosing && (
        <div className={s.picker} role="group" aria-label="选择资料">
          {attached.length >= 3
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
      {externalAgent && <small className={s.disclosure} role="status">
        {responderNames[responder]} 通过 MCP 接入。请先完成配置后，在对应客户端中使用 Discovery One。
        <button type="button" className={s.mcpInline} onClick={onMcp}>去 MCP 配置</button>
      </small>}
      {workspaceOffline && <small className={s.disclosure} role="status">
        {health?.model_unavailable ? "站内模型暂不可用，请稍后重试" : "请在「设置 → 模型与链路」配置站内模型"}，也可先使用本地检索。
      </small>}
      {health?.login_required && <a href="/login.html">重新登录飞书</a>}
      {available && !workspaceOffline && !health?.login_required && (
        <small className={s.disclosure}>
          {files.length ? "附件随本次对话发送给所选模型 · 文档限 6 万字，PDF 限 60 页" : (
            <>
              {model ? (profiles.find(p=>p.id===effectiveProfile)?.label ?? model.name) + " · " + new URL(modelPanel().profiles.find(p=>p.id===effectiveProfile)?.base_url ?? model.base).origin : simulated ? "模拟模型" : "站内模型"} · {modeHints[mode]}
            </>
          )}
        </small>
      )}
    </div>
  );

  return (
    <section
      ref={panel}
      className={s.shell}
      onClickCapture={() => window.dispatchEvent(new Event("discovery-one-collapse"))}
      data-dock={docked || undefined}
      aria-label={docked ? "Copilot" : "AI 对话"}
    >
      {docked && <CopilotResize />}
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
          {docked && (
            <>
              <Icon glyph="ai" width={21} height={21} color="var(--accent)" aria-hidden />
              <strong>Copilot</strong>
            </>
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
          {!docked && <strong>AI 对话</strong>}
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
        {health && (docked || options.length > 1 || health.workbench) && (
          <div className={s.responders} role="group" aria-label="回答助手">
            {options.map((key) =>
              options.length === 1 ? (
                <span key={key}>
                  <Glyph name={key === "local" ? "search" : "chat"} size={15} />
                  {responderNames[key]}
                  {simulated && <small>模拟</small>}
                </span>
              ) : (
                <button
                  key={key}
                  disabled={busy}
                  aria-pressed={key === responder}
                  onClick={() => switchTo(key)}
                >
                  {responderNames[key]}
                  {(key === "codex" || key === "claude") && <small>MCP</small>}
                  {key === "workspace" && (health.llm_simulated || health.synthetic) && <small>模拟</small>}
                </button>
              ),
            )}
            {health.workbench && !health.login_required && (
              <button type="button" className={s.mcp} onClick={onMcp}
                title="在外部客户端中只读查询 Discovery One 资料">
                MCP 接入 <Glyph name="arrow" size={15} />
              </button>
            )}
          </div>
        )}
        {empty ? (
          <div className={s.stage}>
            <div className={s.intro}>
              <div className={s.hero}>
                {!docked && (
                  <Icon
                    glyph="ai"
                    width={46}
                    height={46}
                    strokeWidth={1.25}
                    color="var(--accent)"
                    aria-hidden
                  />
                )}
                <h1>{heading}</h1>
              </div>
              {composer}
              {docked && (
                <CopilotShelf
                  key={scope}
                  threads={threads}
                  articles={articles}
                  currentId={current?.signal_id}
                  selectedIds={attached.map((m) => m.signal_id)}
                  onSelect={select}
                  onAdd={add}
                  local={!available}
                />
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
                  <div className={s.author} role="status">
                    <Glyph name="chat" size={15} />
                    {responderNames[responder]}
                    {simulated && " · 模拟"} · {partial ? "正在回答" : "正在处理"}
                  </div>
                  <ResearchPath flow={flow} live />
                  <Steps steps={steps} />
                  <AnswerBody text={partial || (!flow && !steps.length ? "正在思考…" : "")} />
                </article>
              )}
            </div>
          </>
        )}
        {!empty && <footer className={s.footer}>{composer}</footer>}
      </div>
    </section>
  );
}
