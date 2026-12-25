import { useRef, useState } from "react";
import type { Note } from "../../readerContent";
import r from "../Reader.module.css";
import { AiSummary } from "./AiSummary";
import { mediaUrl, safeUrl } from "./essayUrl";
import s from "./ReaderViews.module.css";

function Gallery({ images, title }: { images: string[]; title: string }) {
  const [index, setIndex] = useState(0);
  const [failed, setFailed] = useState<string>();
  const start = useRef<number | null>(null);
  const count = images.length;
  const selected = images[index];
  if (!selected) return null;
  const move = (delta: number) => setIndex((i) => (i + delta + count) % count);
  return (
    <div
      className={s.gallery} role="group" aria-label="笔记图片"
      tabIndex={count > 1 ? 0 : undefined}
      onKeyDown={(e) => {
        if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
        e.preventDefault();
        e.stopPropagation();
        move(e.key === "ArrowLeft" ? -1 : 1);
      }}
      onTouchStart={(e) => { start.current = e.touches.length === 1 ? e.touches[0].clientX : null; }}
      onTouchEnd={(e) => {
        if (start.current === null) return;
        const dx = e.changedTouches[0].clientX - start.current;
        if (Math.abs(dx) > 50) move(dx > 0 ? -1 : 1);
        start.current = null;
      }}
    >
      {failed === selected ? (
        <p className={s.hint} role="status">图片暂时无法加载，可到小红书查看原图。</p>
      ) : (
        <a href={selected} target="_blank" rel="noopener noreferrer" className={s.shot} title="打开原图">
          <img key={selected} src={selected} alt={`${title} · 第 ${index + 1} 张`} referrerPolicy="no-referrer"
            onError={() => setFailed(selected)} />
        </a>
      )}
      {count > 1 && (
        <div className={s.galleryNav}>
          <button type="button" aria-label="上一张图片" onClick={() => move(-1)}>‹</button>
          <span aria-live="polite" aria-atomic="true">{index + 1} / {count}</span>
          <button type="button" aria-label="下一张图片" onClick={() => move(1)}>›</button>
        </div>
      )}
    </div>
  );
}

type Props = { v: Note; href?: string | null; loading: boolean; unavailable: boolean };

export function NoteView({ v, href, loading, unavailable }: Props) {
  const [videoFailed, setVideoFailed] = useState(false);
  const [avatarFailed, setAvatarFailed] = useState(false);
  const avatar = mediaUrl(v.avatarSrc);
  const note = safeUrl(href);
  const images = (v.images ?? []).map(mediaUrl).filter((src): src is string => !!src);
  const poster = mediaUrl(v.video?.poster) ?? images[0];
  const media = mediaUrl(v.video?.src);
  const src = media === note ? undefined : media;
  const stats = [[v.likes, "赞"], [v.saves, "收藏"], [v.comments, "评论"], [v.shares, "分享"]].filter(([n]) => !!n);
  const label = v.video ? "视频笔记" : images.length ? "图文笔记" : "笔记";

  return (
    <div className={s.community} aria-busy={loading}>
      <div className={s.bylineRow}>
        {avatar && !avatarFailed ? (
          <img className={s.bigAvatar} src={avatar} referrerPolicy="no-referrer" alt="" onError={() => setAvatarFailed(true)} />
        ) : <span className={s.bigAvatar} aria-hidden>{Array.from(v.author)[0]}</span>}
        <div>
          <div className={s.sourceName}>{v.author}</div>
          <div className={s.sourceMeta}>{[label, v.ago].filter(Boolean).join(" · ")}</div>
        </div>
        {note && <a className={s.noteLink} href={note} target="_blank" rel="noopener noreferrer">在小红书打开 ↗</a>}
      </div>
      {v.titleZh && <h1 className={r.title}>{v.titleZh}</h1>}
      {loading ? <p className={s.hint} role="status">正在加载笔记…</p> : (
        <>
          {unavailable && <p className={s.hint} role="status">暂时无法加载完整笔记，可前往小红书阅读。</p>}
          <AiSummary ai={v.ai} />
          {src && !videoFailed ? (
            <video className={s.noteVideo} src={src} poster={poster} controls playsInline preload="metadata"
              aria-label={v.titleZh || "小红书视频"} onError={() => setVideoFailed(true)} />
          ) : (
            <>
              <Gallery images={images.length ? images : poster ? [poster] : []} title={v.titleZh || "笔记配图"} />
              {v.video && <p className={s.hint} role="status">
                视频暂时无法在这里播放。{note && <a href={note} target="_blank" rel="noopener noreferrer">前往小红书观看 ↗</a>}
              </p>}
            </>
          )}
          {v.caption && <p className={s.caption}>{v.caption}</p>}
          {v.tags.length > 0 && <div className={s.tags}>{v.tags.map((t) => <i key={t}>#{t}</i>)}</div>}
          {stats.length > 0 && <div className={s.noteStats}>
            {stats.map(([n, name]) => <span key={name}><b>{n}</b> {name}</span>)}
          </div>}
        </>
      )}
    </div>
  );
}
