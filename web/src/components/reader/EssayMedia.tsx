import { useRef, useState } from "react";
import type { Block } from "../../readerContent";
import r from "../Reader.module.css";
import { mediaUrl, videoSource } from "./essayUrl";
import s from "./EssayView.module.css";
import views from "./ReaderViews.module.css";

function Unavailable({ kind, href }: { kind: string; href?: string }) {
  return (
    <div role="status" className={s.unavailable}>
      {kind}暂时无法加载
      {href && <a href={href} target="_blank" rel="noopener noreferrer">查看原文</a>}
    </div>
  );
}

export function ArticleImage({ block, href }: { block: Extract<Block, { t: "img" }>; href?: string }) {
  const [failed, setFailed] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const src = mediaUrl(block.src);
  const caption = typeof block.caption === "string" ? block.caption : "";
  const description = typeof block.alt === "string" ? block.alt : "";
  const alt = description || caption || "文章配图";
  const label = caption || ((!src || failed) && description);
  return (
    <figure className={r.docFigure}>
      {src && !failed ? (
        <>
          <button
            type="button"
            className={s.preview}
            aria-label={`放大图片 · ${alt}`}
            aria-haspopup="dialog"
            onClick={() => {
              setExpanded(true);
              dialog.current?.showModal();
            }}
          >
            <img src={src} alt={alt} loading="lazy" decoding="async" referrerPolicy="no-referrer" onError={() => setFailed(true)} />
          </button>
          <dialog ref={dialog} className={s.lightbox} aria-label={alt} onClose={() => setExpanded(false)}>
            <button type="button" aria-label="关闭大图" onClick={() => dialog.current?.close()}>
              <span aria-hidden>×</span>
              {expanded && <img src={src} alt={alt} referrerPolicy="no-referrer" onError={() => setFailed(true)} />}
            </button>
          </dialog>
        </>
      ) : (
        <Unavailable kind="图片" href={href} />
      )}
      {label && <figcaption>{label}</figcaption>}
    </figure>
  );
}

type VideoProps = {
  block: Extract<Block, { t: "video" }>;
  href?: string;
  active: boolean;
  position: string;
  activate: (active: boolean) => void;
};

export function ArticleVideo({ block, href, active, activate, position }: VideoProps) {
  const source = videoSource(block);
  const [posterFailed, setPosterFailed] = useState(false);
  const [failed, setFailed] = useState(false);
  const poster = !posterFailed && mediaUrl(block.poster);
  if (!source) return <Unavailable kind="视频" href={href} />;
  const caption = typeof block.caption === "string" ? block.caption : "";
  const label = position ? `${source.label} ${position}` : source.label;
  const title = caption || label;
  const origin = source.embed ? source.href : href || source.href;
  return (
    <figure className={views.pFig}>
      <div className={`${views.player} ${s.video}`}>
        {!active ? (
          <button
            type="button"
            className={views.playZone}
            aria-label={`播放视频 · ${title}`}
            onClick={() => {
              setFailed(false);
              activate(true);
            }}
          >
            {poster && <img src={poster} alt="" loading="lazy" referrerPolicy="no-referrer" onError={() => setPosterFailed(true)} />}
            <span className={views.playBtn}>
              <svg width="24" height="24" viewBox="0 0 24 24" fill="currentColor" aria-hidden>
                <path d="M8 4.8v14.4a1 1 0 0 0 1.5.87l11-7.2a1 1 0 0 0 0-1.74l-11-7.2A1 1 0 0 0 8 4.8z" />
              </svg>
            </span>
            <span className={views.ytBadge}>{label}</span>
          </button>
        ) : failed ? (
          <div role="status" className={s.videoFailure}>视频暂时无法播放</div>
        ) : source.embed ? (
          <iframe
            src={source.embed}
            title={title}
            className={views.embed}
            referrerPolicy="strict-origin-when-cross-origin"
            allow="autoplay; encrypted-media; picture-in-picture"
            allowFullScreen
            onError={() => setFailed(true)}
          />
        ) : (
          <video
            className={views.embed}
            aria-label={title}
            src={source.href}
            controls
            playsInline
            autoPlay
            onError={() => setFailed(true)}
          />
        )}
      </div>
      <figcaption className={s.videoCaption}>
        {caption && <span>{caption}</span>}
        <a href={origin} target="_blank" rel="noreferrer noopener">
          {source.embed ? `在${source.label}打开` : href ? "查看原文" : "打开视频文件"}
        </a>
        {active && <button type="button" onClick={() => activate(false)}>关闭播放器</button>}
      </figcaption>
    </figure>
  );
}
