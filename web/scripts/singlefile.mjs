/**
 * Fold the built app into one self-contained HTML file: the bundle and stylesheet inlined, and every font and logo
 * turned into a data URI. The result opens straight from disk (file://) with no server and no sibling folders.
 *
 *   node scripts/singlefile.mjs        (after `npm run build`)
 */
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { extname, join } from "node:path";

const dist = join(process.cwd(), "dist");
const out = join(dist, "discovery-one.html");
const read = (p) => readFileSync(join(dist, p.replace(/^\//, "")), "utf8");

const MIME = {
  ".svg": "image/svg+xml",
  ".png": "image/png",
  ".jpg": "image/jpeg",
  ".jpeg": "image/jpeg",
  ".webp": "image/webp",
  ".woff2": "font/woff2",
  ".woff": "font/woff",
};

const dataUri = (path) => {
  const file = join(dist, path.replace(/^\//, ""));
  if (!existsSync(file)) return null;
  const mime = MIME[extname(file).toLowerCase()] ?? "application/octet-stream";
  return `data:${mime};base64,${readFileSync(file).toString("base64")}`;
};

let html = readFileSync(join(dist, "index.html"), "utf8");

const scriptTag = html.match(/<script type="module"[^>]*src="([^"]+)"[^>]*><\/script>/);
const styleTag = html.match(/<link rel="stylesheet"[^>]*href="([^"]+)"[^>]*>/);
if (!scriptTag || !styleTag) {
  console.error("singlefile: could not find the built script or stylesheet in dist/index.html");
  process.exit(1);
}
const js = read(scriptTag[1]).replace(/<\/script/gi, "<\\/script");
const css = read(styleTag[1]);

html = html
  .replace(scriptTag[0], () => `<script type="module">${js}</script>`)
  .replace(styleTag[0], () => `<style>${css}</style>`)
  // the preload hints point at /fonts; the fonts are embedded instead
  .replace(/<link rel="preload"[^>]*>/g, "");

// fonts first (they sit in CSS url(...) and in the head's preloads)
html = html.replace(/url\(["']?\/fonts\/([^)"']+)["']?\)/g, (match, name) => {
  const uri = dataUri(`/fonts/${name}`);
  return uri ? `url(${uri})` : match;
});
html = html.replace(/\/fonts\/([A-Za-z0-9._-]+)/g, (match, name) => dataUri(`/fonts/${name}`) ?? match);

// then the stock logos, which live as strings like "/logos/nvidia.svg"
html = html.replace(/\/logos\/([A-Za-z0-9._-]+)/g, (match, name) => dataUri(`/logos/${name}`) ?? match);

// the pipeline's snapshot, when the build carried one: the file:// copy opens on live data
const snapshotPath = join(dist, "data", "discovery-one.json");
if (existsSync(snapshotPath)) {
  const json = readFileSync(snapshotPath, "utf8").replace(/<\/script/gi, "<\\/script");
  html = html.replace("</head>", `<script>window.__DISCOVERY_ONE_DATA__ = ${json};</script></head>`);
}

writeFileSync(out, html);

const leftovers = ["/assets/", "/fonts/", "/logos/"].filter((needle) => html.includes(needle));
const kb = Math.round(readFileSync(out).length / 1024);
console.log(`singlefile: wrote dist/discovery-one.html (${kb} KB)`);
if (leftovers.length) console.warn(`singlefile: still references ${leftovers.join(", ")}`);
