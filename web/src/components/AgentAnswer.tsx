import { useState, type ReactNode } from "react";
import type { Root, ElementContent, Element } from "hast";
import type { Citation } from "../lib/harness";
import Markdown from "react-markdown";
import remarkGfm from "remark-gfm";
import s from "./ResearchPanel.module.css";

// Render a deliberately small, declarative chart format. Unknown blocks remain source.
function chart(source: string) {
  if (source.length > 8000) return;
  try {
    const { title, bars } = JSON.parse(source);
    if (typeof title !== "string" || !Array.isArray(bars) || !bars.length || bars.length > 24 ||
        !bars.every((bar) => Array.isArray(bar) && bar.length === 2 &&
          typeof bar[0] === "string" && Number.isFinite(bar[1]) && bar[1] >= 0)) return;
    const max = Math.max(...bars.map(([, value]) => value)) || 1;
    return (
      <figure className={s.chart}>
        <figcaption>{title}</figcaption>
        {bars.map(([label, value], i) => (
          <div key={i}>
            <span>{label}</span>
            <meter aria-label={label} min={0} max={max} value={value} />
            <span>{value}</span>
          </div>
        ))}
      </figure>
    );
  } catch {
    return;
  }
}

// Resolve only plain-text references. Leave code, existing links and unknown IDs alone.
function sourceLinks(sources: Citation[]) {
  function visit(parent: Root | Element) {
    for (const child of parent.children) {
      if (child.type !== "element" || ["code", "pre", "a"].includes(child.tagName)) continue;
      visit(child);
      child.children = child.children.flatMap((node): ElementContent[] => {
        if (node.type !== "text") return [node];
        return node.value.split(/(\[\d+\])/).map((value): ElementContent => {
          const ref = sources.find((item) => value === "[" + item.id + "]");
          if (!ref) return { type: "text", value };
          return {
            type: "element", tagName: "a", properties: {
              href: ref.url, title: ref.title, className: [s.reference],
            },
            children: [{ type: "text", value: (ref.source || "来源") + " " + ref.id }],
          };
        });
      });
    }
  }
  return () => visit;
}

function CodeBlock({ language, value, children }: { language: string; value: string; children: ReactNode }) {
  const [label, setLabel] = useState("复制代码");
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setLabel("已复制");
    } catch {
      setLabel("请手动复制");
    }
    window.setTimeout(() => setLabel("复制代码"), 2000);
  }
  return <div className={s.codeBlock}>
    <div><span>{language || "文本"}</span><button onClick={copy}>{label}</button></div>
    <pre>{children}</pre>
  </div>;
}

export function AgentAnswer({ text, citations = [], showReferences = true }: {
  text: string; citations?: Citation[]; showReferences?: boolean;
}) {
  const sources = citations.filter((item) => /^https?:\/\//i.test(item.url));
  return (
    <div className={s.agentAnswer}>
      <Markdown skipHtml rehypePlugins={[sourceLinks(sources)]} remarkPlugins={[remarkGfm]} components={{
        img: ({ alt }) => <span>〔图片未加载 · {alt}〕</span>,
        a: ({ href, children, title, className }) => href && /^https?:\/\//i.test(href)
          ? <a className={className} title={title || href} href={href} target="_blank" rel="noopener noreferrer">{children}</a>
          : <span>{children}</span>,
        pre: ({ node, children }) => {
          const code = node?.children[0];
          if (code?.type === "element" && code.tagName === "code" &&
              String(code.properties.className) === "language-chart" && code.children[0]?.type === "text") {
            const figure = chart(code.children[0].value);
            if (figure) return figure;
          }
          if (code?.type !== "element" || code.children[0]?.type !== "text") return <pre>{children}</pre>;
          return <CodeBlock language={String(code.properties.className ?? "").replace(/^language-/, "")}
            value={code.children[0].value}>{children}</CodeBlock>;
        },
      }}>{text}</Markdown>
      {showReferences && sources.length > 0 && <details className={s.references}>
        <summary>本轮资料 · {sources.length}</summary>
        {sources.map((item) => <a key={item.id} href={item.url} target="_blank" rel="noopener noreferrer">
          <small>{item.id} · {item.source}</small>{item.title} ↗
        </a>)}
      </details>}
      <details className={s.raw}><summary>查看回答原文</summary><pre>{text}</pre></details>
    </div>
  );
}
