/** Keep machine-translated headlines from renaming the products they describe.
 *
 * Google's generic fallback can be useful for the prose around a headline, but
 * it also translates model names literally (Claude Haiku -> 克劳德俳句). A
 * headline is only used when every product/company name in the source title is
 * still present; otherwise the source title is safer than a polished mistake.
 */
const PRODUCT_NAMES =
  /\b(?:Claude(?:\s+(?:Opus|Sonnet|Haiku))?|GPT[-\s]?\d+(?:\.\d+)?|Gemini(?:\s+\d+(?:\.\d+)?)?|Qwen[-\w.]*|Llama[-\w.]*|Mistral(?:\s+(?:Large|Small|Medium))?|DeepSeek[-\w.]*|Grok[-\w.]*|Kimi[-\w.]*|GLM[-\w.]*|MiniMax|Skywork|SkyAudio|Opus|Sonnet|Haiku)\b/gi;
const COMPANY_NAMES =
  /\b(?:OpenAI|Anthropic|Google DeepMind|DeepMind|Mistral AI|Hugging Face|Meta AI)\b/gi;

const REPAIRS: [RegExp, string][] = [
  [/克劳德\s*俳句/gi, "Claude Haiku"],
  [/克劳德\s*十四行诗/gi, "Claude Sonnet"],
  [/克劳德\s*作品/gi, "Claude Opus"],
  [/克劳德/gi, "Claude"],
];

const names = (text: string) => [...new Set([...text.matchAll(PRODUCT_NAMES), ...text.matchAll(COMPANY_NAMES)].map((m) => m[0]))];

export function readableTitle(original: string, translated?: string | null): string {
  const source = original.trim();
  const candidate = (translated || "").trim();
  if (!candidate) return source;

  const repaired = REPAIRS.reduce((text, [pattern, value]) => text.replace(pattern, value), candidate);
  const missing = names(source).filter((name) => !repaired.toLowerCase().includes(name.toLowerCase()));
  return missing.length ? source : repaired;
}
