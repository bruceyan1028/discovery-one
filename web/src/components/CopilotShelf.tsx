import { useId, useMemo, useRef, useState } from "react";
import { relTime, type Article } from "../articles";
import { recentThreads, relatedArticles, searchKey } from "../lib/copilotShelf";
import type { Thread } from "../lib/harness";
import { Glyph } from "./ResearchIcons";
import list from "./ArticleList.module.css";
import s from "./CopilotShelf.module.css";

type Props = {
  threads: Thread[];
  articles: readonly Article[];
  currentId?: string;
  selectedIds: string[];
  onSelect: (id: string) => void;
  onAdd: (item: { signal_id: string; title: string }) => void;
  onPrompt: (question: string) => void;
  prompts: readonly string[];
  local: boolean;
};

const tabs = [
  ["history", "最近对话"],
  ["book", "相关资料"],
  ["chat", "快捷提问"],
] as const;
const pageSize = 6;

export function CopilotShelf({
  threads,
  articles,
  currentId,
  selectedIds,
  onSelect,
  onAdd,
  onPrompt,
  prompts,
  local,
}: Props) {
  const id = useId();
  const search = useRef<HTMLInputElement>(null);
  const [tab, setTab] = useState(0);
  const [query, setQuery] = useState("");
  const [limit, setLimit] = useState(pageSize);
  const key = searchKey(query);
  const related = useMemo(
    () => (tab === 1 ? relatedArticles(articles, currentId) : []),
    [tab, articles, currentId],
  );
  const matches = key ? related.filter(({ text }) => text.includes(key)) : related;
  const recent = tab === 0 ? recentThreads(threads, key) : [];
  const noHistory = tab === 0 && !threads.length;
  const questions = prompts.filter((question) => searchKey(question).includes(key));
  const placeholder =
    tab === 1 ? (local ? "搜索本地资料" : "搜索资料") : tab === 2 ? "搜索快捷提问" : "搜索对话";
  const full = selectedIds.length >= 3;

  function filter(value: string) {
    setQuery(value);
    setLimit(pageSize);
  }

  function selectTab(index: number) {
    if (tab === index) return;
    setTab(index);
    filter("");
  }

  return (
    <section className={s.shelf} aria-label="Copilot 助手">
      <div role="tablist" aria-label="对话与资料" className={s.tabs}>
        {tabs.map(([icon, label], index) => (
          <button
            key={icon}
            id={id + icon}
            type="button"
            role="tab"
            aria-selected={index === tab}
            aria-controls={id + "panel"}
            tabIndex={index === tab ? 0 : -1}
            onClick={() => selectTab(index)}
            onKeyDown={(event) => {
              let next;
              switch (event.key) {
                case "ArrowRight":
                  next = (index + 1) % tabs.length;
                  break;
                case "ArrowLeft":
                  next = (index + tabs.length - 1) % tabs.length;
                  break;
                case "Home":
                  next = 0;
                  break;
                case "End":
                  next = tabs.length - 1;
                  break;
                default:
                  return;
              }
              event.preventDefault();
              selectTab(next);
              document.getElementById(id + tabs[next][0])?.focus();
            }}
          >
            <Glyph name={icon} size={15} />
            {label}
          </button>
        ))}
      </div>
      <div className={s.body} role="tabpanel" id={id + "panel"} aria-labelledby={id + tabs[tab][0]}>
        <div className={s.search}>
          <Glyph name="search" size={16} />
          <input
            ref={search}
            aria-label={placeholder}
            placeholder={placeholder}
            value={query}
            onChange={(event) => filter(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Escape" && query && !event.nativeEvent.isComposing) {
                event.stopPropagation();
                event.preventDefault();
                filter("");
              }
            }}
          />
          {query && (
            <button
              type="button"
              aria-label="清空搜索"
              onClick={() => {
                filter("");
                search.current?.focus();
              }}
            >
              <Glyph name="close" size={15} />
            </button>
          )}
        </div>

        {tab === 0 && (!noHistory || key) && (
          <>
            {recent.length === 0 && <div className={s.hint}>没有匹配的对话</div>}
            {recent.map(({ id, turns }) => (
              <button
                className={s.row}
                type="button"
                key={id}
                title={turns[0].question}
                onClick={() => onSelect(id)}
              >
                <Glyph name="chat" size={16} />
                <span className={s.title}>{turns[0].question}</span>
                <span className={s.count}>{turns.length} 轮</span>
              </button>
            ))}
          </>
        )}
        {tab === 1 && (
          <>
            <div className={s.hint} role="status">
              {!matches.length
                ? key
                  ? "没有匹配的资料"
                  : "暂无可用资料"
                : full
                  ? "已添加 3 篇，移除一篇后可继续添加"
                  : "添加到上下文 · " + selectedIds.length + " / 3"}
            </div>
            {matches.slice(0, limit).map(({ article }) => {
              const added = selectedIds.includes(article.id);
              const title = article.title || article.originalTitle || "未命名资料";
              const label = added ? "已添加" : full ? "最多添加 3 篇" : "添加到上下文";
              return (
                <button
                  key={article.id}
                  className={s.row}
                  type="button"
                  disabled={added || full}
                  data-added={added || undefined}
                  title={title}
                  aria-label={label + " · " + title}
                  onClick={() => onAdd({ signal_id: article.id, title })}
                >
                  <span className={s.article}>
                    <span className={s.title}>{title}</span>
                    <span className={list.meta}>
                      <span className={list.source}>
                        {currentId === article.id && "当前阅读 · "}
                        {article.source}
                      </span>
                      <span className={list.ago}>{relTime(article.age)}</span>
                    </span>
                  </span>
                  {added ? <span className={s.added}>已添加</span> : <Glyph name="add" size={18} />}
                </button>
              );
            })}
            {matches.length > limit && (
              <button type="button" className={s.more} onClick={() => setLimit(limit + pageSize)}>
                显示更多 <Glyph name="down" size={14} />
              </button>
            )}
          </>
        )}
        {(tab === 2 || (noHistory && !key)) && (
          <>
            {noHistory && !key && (
              <div className={s.hint}>{questions.length ? "还没有对话，试试这些问题" : "还没有对话"}</div>
            )}
            {!questions.length && (!noHistory || key) && (
              <div className={s.hint}>{key ? "没有匹配的问题" : "暂无快捷提问"}</div>
            )}
            {questions.map((question) => (
              <button
                className={s.row}
                type="button"
                key={question}
                title="填入输入框"
                onClick={() => onPrompt(question)}
              >
                <span className={s.question}>{question}</span>
                <Glyph name="arrow" size={16} />
              </button>
            ))}
          </>
        )}
      </div>
    </section>
  );
}
