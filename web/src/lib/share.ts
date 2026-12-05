/**
 * Package what is on screen right now into one self-contained HTML file: the live DOM, the compiled CSS, and every
 * same-origin font and logo turned into a data URI. No scripts come along, so the file opens anywhere as a snapshot.
 */
const blobToDataUrl = (blob: Blob) =>
  new Promise<string>((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result));
    r.onerror = () => reject(r.error);
    r.readAsDataURL(blob);
  });

const fetchDataUrl = async (path: string) => {
  const res = await fetch(path);
  if (!res.ok) throw new Error(`fetch ${path} failed`);
  return blobToDataUrl(await res.blob());
};

/** resolve a url(...) inside a rule against that stylesheet's own location, so fonts keep a real address */
const absoluteUrls = (css: string, base: string) =>
  css.replace(/url\((["']?)([^)"']+)\1\)/g, (all: string, _q: string, u: string) => {
    if (/^(data:|#|https?:\/\/)/i.test(u)) return all;
    try {
      return `url(${new URL(u, base).href})`;
    } catch {
      return all;
    }
  });

/** every rule the page is using, flattened into one stylesheet, with its urls made absolute */
const collectCss = () => {
  const parts: string[] = [];
  for (const sheet of [...document.styleSheets]) {
    let rules: CSSRuleList | undefined;
    try {
      rules = sheet.cssRules;
    } catch {
      rules = undefined; // a cross-origin sheet: nothing we can inline
    }
    if (!rules) continue;
    const base = sheet.href ?? document.baseURI;
    for (const rule of [...rules]) parts.push(absoluteUrls(rule.cssText, base));
  }
  return parts.join("\n");
};

const sameOriginPath = (u: string): string | null => {
  if (u.startsWith("/")) return u;
  if (u.startsWith(location.origin)) return u.slice(location.origin.length);
  return null;
};

const inlineCssUrls = async (css: string) => {
  const paths = new Set<string>();
  for (const m of css.matchAll(/url\((["']?)([^)"']+)\1\)/g)) {
    const path = sameOriginPath(m[2]);
    if (path) paths.add(path);
  }
  const map = new Map<string, string>();
  await Promise.all(
    [...paths].map(async (p) => {
      try {
        map.set(p, await fetchDataUrl(p));
      } catch {
        /* leave the address in place */
      }
    }),
  );
  return css.replace(/url\((["']?)([^)"']+)\1\)/g, (all: string, _q: string, u: string) => {
    const path = sameOriginPath(u);
    return path && map.has(path) ? `url(${map.get(path)})` : all;
  });
};

const stamp = () => {
  const d = new Date();
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}${p(d.getMonth() + 1)}${p(d.getDate())}-${p(d.getHours())}${p(d.getMinutes())}`;
};

export async function exportSharePage() {
  const css = await inlineCssUrls(collectCss());
  const clone = document.documentElement.cloneNode(true) as HTMLElement;

  // a snapshot, not an app: no scripts, no external stylesheets, no font preloads
  clone.querySelectorAll("script, link[rel='stylesheet'], link[rel='preload'], style").forEach((n) => n.remove());

  const style = document.createElement("style");
  style.textContent = css;
  clone.querySelector("head")?.appendChild(style);

  // the stock and platform logos come along as data URIs too
  const imgs = [...clone.querySelectorAll("img")];
  await Promise.all(
    imgs.map(async (img) => {
      const src = img.getAttribute("src") ?? "";
      const path = sameOriginPath(src);
      if (!path) return;
      try {
        img.setAttribute("src", await fetchDataUrl(path));
        img.removeAttribute("srcset");
      } catch {
        /* keep the path */
      }
    }),
  );

  const note = document.createElement("div");
  note.setAttribute(
    "style",
    "position:fixed;left:16px;bottom:14px;z-index:9999;padding:6px 10px;border-radius:8px;" +
      "font:500 11px/1.3 system-ui,-apple-system,sans-serif;color:#6f6f75;background:rgba(255,255,255,.72);" +
      "box-shadow:0 2px 10px rgba(0,0,0,.08);backdrop-filter:blur(6px)",
  );
  note.textContent = `Discovery One · 分享快照 · ${new Date().toLocaleString()}`;
  clone.querySelector("body")?.appendChild(note);

  const html = `<!doctype html>\n${clone.outerHTML}`;
  const blob = new Blob([html], { type: "text/html;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = `discovery-one-${stamp()}.html`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}
