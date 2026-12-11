import { useEffect, useRef, useState, type CSSProperties } from "react";
import { findArticle, hasLiveArticle, liveView, originalHref, registerView } from "../library";
import { buildView, type View } from "../readerContent";
import { LANG_LABEL, loadReaderLang, saveReaderLang, type ReaderLang } from "../lib/readerLang";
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
  // live collection items reach the snapshot as cards; their analysis and body
  // are built from the collection record the first time the reader opens one
  const [loaded, setLoaded] = useState<{ id: string; view: View } | null>(null);
  useEffect(() => {
    if (liveView(id) || !hasLiveArticle(id)) return;
    let alive = true;
    const json = (url: string) => fetch(url).then((response) => (response.ok ? response.json() : null));
    // the workbench answers /data/live-view; a static mirror keeps the same
    // payloads as files under data/live-views, so each story still loads on open
    json(`/data/live-view/${encodeURIComponent(id)}`)
      .then((data) => data ?? json(`./data/live-views/${encodeURIComponent(id)}.json`))
      .then((data) => {
        const view = data?.view as View | undefined;
        if (!alive || !view) return;
        registerView(id, view);
        setLoaded({ id, view });
      })
      .catch(() => {
        /* offline: keep the card's own title and summary */
      });
    return () => {
      alive = false;
    };
  }, [id]);
  const v = loaded?.id === id ? loaded.view : buildView(article);
  return (
    <ReaderBody
      key={v.kind + article.id}
      v={v}
      aid={article.id}
      back={back}
      href={originalHref(article)}
      logo={article.logo}
      source={article.source}
    />
  );
}

function ReaderBody({
  v,
  aid,
  back,
  href,
  logo,
  source,
}: {
  v: View;
  aid: string;
  back?: ReaderBack;
  href?: string | null;
  logo?: string | null;
  source?: string;
}) {
  const scroll = useRef<HTMLDivElement>(null);
  const bar = useRef<HTMLDivElement>(null);
  const pct = useRef<HTMLSpanElement>(null);
  const [active, setActive] = useState<string>(v.toc[0]?.id ?? "");
  const [tocOpen, setTocOpen] = useState(false);
  const [lang, setLang] = useState<ReaderLang>(loadReaderLang);
  const hasZh =
    (v.kind === "essay" && v.blocks.some((b) => ("text_zh" in b && b.text_zh) || ("title_zh" in b && b.title_zh))) ||
    (v.kind === "paper" && v.body.some((b) => ("text_zh" in b && b.text_zh) || ("title_zh" in b && b.title_zh)));
  const cycleLang = () => {
    const next: ReaderLang = lang === "both" ? "zh" : lang === "zh" ? "orig" : "both";
    saveReaderLang(next);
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
    const onScroll = () => {
      if (!raf) raf = requestAnimationFrame(update);
    };
    el.addEventListener("scroll", onScroll, { passive: true });
    update();
    return () => {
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

  const step = (d: number) => setScale((x) => Math.min(1.3, Math.max(0.85, Math.round((x + d) * 100) / 100)));

  const showToc = tocOpen && v.toc.length > 0;
  const toggleToc = () => setTocOpen((open) => !open);

  return (
    <section className={s.reader} aria-label="Article reader">
      <div className={s.progress} ref={bar} />
      <div className={s.scroll} ref={scroll}>
        <header className={s.bar}>
          <span className={s.barLeft}>
            {back && (
              <button type="button" className={s.back} onClick={back.onClick} aria-label={`返回${back.label}`}>
                <svg width="13" height="13" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                  <path d="M11.5 4.5 6 10l5.5 5.5M6 10h10" />
                </svg>
                {back.label}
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
            {hasZh && (
              <button
                type="button"
                className={s.size}
                aria-label={`语言显示：${LANG_LABEL[lang]}（点击切换）`}
                title="中英对照 / 仅译文 / 仅原文"
                onClick={cycleLang}
              >
                {LANG_LABEL[lang]}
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

        {v.toc.length > 0 && (
          <nav className={s.tocNav} aria-label="全文导航">
            <button
              type="button"
              className={tocOpen ? `${s.tocPill} ${s.tocPillOn}` : s.tocPill}
              aria-expanded={tocOpen}
              aria-controls="reader-toc"
              onClick={toggleToc}
            >
              <svg width="12" height="12" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" aria-hidden>
                <path d="M7.5 5.5h9M7.5 10h9M7.5 14.5h9M3.8 5.5h.01M3.8 10h.01M3.8 14.5h.01" />
              </svg>
              目录
            </button>
            {showToc && (
              <div className={s.tocPanel} id="reader-toc">
                <header className={s.tocPanelHead}>
                  <span>全文导航</span>
                  <button type="button" className={s.tocClose} aria-label="收起目录" onClick={toggleToc}>
                    ×
                  </button>
                </header>
                <ol className={s.tocList}>
                  {v.toc.map((t) => (
                    <li key={t.id}>
                      <button
                        type="button"
                        className={t.id === active ? `${s.tocItem} ${s.tocItemOn}` : s.tocItem}
                        aria-current={t.id === active ? "true" : undefined}
                        onClick={() => {
                          document.getElementById(t.id)?.scrollIntoView({ behavior: "smooth", block: "start" });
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

        <div className={s.paper}>

          <article className={s.article} style={{ "--scale": scale } as CSSProperties}>
            {v.kind === "essay" && <EssayView v={v} lang={lang} href={href} />}
            {v.kind === "paper" && <PaperView v={v} lang={lang} />}
            {v.kind === "video" && <VideoView v={v} id={aid} />}
            {v.kind === "podcast" && <PodcastView v={v} id={aid} />}
            {v.kind === "thread" && <ThreadView v={v} />}
            {v.kind === "hn" && <HnView v={v} id={aid} />}
            {v.kind === "note" && <NoteView v={v} />}
          </article>

        </div>
      </div>
    </section>
  );
}
