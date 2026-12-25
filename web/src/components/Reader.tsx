import { readerTask } from "../lib/pages";
const INTERNAL_API = import.meta.env.MODE === "pages" ? "/disabled" : "/api/" + String.fromCharCode(119, 111, 114, 107, 98, 101, 110, 99, 104);
import { apiPost } from "../lib/api";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import {
  currentEssay, essayBodyLength, findArticle, hasLiveArticle, liveView, needsViewCheck, originalHref, registerView,
} from "../library";
import { buildView, type View } from "../readerContent";
import { LANG_LABEL, loadReaderLang, saveReaderLang, type ReaderLang } from "../lib/readerLang";
import { essayReading } from "../lib/essayReading";

import { mediaUrl, safeUrl } from "./reader/essayUrl";
import { EssayView } from "./reader/EssayView";
import { HnView } from "./reader/HnView";
import { NoteView } from "./reader/NoteView";
import { PaperView } from "./reader/PaperView";
import { PodcastView } from "./reader/PodcastView";
import { ThreadView } from "./reader/ThreadView";
import { VideoView } from "./reader/VideoView";
import s from "./Reader.module.css";

const SCALE_KEY = "discovery-one-reader-scale";

/** the small label under the brand, by kind */
const KIND_LABEL: Record<View["kind"], string> = {
  essay: "Discovery One Journal",
  paper: "Paper",
  video: "Video",
  podcast: "Podcast",
  thread: "Thread",
  hn: "Hacker News",
  note: "小红书",
};

/** optional back control, shown at the left of the reader's top bar */
export type ReaderBack = { label: string; onClick: () => void };

/** The reader: one paper card whose layout follows the selected item's kind */
export function Reader({ id, back }: { id: string; back?: ReaderBack }) {
  const article = findArticle(id);
  const [settled, setSettled] = useState<{ id: string } | null>(null);
  const live = hasLiveArticle(id);
  const cached = liveView(id);
  const isArticle = article.cat === "article" || article.cat === "wechat";
  useEffect(() => {
    if (!live || !needsViewCheck(id, isArticle)) return;
    const controller = new AbortController();
    const load = async () => {
      const key = encodeURIComponent(id);
      const urls = [import.meta.env.MODE === "pages" ? `./data/live-views/${key}.json` : `${INTERNAL_API}/data/live-view/${key}`];
      let candidate: View | undefined;
      for (const url of urls) {
        if (controller.signal.aborted) return;
        try {
          const response = await fetch(url, { signal: controller.signal, cache: "no-cache" });
          if (!response.ok) continue;
          const data = await response.json();
          const view = data?.view;
          if (controller.signal.aborted) return;
          const returnedId = data?.id ?? data?.signal_id;
          if (returnedId && returnedId !== id) continue;
          if (!Object.hasOwn(KIND_LABEL, view?.kind) || !Array.isArray(view?.toc)) continue;
          if (view.toc.some((entry: View["toc"][number]) =>
            typeof entry?.id !== "string" || typeof entry.label !== "string" || typeof entry.num !== "string"
          )) continue;
          if (view.kind === "essay") {
            if (!Array.isArray(view.blocks)) continue;
            view.readerRev ??= data.readerRev;
            view.readerSource ??= data.readerSource;
          }
          // Old APIs and static mirrors can coexist with the upgraded backend.
          // Keep a legacy response only as a last resort for cards with no body.
          if (cached && view.kind !== "essay") continue;
          if (isArticle && view.kind === "essay" && !currentEssay(view, cached ?? candidate)) {
            if (!cached && (!candidate || (candidate.kind === "essay" && !essayBodyLength(candidate)))) candidate = view;
            continue;
          }
          candidate = view;
          break;
        } catch {
          // Static hosting may answer an API request with index.html.
        }
      }
      if (controller.signal.aborted) return;
      registerView(id, candidate);
      setSettled({ id });
    };
    void load();
    return () => controller.abort();
  }, [id, live, isArticle, cached]);
  // Use the same normalization on first open and on subsequent visits.
  const view = buildView(article);
  const v = live && !cached && view.kind === "essay"
    ? { ...view, note: settled?.id === id ? "暂时无法获取正文，可前往来源网站阅读。" : "正在加载正文…" }
    : view;
  return (
    <ReaderBody
      key={v.kind + article.id}
      v={v}
      aid={article.id}
      loading={live && !cached && settled?.id !== id}
      unavailable={live && !cached && settled?.id === id}
      back={back}
      href={safeUrl(originalHref(article))}
      logo={mediaUrl(article.logo)}
      source={article.source}
    />
  );
}

