import type { Block } from "../../readerContent";

const hasUnsafeChar = (value: string) => /[\\\p{Cc}]/u.test(value);

/** Reader snapshots may be older than the extractor's URL validation. */
export function safeUrl(raw?: string | null): string | undefined {
  if (typeof raw !== "string" || hasUnsafeChar(raw) || !/^https?:\/\/[^/]/i.test(raw)) return;
  try {
    const url = new URL(raw);
    if (!url.username && !url.password) return url.href;
  } catch {
    // A broken link still has readable text.
  }
}

/** Static snapshots may also have a local copy of an image or media file. */
export function mediaUrl(raw?: string | null): string | undefined {
  if (typeof raw === "string" && !hasUnsafeChar(raw) && /^(?:\/(?!\/)|(?:\.\/)?(?:media|logos)\/)/.test(raw)) {
    return raw;
  }
  return safeUrl(raw);
}

type VideoSource = { label: string; href: string; embed?: string };

/** Only a validated ID can enter an iframe URL. Never load the article's raw iframe. */
export function videoSource(block: Extract<Block, { t: "video" }>): VideoSource | undefined {
  if (block.provider === "file") {
    const href = mediaUrl(block.src);
    if (href && /\.(?:mp4|webm)$/i.test(href.split(/[?#]/, 1)[0])) return { label: "视频", href };
    return;
  }
  const id = block.videoId;
  if (typeof id !== "string") return;
  if (block.provider === "youtube" && /^[A-Za-z0-9_-]{11}$/.test(id)) {
    return {
      label: "YouTube",
      href: "https://www.youtube.com/watch?v=" + id,
      embed: "https://www.youtube-nocookie.com/embed/" + id + "?autoplay=1&playsinline=1&rel=0",
    };
  }
  if (block.provider === "bilibili" && /^(?:BV[a-zA-Z0-9]{10}|av\d{1,16})$/.test(id)) {
    const page = block.page ?? 1;
    const part = Number.isInteger(page) && page >= 1 && page <= 9999 ? page : 1;
    const query = id.startsWith("BV") ? "bvid=" + id : "aid=" + id.slice(2);
    return {
      label: "哔哩哔哩",
      href: "https://www.bilibili.com/video/" + id + "?p=" + part,
      embed: "https://player.bilibili.com/player.html?" + query + "&page=" + part + "&autoplay=1",
    };
  }
}
