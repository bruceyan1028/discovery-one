/** Cover art for the daily picks: a real image when the reader payload carries one, otherwise a deterministic
    abstract gradient seeded by the story's id and tinted by its source tone. */
import type { Article } from "../articles";

/** FNV-1a: stable across runs, so a story keeps the same cover on every render */
const hash = (value: string): number => {
  let h = 2166136261;
  for (let i = 0; i < value.length; i++) {
    h ^= value.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return h >>> 0;
};

/** hue, saturation and lightness of a #rrggbb tone; a neutral blue-grey when the tone is not a hex colour */
const hexHsl = (hex?: string | null): [number, number, number] => {
  const match = /^#?([0-9a-f]{6})$/i.exec((hex ?? "").trim());
  if (!match) return [214, 18, 58];
  const n = parseInt(match[1], 16);
  const r = ((n >> 16) & 255) / 255;
  const g = ((n >> 8) & 255) / 255;
  const b = (n & 255) / 255;
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  const d = max - min;
  if (!d) return [214, 8, Math.round(l * 100)];
  const s = d / (1 - Math.abs(2 * l - 1));
  let h = max === r ? ((g - b) / d) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  h *= 60;
  if (h < 0) h += 360;
  return [h, s * 100, l * 100];
};

/** the first real image URL in a reader view (video posters may be CSS gradients, which are not images) */
const firstImage = (view: unknown): string | null => {
  if (!view || typeof view !== "object") return null;
  const v = view as Record<string, unknown>;
  const candidates: unknown[] = [v.cover, v.image, v.poster];
  if (Array.isArray(v.images)) candidates.push(...v.images);
  if (v.video && typeof v.video === "object") candidates.push((v.video as Record<string, unknown>).poster);
  if (Array.isArray(v.blocks)) {
    for (const block of v.blocks) {
      if (!block || typeof block !== "object") continue;
      const b = block as Record<string, unknown>;
      candidates.push(b.url, b.poster);
    }
  }
  for (const c of candidates) {
    if (typeof c !== "string") continue;
    if (!/^(https?:\/\/|\/|data:image\/)/i.test(c)) continue;
    return c;
  }
  return null;
};

/** a card's cover: a real image when the pipeline found one, plus the seeded thermal art used when it did not */
export type CoverArt = { image: string | null; background: string };

/** the pipeline's cover first, then anything the reader payload carries, then the generated art */
export function coverArt(article: Article, view?: unknown): CoverArt {
  const image = firstImage({ cover: article.image }) ?? firstImage(view);

  const seed = hash(article.id);
  const [h0, s0] = hexHsl(article.tone);
  // the whole cover stays in thermal-map hues: white-hot highlight, orange-yellow field, red mid, purple-black shadow
  const h1 = (h0 + 6 + (seed % 14)) % 360;
  const h2 = (h0 - 22 - ((seed >> 5) % 28) + 360) % 360;
  const h3 = (h0 + 246 + ((seed >> 11) % 48)) % 360;
  const x1 = 12 + (seed % 42);
  const y1 = 8 + ((seed >> 3) % 34);
  const x2 = 52 + ((seed >> 7) % 42);
  const y2 = 54 + ((seed >> 13) % 40);
  const sunX = 20 + (seed % 56);
  const sunY = 12 + ((seed >> 3) % 28);
  const sat = Math.round(58 + Math.min(22, s0 * 0.35));

  return {
    image,
    // kept underneath a real photo too: a blocked or failed image falls back to the thermal art
    background: [
      `radial-gradient(circle at ${sunX}% ${sunY}%, rgba(255, 249, 238, 0.92) 0 2.5%, rgba(255, 214, 168, 0.55) 3.5% 13%, transparent 26%)`,
      `radial-gradient(115% 90% at ${x1}% ${y1}%, hsl(${h1} ${sat}% 66%) 0%, transparent 56%)`,
      `radial-gradient(90% 80% at ${x2}% ${y2}%, hsl(${h2} ${sat}% 48%) 0%, transparent 62%)`,
      `radial-gradient(140% 110% at ${100 - x1}% ${100 - y1}%, hsl(${h3} ${Math.round(sat * 0.55)}% 22%) 0%, transparent 68%)`,
      `linear-gradient(165deg, hsl(${h0} 30% 22%) 0%, hsl(${h3} 26% 10%) 58%, #0b0a0e 100%)`,
    ].join(", "),
  };
}