function ReaderBody({
  v: original,
  aid,
  loading,
  unavailable,
  back,
  href,
  logo,
  source,
}: {
  v: View;
  aid: string;
  loading: boolean;
  unavailable: boolean;
  back?: ReaderBack;
  href?: string | null;
  logo?: string | null;
  source?: string;
}) {
  const scroll = useRef<HTMLDivElement>(null);
  const bar = useRef<HTMLDivElement>(null);
  const pct = useRef<HTMLSpanElement>(null);
  const langScope = original.kind === "hn" ? "hn" : undefined;
  const [lang, setLang] = useState<ReaderLang>(() => loadReaderLang(original.kind === "essay" ? "zh" : "both", langScope));
  const reading = useMemo(() => original.kind === "essay" ? essayReading(original, lang) : null, [original, lang]);
  const v = reading?.view ?? original;
  const [active, setActive] = useState<string>(v.toc[0]?.id ?? "");
  const [tocOpen, setTocOpen] = useState(false);
  const jump = useRef<{ heading: HTMLElement; until: number } | null>(null);
  const langLabel = lang === "zh" && reading?.alternate ? reading.alternate : LANG_LABEL[lang];
  const hasZh = reading?.alternate ||
    (v.kind === "paper" && Array.isArray(v.body) && v.body.some((b) => b && typeof b === "object" &&
      (("text_zh" in b && b.text_zh) || ("title_zh" in b && b.title_zh))));
  const anchor = useRef<{ block: Element; top: number; within?: { line: number; fraction: number; lang: string } } | null>(null);
  const rememberBlock = () => {
    const el = scroll.current;
    if (!el || (v.kind !== "essay" && v.kind !== "hn") || el.scrollTop < 1) return;
    const line = el.getBoundingClientRect().top + 100;
    const blocks = v.kind === "hn" ? "[data-hn-pair]" : `.${s.body} > *`;
    for (const block of el.querySelectorAll(blocks)) {
      const bounds = block.getBoundingClientRect();
      if (bounds.bottom <= line) continue;
      anchor.current = { block, top: bounds.top };
      if (v.kind === "hn" && bounds.top <= line) {
        // A long pair can shrink past the current reading line when one language disappears.
        for (const span of block.querySelectorAll("span[lang]")) {
          const rect = span.getBoundingClientRect();
          if (rect.bottom <= line || !rect.height) continue;
          anchor.current.within = {
            line, fraction: Math.max(0, (line - rect.top) / rect.height), lang: span.getAttribute("lang") ?? "",
          };
          break;
        }
      }
      break;
    }
  };
  const changeLang = (next: ReaderLang) => {
    if (lang === next) return;
    rememberBlock();
    saveReaderLang(next, langScope);
    setLang(next);
  };
  const [scale, setScale] = useState(() => {
    try {
      const x = Number(localStorage.getItem(SCALE_KEY));
      return x >= 0.85 && x <= 1.3 ? x : 1;
    } catch {
      return 1;
    }
  });

  // Preserve the same DOM block even when two paragraphs contain identical text.
  useLayoutEffect(() => {
    const el = scroll.current;
    const saved = anchor.current;
    anchor.current = null;
    if (el && saved && el.contains(saved.block)) {
      let delta = saved.block.getBoundingClientRect().top - saved.top;
      if (saved.within) {
        const { line, fraction, lang } = saved.within;
        const span = Array.from(saved.block.querySelectorAll("span[lang]")).find(s => s.getAttribute("lang") === lang);
        const rect = (span ?? saved.block).getBoundingClientRect();
        delta = rect.top + rect.height * fraction - line;
      }
      el.scrollBy({ top: delta, behavior: "instant" });
    }
  }, [lang, scale]);

  // the progress line, the "n% read" figure and the section in view all follow the scroll container
  useEffect(() => {
    const el = scroll.current;
    if (!el) return;
    let raf = 0;
    const update = () => {
      raf = 0;
      const max = el.scrollHeight - el.clientHeight;
      const k = max > 0 ? Math.min(1, Math.max(0, el.scrollTop / max)) : 0;
      if (bar.current) bar.current.style.width = (k * 100).toFixed(2) + "%";
      if (pct.current) pct.current.textContent = Math.round(k * 100) + "%";

      const top = el.getBoundingClientRect().top;
      let cur = v.toc[0]?.id ?? "";
      for (const t of v.toc) {
        const h = document.getElementById(t.id);
        if (h && h.getBoundingClientRect().top - top <= 120) cur = t.id;
      }
      setActive((prev) => (prev === cur ? prev : cur));
    };
    // Images crossed during a long jump can finish loading after the browser
    // computed the destination. Re-align once scrolling settles, until the
    // reader takes control or the short window for lazy layout changes ends.
    let settle = 0;
    const cancelJump = () => {
      jump.current = null;
      window.clearTimeout(settle);
    };
    const onScroll = () => {
      if (!raf) raf = requestAnimationFrame(update);
      if (!jump.current) return;
      window.clearTimeout(settle);
      settle = window.setTimeout(() => {
        const target = jump.current;
        if (!target || performance.now() > target.until || !el.contains(target.heading)) {
          cancelJump();
          return;
        }
        const top = target.heading.getBoundingClientRect().top - el.getBoundingClientRect().top;
        const margin = parseFloat(getComputedStyle(target.heading).scrollMarginTop) || 0;
        if (Math.abs(top - margin) > 2) target.heading.scrollIntoView({ behavior: "instant", block: "start" });
      }, 130);
    };
    // Lazy media can move headings and change the scroll range without a scroll event.
    const observer = new ResizeObserver(onScroll);
    const paper = el.querySelector("article");
    if (paper) observer.observe(paper);
    observer.observe(el);
    el.addEventListener("scroll", onScroll, { passive: true });
    const inputs = ["pointerdown", "wheel", "touchstart", "keydown"];
    for (const event of inputs) window.addEventListener(event, cancelJump, { capture: true, passive: true });
    update();
    return () => {
      cancelJump();
      for (const event of inputs) window.removeEventListener(event, cancelJump, true);
      observer.disconnect();
      el.removeEventListener("scroll", onScroll);
      if (raf) cancelAnimationFrame(raf);
    };
  }, [v.toc]);

  useEffect(() => {
    try {
      localStorage.setItem(SCALE_KEY, String(scale));
    } catch {
      /* storage blocked: the size just lasts for this visit */
    }
  }, [scale]);

  const step = (d: number) => {
    rememberBlock();
    setScale((x) => Math.min(1.3, Math.max(0.85, Math.round((x + d) * 100) / 100)));
  };

  const showToc = tocOpen && v.toc.length > 0;
  const toggleToc = () => setTocOpen((open) => !open);

  const [personal, setPersonal] = useState("");
  const [pending, setPending] = useState(false);
  async function readWith(task: string) {
    setPending(true);
    setPersonal("正在读取…");
    try {
      if (import.meta.env.MODE === "pages") {
        setPersonal(await readerTask(task,findArticle(aid)));
        return;
      }
      const response = await apiPost<{text:string}>("/api/reader/" + task, { id: aid });
      setPersonal(response.text || "未获得内容");
    } catch (e) { setPersonal(e instanceof Error ? e.message : "读取失败"); }
    finally { setPending(false); }
  }
  const personalTools = (
    <details className={s.personal}>
      <summary>个人阅读工具</summary>
      <div>
        <button type="button" disabled={pending || import.meta.env.MODE==="pages"} onClick={() => void readWith("original")}>读取原文</button>
        <button type="button" disabled={pending} onClick={() => void readWith("summary")}>AI 摘要</button>
        {v.kind !== "hn" && <button type="button" disabled={pending} onClick={() => void readWith("translate")}>翻译</button>}
      </div>
      <small>{import.meta.env.MODE==="pages" ? "原文服务未连接。摘要和翻译会发送标题与简介给所选模型。" : v.kind === "hn"
        ? "中英对照由站点翻译服务处理公开投稿和讨论摘录，不使用个人密钥。AI 摘要会发送标题与简介给账号所选模型。"
        : "原文由个人 X、YouTube 或 Jina 接口读取。摘要和翻译会发送标题与简介给账号所选模型。"}</small>
      {personal && <p role="status">{personal}</p>}
    </details>
  );
  return (
    <section className={s.reader} aria-label="Article reader" data-back={back ? "true" : undefined}>
      <div className={s.progress} ref={bar} />
      <header className={s.bar}>
        {v.toc.length > 0 && (
          <nav className={s.tocNav} aria-label="全文导航">
            <button
              type="button"
              className={tocOpen ? `${s.tocPill} ${s.tocPillOn}` : s.tocPill}
              aria-expanded={tocOpen}
              aria-label="目录"
              aria-controls="reader-toc"
              onClick={toggleToc}
            >
              <svg width="12" height="12" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" aria-hidden>
                <path d="M7.5 5.5h9M7.5 10h9M7.5 14.5h9M3.8 5.5h.01M3.8 10h.01M3.8 14.5h.01" />
              </svg>
              <span>目录</span>
            </button>
            {showToc && (
              <div className={s.tocPanel} id="reader-toc">
                <div className={s.tocPanelHead}>
                  <span>全文导航</span>
                  <button type="button" className={s.tocClose} aria-label="收起目录" onClick={toggleToc}>
                    ×
                  </button>
                </div>
                <ol className={s.tocList}>
                  {v.toc.map((t) => (
                    <li key={t.id}>
                      <button
                        type="button"
                        className={t.id === active ? `${s.tocItem} ${s.tocItemOn}` : s.tocItem}
                        aria-current={t.id === active ? "true" : undefined}
                        onClick={() => {
                          const heading = document.getElementById(t.id);
                          if (heading && v.kind === "essay") {
                            jump.current = { heading, until: performance.now() + 3000 };
                          }
                          heading?.scrollIntoView({
                            behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
                            block: "start",
                          });
                          setTocOpen(false);
                        }}
                      >
                        <em>{t.num}</em>
                        <span>{t.label}</span>
                      </button>
                    </li>
                  ))}
                </ol>
              </div>
            )}
          </nav>
        )}
        <span className={s.barLeft}>
          {back && (
            <button type="button" className={s.back} onClick={back.onClick} aria-label={back.label}>
              <svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                <path d="M11.5 4.5 6 10l5.5 5.5M6 10h10" />
              </svg>
              <span>{back.label}</span>
            </button>
          )}
          {href ? (
            <a
              className={s.srcJump}
              href={href}
              target="_blank"
              rel="noreferrer noopener"
              title={`打开 ${source || "原文"} 原文`}
            >
              <span className={s.srcTile}>
                {logo ? <img src={logo} alt="" /> : <i />}
              </span>
              {source && <span className={s.srcName}>{source}</span>}
            </a>
          ) : (
            <span className={s.srcJump}>
              <span className={s.srcTile}>{logo ? <img src={logo} alt="" /> : <i />}</span>
              {source && <span className={s.srcName}>{source}</span>}
            </span>
          )}
          <span className={s.brand}>
            <i />
            {KIND_LABEL[v.kind]}
          </span>
        </span>
        <span className={s.tools}>
          <span className={s.pct} ref={pct}>
            0%
          </span>
          <span className={s.hint}>read</span>
          <span className={s.sep} />
          {v.kind === "hn" && (v.canTranslate || v.translations || (v.titleZh && v.titleZh !== v.ask)) && (
            <div className={s.hnModes} role="group" aria-label="Hacker News 阅读语言">
              {(["both", "zh", "orig"] as const).map(mode => (
                <button type="button" key={mode} aria-pressed={lang === mode} onClick={() => changeLang(mode)}>
                  {LANG_LABEL[mode]}
                </button>
              ))}
            </div>
          )}
          {hasZh && (
            <button
              type="button"
              className={s.size}
              aria-label={`语言显示：${langLabel}（点击切换）`}
              title={reading?.alternate === "AI 解读" ? "AI 解读 / 原文 / 对照" : "译文 / 原文 / 对照"}
              onClick={() => changeLang(lang === "both" ? "zh" : lang === "zh" ? "orig" : "both")}
            >
              {langLabel}
            </button>
          )}
          <button
            type="button"
            className={s.size}
            aria-label="Decrease text size"
            title="Smaller text"
            onClick={() => step(-0.05)}
            disabled={scale <= 0.85}
          >
            A−
          </button>
          <button
            type="button"
            className={s.size}
            aria-label="Increase text size"
            title="Larger text"
            onClick={() => step(0.05)}
            disabled={scale >= 1.3}
          >
            A+
          </button>
        </span>
      </header>
      <div className={s.scroll} ref={scroll}>
        <div className={s.paper}>

          {v.kind !== "hn" && personalTools}
          <article className={s.article} style={{ "--scale": scale } as CSSProperties}>
            {v.kind === "essay" && <EssayView v={v} lang={lang} href={href} commentary={reading?.commentary} />}
            {v.kind === "paper" && <PaperView v={v} lang={lang} />}
            {v.kind === "video" && <VideoView v={v} id={aid} />}
            {v.kind === "podcast" && <PodcastView v={v} id={aid} loading={loading} />}
            {v.kind === "thread" && <ThreadView v={v} />}
            {v.kind === "hn" && <HnView v={v} id={aid} lang={lang} href={href} loading={loading} unavailable={unavailable} />}
            {v.kind === "note" && <NoteView v={v} href={href} loading={loading} unavailable={unavailable} />}
          </article>
          {v.kind === "hn" && personalTools}

        </div>
      </div>
    </section>
  );
}
