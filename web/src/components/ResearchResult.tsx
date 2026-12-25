import { lazy, Suspense, useEffect, useState } from "react";
import {
  traceId,
  resumeCommand,
  toolLabel,
  researchDuration,
  workflowPath,
  type Exchange,
  type Source,
  type Step,
  type Workflow,
} from "../lib/harness";
import { responderNames, modeLabels } from "../lib/copilot";
import { Glyph } from "./ResearchIcons";
import s from "./ResearchPanel.module.css";

const AgentAnswer = lazy(() => import("./AgentAnswer").then(({ AgentAnswer }) => ({ default: AgentAnswer })));

export function ResearchPath({ flow, live }: { flow?: Workflow; live?: boolean }) {
  const path = workflowPath(flow);
  if (!path || !flow) return null;
  return (
    <div className={s.flow} aria-live={live ? "polite" : undefined}>
      <ol aria-label="执行步骤">
        {path.map((label, i) => {
          const time = researchDuration(flow.durations_ms?.[i] ?? flow.elapsed_ms?.[flow.nodes[i]]);
          const active = live && i === path.length - 1;
          return (
            <li key={i} aria-current={active ? "step" : undefined}>
              <span>
                {label}
                {active ? <em>进行中</em> : time && <em>{time}</em>}
              </span>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export function Steps({ steps }: { steps: Step[] }) {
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

function link(source?: Pick<Source, "url">) {
  return source && /^https?:\/\//i.test(source.url) ? source.url : undefined;
}

// Render only emphasis and server-resolved citations. Model text is never HTML.
function renderAnswer(text: string, sources: Source[] = []) {
  return text.split(/(\*\*[^\n]+?\*\*)/).map((part, i) => {
    const bold = i % 2 === 1;
    const content = (bold ? part.slice(2, -2) : part).split(/(\[\d+\])/).map((piece, j) => {
      const ref = sources.find((item) => "[" + item.id + "]" === piece);
      return link(ref) ? (
        <a key={j} className={s.cite} href={link(ref)} target="_blank" rel="noreferrer" title={ref?.title}>
          {piece}
        </a>
      ) : (
        piece
      );
    });
    return bold ? <strong key={i}>{content}</strong> : content;
  });
}

export function AnswerBody({ text, sources }: { text: string; sources?: Source[] }) {
  return (
    <div className={s.answer}>
      {text.split(/\n+/).map((line, i) => {
        const heading = /^#{1,6}\s+(.+)$/.exec(line);
        if (heading) return <h3 key={i}>{renderAnswer(heading[1], sources)}</h3>;
        const bullet = /^\s*[-*+]\s+(.+)$/.exec(line);
        if (bullet)
          return (
            <p key={i} className={s.bullet}>
              {renderAnswer(bullet[1], sources)}
            </p>
          );
        return <p key={i}>{renderAnswer(line, sources)}</p>;
      })}
    </div>
  );
}

type Props = {
  turn: Exchange;
  onFocusSource?: (id: number) => void;
  onEdit?: (t: Exchange) => void;
  onFollowUp?: (question: string) => void;
  local: boolean;
};
export function Result({ turn, onFocusSource, onEdit, onFollowUp, local }: Props) {
  const report = turn.research;
  const trace = traceId(turn.trace_id);
  const command = resumeCommand(turn);
  const [copyLabel, setCopyLabel] = useState("复制命令");
  const [copied, setCopied] = useState("");
  useEffect(() => {
    if (!copied) return;
    const timeout = window.setTimeout(() => setCopied(""), 2500);
    return () => clearTimeout(timeout);
  }, [copied]);
  async function copy() {
    try {
      const links = (turn.citations ?? report?.sources.filter((item) => item.cited) ?? [])
        .filter((item) => /^https?:\/\//i.test(item.url))
        .map((item) => "[" + item.id + "] " + item.title + " " + link(item));
      await navigator.clipboard.writeText(turn.answer + (links?.length ? "\n\n" + links.join("\n") : ""));
      setCopied("已复制");
    } catch {
      setCopied("请手动复制");
    }
  }
  return (
    <article className={s.turn}>
      <h2 className={s.question}>{turn.question}</h2>
      {!!turn.attachmentNames?.length && <div className={s.uploads}>{turn.attachmentNames.map((name, i) => <span key={i}>{name}</span>)}</div>}
      {turn.quote && <blockquote className={s.quote}>{turn.quote.slice(0, 160)}</blockquote>}
      {turn.responder && (
        <div className={s.author}>
          <Glyph name={local ? "search" : "chat"} size={15} />
          {responderNames[turn.responder]}{turn.modelLabel && " · " + turn.modelLabel}
          {turn.simulated && " · 模拟"}
          {turn.responder === "workspace" && " · " + modeLabels[report ? "research" : "chat"]}
        </div>
      )}
      {report && (
        <details className={s.details}>
          <summary>
            <Glyph name="down" size={15} />
            {local ? "检索过程" : "研究过程"} · {report.web_found ? "网页 " + report.web_found + " 条 · " : ""}
            站内 {report.found} 条，{local ? "摘录" : "核对"} {report.sources.length} 条 ·{" "}
            {report.seconds === 0 && !report.workflow?.elapsed_ms
              ? "不足 0.1 秒"
              : researchDuration(report.seconds * 1000)}
          </summary>
          <ResearchPath flow={report.workflow} />
          <Steps steps={report.steps} />
        </details>
      )}
      {!report && (turn.tools?.length || (!command && workflowPath(turn.workflow))) && (
        <details className={s.details}>
          <summary>
            <Glyph name="down" size={15} />
            问答过程{turn.tools?.length ? ` · 调用工具 ${turn.tools.length} 次` : ""}
          </summary>
          <ResearchPath flow={turn.workflow} />
          {!!turn.tools?.length && <small>{turn.tools.map(toolLabel).join("、")}</small>}
        </details>
      )}
      {report && report.sources.length > 0 && (
        <section className={s.sources} aria-label="来源">
          <h3>
            <Glyph name="book" />
            来源 <span>{report.sources.length}</span>
          </h3>
          <div className={s.cards}>
            {report.sources.map((item) => (
              <div className={s.card} key={item.id}>
                <a href={link(item)} title={item.title} target="_blank" rel="noreferrer">
                  <span>
                    <b>{item.id}</b>
                    <small>{item.source || item.depth}</small>
                    {link(item) && <Glyph name="arrow" size={14} />}
                  </span>
                  <strong>{item.title}</strong>
                </a>
                <div>
                  <small title={item.date + " · " + item.depth}>{!item.cited ? "未引用" : item.depth}</small>
                  {onFocusSource && (
                    <button
                      aria-label={"只问这条资料 [" + item.id + "]"}
                      onClick={() => onFocusSource(item.id)}
                    >
                      只问这条
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
      {!local && turn.responder
        ? <Suspense fallback={<div className={s.answer}>{turn.answer}</div>}>
            <AgentAnswer text={turn.answer} citations={turn.citations ?? report?.sources} showReferences={!report} />
          </Suspense>
        : <AnswerBody text={turn.answer} sources={report?.sources} />}
      <div className={s.actions}>
        <button onClick={() => void copy()}>
          <Glyph name="copy" size={16} />
          <span aria-live="polite">{copied || "复制"}</span>
        </button>
        <button disabled={!onEdit} onClick={() => onEdit?.(turn)}>
          <Glyph name="edit" size={16} />
          编辑问题
        </button>
      </div>
      {command && turn.responder && (
        <details className={s.details} onToggle={({ currentTarget }) => {
          if (currentTarget.open) currentTarget.scrollIntoView({ block: "nearest" });
          else setCopyLabel("复制命令");
        }}>
          <summary><Glyph name="down" size={15} />在 {responderNames[turn.responder]} 中继续</summary>
          <p>在这台 Mac 的终端运行以下命令，打开同一会话。</p>
          <code>{command}</code>
          <button className={s.copyCommand} onClick={async () => {
            try {
              await navigator.clipboard.writeText(command);
              setCopyLabel("已复制命令");
            } catch {
              setCopyLabel("请手动复制上方命令");
            }
          }} aria-live="polite">{copyLabel}</button>
        </details>
      )}
      {trace && (
        <details className={s.details}>
          <summary>
            <Glyph name="down" size={15} />
            追踪 ID
          </summary>
          <code>{trace}</code>
        </details>
      )}
      {onFollowUp && report && report.sources.length > 0 && (
        <section className={s.prompts} aria-label="继续探索">
          <h3>继续探索</h3>
          {["有哪些相反的证据或局限？", "把上述观点和依据整理成清单"].map((question) => (
            <button key={question} onClick={() => onFollowUp(question)}>
              <span>{question}</span>
              <Glyph name="add" size={16} />
            </button>
          ))}
        </section>
      )}
    </article>
  );
}
