import { useEffect, useState } from "react";
import { liveView, registerView } from "../../library";
import type { ReaderLang } from "../../lib/readerLang";
import { readableTitle } from "../../lib/title";
import type { Hn } from "../../readerContent";
import r from "../Reader.module.css";
import { AiSummary } from "./AiSummary";
import { safeUrl } from "./essayUrl";
import s from "./ReaderViews.module.css";

type Props = { v: Hn; id: string; lang: ReaderLang; href?: string | null; loading: boolean; unavailable: boolean };

function useTranslation(id: string, enabled: boolean, saved: Hn["translations"]) {
  const [translations, setTranslations] = useState(saved);
  const [status, setStatus] = useState<"request" | "failed" | "done">("request");
  const pending = enabled && !saved && status === "request";
  useEffect(() => {
    if (import.meta.env.MODE === "pages" || !pending) return;
    let active = true;
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 30000);
    async function load() {
      try {
        const res = await fetch("/api/workbench/data/hn-translation/" + encodeURIComponent(id), {
          cache: "no-store", signal: controller.signal,
        });
        const data = res.ok ? await res.json() : null;
        if (!active) return;
        if (data?.id !== id || !data.translations || typeof data.translations !== "object" ||
          Array.isArray(data.translations) || Object.values(data.translations).some(t => typeof t !== "string") ||
          typeof data.partial !== "boolean") throw new Error();
        setTranslations(old => ({ ...old, ...data.translations }));
        setStatus(data.partial ? "failed" : "done");
        if (!data.partial) {
          const current = liveView(id);
          if (current?.kind === "hn") registerView(id, { ...current, translations: data.translations });
        }
      } catch {
        if (active) setStatus("failed");
      } finally {
        window.clearTimeout(timer);
      }
    }
    void load();
    return () => {
      active = false;
      controller.abort();
      window.clearTimeout(timer);
    };
  }, [id, pending]);
  return { translations: translations ?? saved, failed: status === "failed", pending,
    retry: () => setStatus("request") };
}

function Pair({ text, zh, lang }: { text: string; zh?: string; lang: ReaderLang }) {
  const translated = typeof zh === "string" && zh.trim() !== text.trim() && /\p{Script=Han}/u.test(zh);
  return (
    <>
      {(lang !== "zh" || !translated) && <span lang={/\p{Script=Han}/u.test(text) ? "zh-CN" : "en"}>{text}</span>}
      {lang !== "orig" && translated && <span lang="zh-CN">{zh}</span>}
    </>
  );
}

export function HnView({ v, id, lang = "both", href, loading, unavailable }: Props) {
  const enabled = import.meta.env.MODE !== "pages" && !!v.canTranslate && !loading && !unavailable && lang !== "orig";
  const { translations, pending, failed, retry } = useTranslation(id, enabled, v.translations);
  const stored = v.titleZh && v.titleZh !== v.ask && /\p{Script=Han}/u.test(v.titleZh) ? v.titleZh : "";
  const translated = translations?.[v.ask];
  const title = readableTitle(v.ask, stored || (typeof translated === "string" ? translated : ""));
  const page = safeUrl(v.link) ?? safeUrl(href);
  const discussion = safeUrl(v.discussionUrl) ?? (page?.startsWith("https://news.ycombinator.com/item?") ? page : undefined);
  const external = page && page !== discussion ? page : undefined;
  const meta = [v.by && `由 ${v.by} 投稿`, v.when, [v.points, v.comments].filter(Boolean).join(" · ")].filter(Boolean);

  return (
    <div className={s.community} aria-busy={loading} translate="no">
      {meta.length > 0 && <div className={s.hnHead}>{meta.map((part, i) => <span key={i}>{part}</span>)}</div>}
      <h1 className={r.title} data-hn-pair="">
        <Pair text={v.ask} zh={title} lang={lang} />
      </h1>
      <div className={s.links}>
        {external && <a href={external} target="_blank" rel="noopener noreferrer" title={new URL(external).hostname}>
          阅读原文 <span className={s.hnHost}>{new URL(external).hostname.replace(/^www\./, "")}</span> ↗
        </a>}
        {discussion && <a href={discussion} target="_blank" rel="noopener noreferrer">查看 HN 讨论 ↗</a>}
        {pending && <span className={s.hnProgress} role="status">正在翻译…</span>}
      </div>

      {loading && <p className={s.hint} role="status">正在加载投稿和讨论…</p>}
      {unavailable && <p className={s.hint} role="status">暂时无法加载投稿，可打开原文阅读。</p>}
      {enabled && failed && (
        <p className={s.hnError} role="status">
          {translations && Object.keys(translations).length ? "部分段落暂缺译文，已保留原文。" : "翻译暂不可用，已保留原文。"}
          <button type="button" onClick={retry}>重新翻译</button>
        </p>
      )}
      {v.body.length > 0 && <div className={s.hnBody}>
        {v.body.map((text, i) => (
          <p data-hn-pair="" key={i}><Pair text={text} zh={translations?.[text]} lang={lang} /></p>
        ))}
      </div>}
      <AiSummary ai={v.ai} />
      {v.picks.length > 0 && (
        <section className={s.picks} aria-label="讨论摘录">
          <h2 className={s.anHead}>讨论摘录</h2>
          {v.picks.map((p, i) => (
            <div key={i} className={s.pick}>
              <div className={s.pickWho}>{p.who} {p.ago && <em>{p.ago}</em>}</div>
              {p.text.split("\n\n").map(t => t.trim()).filter(Boolean).map((text, j) => (
                <p data-hn-pair="" key={j}><Pair text={text} zh={translations?.[text]} lang={lang} /></p>
              ))}
            </div>
          ))}
        </section>
      )}
    </div>
  );
}
