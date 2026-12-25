import { appendFiles, encodeFiles, fileTypes, type ModelChoice } from "../lib/uploads";
import { useEffect, useMemo, useRef, useState } from "react";
import type { Article } from "../articles";
import { apiGet, needsToken, setAdminToken } from "../lib/api";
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
import { WorkbenchAccess } from "./WorkbenchAccess";
import { hostedWorkbench, isGitHubPages, publicWorkbench } from "../lib/hosting";
import {
  ask,
  bridgeAnswer,
  BridgeOffline,
  connectAgent,
  disconnectAgent,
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
  current?: Item;
};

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

const unsaved = "浏览器未能保存本次变更，仅在当前标签页保留";

export function ResearchPanel({ current, articles, view, navigate, demo }: Props) {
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
  const [pairing, setPairing] = useState("");

  const [offline, setOffline] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [models, setModels] = useState<ModelChoice[]>([]);
  const [model, setModel] = useState("");
  const [effort, setEffort] = useState("");
  const [protocol, setProtocol] = useState(0);
  const selected = models.find(m => m.id === model);
  const [verified, setVerified] = useState("");
  const options = responders(health ?? undefined);
  if (hostedWorkbench() && health?.workbench && !health.login_required)
    options.push("codex", "claude");
  const [chosen, setChosen] = useState<Responder>();
  const responder = chosen && options.includes(chosen) ? chosen : options[0];
  const available = health === null ? null : responder !== "local";
  const agent = responder === "codex" || responder === "claude" ? responder : undefined;
  const bridge = agent && hostedWorkbench() ? agent : undefined;
  useEffect(() => {
    if (!bridge || !verified) return;
    const timer = window.setTimeout(() => setVerified(""), 30 * 60 * 1000);
    return () => {
      window.clearTimeout(timer);
      disconnectAgent(bridge, verified);
    };
  }, [bridge, verified]);
  useEffect(() => {
    if (!agent || bridge || isGitHubPages()) return;
    let alive = true;
    void apiGet<{models:ModelChoice[];default:string;effort:string}>("/api/ai/models/" + agent)
      .then(info => {
        if (!alive) return;
        setModels(info.models);
        setModel(info.default);
        setEffort(info.effort);
      }).catch(() => { if (alive) setModels([]); });
    return () => { alive = false; };
  },[agent,bridge]);
  const canAttach = available && (!bridge || !verified || protocol >= 2);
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
  const turns = threads.find((t) => t.id === id)?.turns ?? [];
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
  if (hasDraft !== !!draftMode) setDraftMode(hasDraft ? mode : undefined);
  // Follow the reader only for a fresh, visible draft. Typing pins the chip to
  // that article. CLI calls only include context explicitly added by the user.
  const implicit =
    docked && !agent && !detached && !mentions.length && !turns.length && !quote && !text && !busy
      ? current
      : undefined;
  const attached = implicit ? [implicit] : mentions;
  const [matches, setMatches] = useState<{ keyword: string; items: Item[] }>();
  const [partial, setPartial] = useState("");
  const [steps, setSteps] = useState<Step[]>([]);
  const [notice, setNotice] = useState("");
  const [token, setToken] = useState<string | null>(null);
  const slash = !busy && /^\/[^\s/]*$/.test(text);
  const commands = commandsFor(responder, !!(quote || attached.length)).filter(([key, label]) =>
    (key + label).includes(text.slice(1)),
  );
  const keyword = text.match(/(?:^|[^a-zA-Z0-9._+-])@([^@\s]*)$/)?.[1];

  useEffect(() => {
    if (isGitHubPages()) return () => active.current?.abort();
    let alive = true;
    function start(info: Health) {
      if (!alive) return;
      setHealth(info);
      setThreads(store.load(historyScope(responders(info)[0], info)));
    }
    if (hostedWorkbench()) {
      let initialized = false;
      const refresh = () => {
        void fetch("/workbench/ai/health", { cache: "no-store", redirect: "error" })
          .then((response) => {
            if (response.status === 401 || response.status === 403) return { workbench:true, login_required:true };
            if (!response.ok) throw new Error();
            return response.json();
          })
          .then((info: Health) => {
            if (!info.workbench) throw new Error();
            if (alive) {
              setHealth(info);
              if (!initialized) {
                const initial = !info.llm_enabled && !info.login_required ? "codex" : responders(info)[0];
                setChosen(initial);
                setThreads(store.load(historyScope(initial,info)));
              }
              initialized = true;
              if (info.login_required) {
                setVerified("");
                setOffline(false);
              }
            }
          })
          .catch(() => {
            if (alive && !initialized) {
              setHealth({workbench:true, model_unavailable:true});
              setChosen("codex");
              setThreads(store.load("codex"));
              initialized = true;
            }
          });
      };
      refresh();
      window.addEventListener("focus", refresh);
      return () => {
        alive = false;
        window.removeEventListener("focus", refresh);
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

  function connectPages(code: string) {
    if (!publicWorkbench() || busy) return;
    setPairing(code);
    setFiles([]);
    setHealth(code ? { workbench: true, harness_enabled: true, llm_enabled: true } : {});
    setThreads(store.load(code ? "workspace" : "local"));
    setId("");
    setNotice("");
    setFilter("");
    setChoice(undefined);
    setDrawerView(undefined);
  }

  function switchTo(next: Responder) {
    if (busy || responder === next || !options.includes(next)) return;
    drafts.current.set(scope, { id, text, mentions, choice, draftMode, quote, detached });
    const nextScope = historyScope(next, health);
    const draft = drafts.current.get(nextScope);
    setOffline(false);
    setVerified("");
    setFiles([]);
    setModels([]);
    setModel("");
    setEffort("");
    setChosen(next);
    setThreads(store.load(nextScope));
    setId(draft?.id ?? "");
    setText(draft?.text ?? "");
    setMentions(draft?.mentions ?? []);
    setChoice(draft?.choice);
    setDraftMode(draft?.draftMode);
    setQuote(draft?.quote ?? "");
    setDetached(!!draft?.detached);
    setToken(null);
    setNotice(store.hasPending(nextScope) ? unsaved : "");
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

  async function verifyBridge(launch = false) {
    if (!bridge || active.current) return;
    const controller = new AbortController();
    active.current = controller;
    setBusy(true);
    setVerifying(true);
    setOffline(false);
    setNotice("正在连接 " + responderNames[bridge] + "，请在本机确认授权…");
    try {
      if (launch) {
        window.location.href = "discovery-agent://open";
        await new Promise((resolve) => window.setTimeout(resolve, 1800));
        if (controller.signal.aborted) return;
      }
      const connection = await connectAgent(bridge, controller.signal);
      if (controller.signal.aborted) disconnectAgent(bridge,connection.token);
      else {
        setVerified(connection.token);
        setModels(connection.models);
        setModel(connection.selected);
        setEffort(connection.effort);
        setProtocol(connection.protocol);
        setOffline(false);
        setNotice(connection.protocol < 3 ? "本机助手版本较旧，更新后可联网搜索并续接原生会话" :
          connection.models.length ? "" : "客户端未返回模型列表，本轮使用客户端默认模型");
      }
    } catch (err) {
      setOffline(!controller.signal.aborted && err instanceof BridgeOffline);
      setNotice(controller.signal.aborted ? "已停止验证" : err instanceof Error ? err.message : "验证失败");
    } finally {
      active.current = null;
      setBusy(false);
      setVerifying(false);
    }
  }

  function attach(incoming: FileList | null) {
    if (!canAttach || busy || !incoming?.length) return;
    try {
      setFiles(appendFiles(files, incoming, !bridge || verified ? selected?.images : true));
      setNotice("");
    } catch (e) {
      setNotice(e instanceof Error ? e.message : "无法读取附件");
    }
  }

  async function send() {
    if (available === null || active.current || (!files.length && emptyDraft(text))) return;
    if (health?.login_required) {
      setNotice("请先通过下方的飞书入口登录，登录后再发送。");
      return;
    }
    if (bridge && !verified) return setNotice("请先验证本机助手");
    if (keyword !== undefined) {
      setNotice("请先选择资料，或删除末尾的 @");
      return;
    }
    if (text.length > 4000) {
      setNotice("问题不能超过 4000 字");
      return;
    }
    if (files.length && !canAttach) return setNotice("请连接支持附件的助手");
    if (files.some(f => /\.(png|jpe?g|webp)$/i.test(f.name)) && selected?.images === false)
      return setNotice("所选模型不支持图片，请更换模型");
    const prompt: Prompt = {
      mode: agent || files.length ? "chat" : mode,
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
      const result = bridge
        ? await bridgeAnswer(bridge, verified, controller.signal, {
            prompt, turns, articles, model, effort, files: uploads, protocol, progress,
          })
        : available
        ? await ask(prompt, turns, controller.signal, progress, agent, pairing, uploads, model, effort)
        : localResearch(articles, prompt, turns);
      if (controller.signal.aborted) return;
      const next = {
        id: id || (crypto.randomUUID?.() ?? crypto.getRandomValues(new Uint32Array(4)).join("-")),
        turns: [...turns, { ...prompt, ...result, responder, simulated,
          attachmentNames: files.map(f => f.name),
          modelLabel: agent ? [selected?.label, effort].filter(Boolean).join(" · ") : undefined }].slice(-30),
      };
      persist([next, ...threads.filter((t) => t.id !== next.id)].slice(0, 20));
      setId(next.id);
      setFiles([]);
      setText("");
      setQuote("");
      setMentions([]);
    } catch (err) {
      if (bridge && err instanceof Error && /授权|无法连接/.test(err.message)) setVerified("");
      if (needsToken(err) && publicWorkbench()) {
        setPairing("");
        setNotice("连接码已过期，请重新连接 Dev。");
      } else if (needsToken(err) && hostedWorkbench()) {
        setHealth((old) => ({ ...old, login_required: true }));
        setNotice("请重新登录飞书。");
      } else if (needsToken(err)) {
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
          if (selected && !busy && !agent) setQuote(selected.slice(0, 4000));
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
  const empty = !turns.length && (!busy || verifying);
  const choosing = keyword !== undefined && !busy;
  const canAdd =
    !!current && !attached.some((item) => item.signal_id === current.signal_id) && attached.length < 3;
  const reading = attached.length === 1 ? attached[0] : undefined;
  const suggestions = quote
    ? available
      ? quotePrompts
      : ([["search", "查找包含这段文字的资料"]] as const)
    : reading
      ? available
        ? readingPrompts
        : snapshotPrompts
      : agent
        ? ([
            ["chat", "给我一个比较两项技术方案的分析框架"],
            ["book", "如何判断一篇研究报告的证据是否充分？"],
          ] as const)
        : prompts;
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
    if (reading && !quote && !available && question === snapshotPrompts[1][1]) {
      setMentions([]);
      setDetached(true);
      setText(reading.title.slice(0, 160));
    } else {
      if (implicit) setMentions([implicit]);
      setText(question);
    }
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
      <div className={s.compose}
        onDragOver={(e) => { if (canAttach && e.dataTransfer.types.includes("Files")) e.preventDefault(); }}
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
            verifying ? "正在连接本机助手…" : busy ? "回答生成中…" : (empty ? "输入问题" : "继续追问") + " · @ 添加资料 · / 快捷指令"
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
        <div className={s.toolbar}>
          {canAttach && <>
            <input ref={picker} type="file" multiple hidden accept={fileTypes}
              onChange={e => { attach(e.target.files); e.target.value = ""; }} />
            <button className={s.upload} type="button" onClick={() => picker.current?.click()} disabled={busy}
              aria-label="添加附件" title="上传、拖入或粘贴图片和文档 · 最多 5 个，共 6 MB">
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
          {available === null ? (
            <span className={s.local}>连接中…</span>
          ) : agent && (!bridge || verified) && models.length ? (
            <div className={s.choices}>
              <select aria-label="本机模型" title={selected?.label} value={model} disabled={busy}
                onChange={e => { setModel(e.target.value); setEffort(""); }}>
                {!models.some(m => m.id === "default") && <option value="">客户端默认</option>}
                {models.map(m => <option key={m.id} value={m.id}>{m.id === "default" ? "默认 · " : ""}{m.label}</option>)}
              </select>
              {!!selected?.efforts.length && <select aria-label="推理强度" title="推理强度" value={effort} disabled={busy} onChange={e => setEffort(e.target.value)}>
                <option value="">自动</option>
                {selected.efforts.map(level => <option key={level} value={level}>{level}</option>)}
              </select>}
            </div>
          ) : agent ? (
            <span className={s.direct}>
              <Glyph name="shield" size={16} />
              {responderNames[agent]} · 本机助手
            </span>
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
              <span className={s.info}>{demo ? "示例索引" : "快照索引"} · 未调用模型</span>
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
              disabled={(!!bridge && !verified) || available === null || (!files.length && emptyDraft(text)) || choosing || slash}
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
      {bridge && !health?.login_required && (
        <div className={s.access}>
          {verified ? (
            <>
              <span className={s.online}>已连接 {responderNames[bridge]}</span>
              <button disabled={busy} onClick={() => setVerified("")}>断开</button>
            </>
          ) : (
            <>
              <button className={s.connect} disabled={busy} onClick={() => void verifyBridge()}>
                {verifying ? "连接中…" : "连接 " + responderNames[bridge]}
              </button>
              {offline
                ? <button disabled={busy} onClick={() => void verifyBridge(true)}>打开本机助手并重试 ↗</button>
                : <span>本机授权 30 分钟 · 验证会发送一次 OK 测试</span>}
            </>
          )}
        </div>
      )}
      {health?.model_unavailable && <small className={s.disclosure}>账号模型暂不可用，仍可连接本机助手</small>}
      {health && (!bridge || health.login_required) && <WorkbenchAccess health={health} busy={busy} connected={!!pairing} onConnect={connectPages} />}
      {available && !health?.login_required && (
        <small className={s.disclosure}>
          {agent ? (
            bridge && verified && protocol < 3
              ? "旧版本仅支持资料问答，更新本机助手后可搜索网页并保存会话"
              : "按需联网搜索 · 对话和附件内容会保存在本机助手中，使用对应账号额度"
          ) : files.length ? "附件随本次对话发送给所选模型 · 文档限 6 万字，PDF 限 60 页" : (
            <>
              {simulated ? "模拟模型" : "站内模型"} · {modeHints[mode]}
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
      data-agent={agent}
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
                      if (!confirm(agent ? "删除浏览器中的对话？本机助手中的会话记录会保留。" : "删除此浏览器中的这段对话？")) return;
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
        {health && (docked || options.length > 1) && (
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
                  disabled={busy || (health.login_required && (key === "codex" || key === "claude"))}
                  aria-pressed={key === responder}
                  onClick={() => switchTo(key)}
                >
                  {responderNames[key]}
                  {key === "workspace" && (health.llm_simulated || health.synthetic) && <small>模拟</small>}
                </button>
              ),
            )}
          </div>
        )}
        {empty ? (
          <div className={s.stage}>
            <div className={s.intro}>
              <div className={s.hero}>
                {!docked && !agent && (
                  <Icon
                    glyph="ai"
                    width={46}
                    height={46}
                    strokeWidth={1.25}
                    color="var(--accent)"
                    aria-hidden
                  />
                )}
                {agent && !docked && <span className={s.brand}>{agent === "claude" ? "✳ Claude" : "❯_ Codex"}</span>}
                <h1>{agent && !quote && !reading ? (agent === "codex" ? "今天想做什么？" : "有什么可以帮你？") : heading}</h1>
              </div>
              {composer}
              {docked ? (
                <CopilotShelf
                  key={scope}
                  threads={threads}
                  articles={articles}
                  currentId={current?.signal_id}
                  selectedIds={attached.map((m) => m.signal_id)}
                  onSelect={select}
                  onAdd={add}
                  onPrompt={choosePrompt}
                  prompts={suggestions.map(([, question]) => question)}
                  local={!available}
                />
              ) : (
                !choosing &&
                !slash && (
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
                )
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
              {busy && !verifying && (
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
