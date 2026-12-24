// One identity for a publisher across Artificial Analysis and Hugging Face.
// Preserve distinct repository owners even when their models have identical names.
const aliases = new Map(Object.entries({
  "meta-models": "meta", facebook: "meta", "meta-llama": "meta",
  alibaba: "qwen", "deepseek-ai": "deepseek", moonshotai: "kimi",
  "moonshot ai": "kimi", "thinking machines": "thinkingmachines",
  "thinking machines lab": "thinkingmachines", minimaxai: "minimax",
  xiaomimimo: "xiaomi", "mistral ai": "mistralai", "z.ai": "zai-org",
  "institute of foundation models": "ifm", "stepfun-ai": "stepfun",
}));

function publisher(owner: string) {
  const key = owner.trim().toLowerCase();
  return aliases.get(key) ?? key;
}

// OKLCH lets luminance and hue vary independently. The dark theme lifts
// luminance without changing the hue associated with a publisher.
type Tone = readonly [lightness: number, chroma: number, hue: number];
const signature = new Map<string, Tone>(Object.entries<Tone>({
  anthropic: [60, .155, 38], openai: [54, .103, 177],
  google: [56, .190, 257], meta: [51, .188, 283], kimi: [55, .174, 335],
  "ornith-ai": [54, .112, 226], "mindlab-research": [58, .178, 306],
  reflection: [50, .105, 148], deepseek: [49, .195, 263],
  minimax: [59, .185, 10], thinkingmachines: [59, .104, 191],
  rmdwllc: [63, .137, 69], qwen: [61, .168, 281],
  "zai-org": [54, .126, 157], nvidia: [55, .133, 127],
  tencent: [59, .152, 243], "intel-ai": [61, .111, 199],
  "dots-studio": [46, .099, 314], mistralai: [50, .157, 18],
  microsoft: [45, .117, 239], xiaomi: [56, .141, 58],
  openbmb: [55, .155, 298], allenai: [52, .131, 92],
  internlm: [63, .127, 350], stepfun: [47, .100, 195],
}));

function coordinates([lightness, chroma, hue]: Tone) {
  const angle = hue * Math.PI / 180;
  return [lightness / 100, chroma * Math.cos(angle), chroma * Math.sin(angle)];
}

/** Allocate unfamiliar publishers once for both complete lists, before filtering.
 * Walk the hue circle until the color is distinct in OKLab. Relax the minimum
 * distance only for exceptionally crowded lists, never reuse a color slot.
 */
export function modelColors(owners: readonly string[]) {
  const colors = new Map(signature);
  const used = Array.from(colors.values(), coordinates);
  for (const key of [...new Set(owners.map(publisher))].sort()) {
    if (colors.has(key)) continue;
    let hash = 0;
    for (const char of key) hash = (Math.imul(hash, 31) + char.charCodeAt(0)) >>> 0;
    for (let i = 0; ; i++) {
      const tone: Tone = [46 + ((hash + i) % 4) * 6, .11, (hash % 360 + 137.508 * i) % 360];
      const [l, a, b] = coordinates(tone);
      const distance = .073 / (1 + Math.floor(i / 96));
      if (used.some(([x, y, z]) => (x - l) ** 2 + (y - a) ** 2 + (z - b) ** 2 < distance ** 2)) continue;
      colors.set(key, tone);
      used.push([l, a, b]);
      break;
    }
  }
  return (owner: string) => {
    const [l, c, h] = colors.get(publisher(owner))!;
    return `oklch(${l}% ${c} ${h})`;
  };
}
