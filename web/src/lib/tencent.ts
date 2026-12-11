/** Market quotes for the daily board.
 *
 * The board asks the app's own `/api/stocks` first (US minute series from Sina;
 * Tencent's US minute endpoint returns a single point, which used to draw a
 * flat line). A static build ranks next with the quotes baked into its
 * snapshot, and only then reads Tencent's public endpoints in the browser —
 * both send `Access-Control-Allow-Origin: *`.
 */

import type { MarketId } from "../daily";

export type TencentSymbol = { name: string; code: string; logo?: string; tone: string };

export const TENCENT_SYMBOLS: Record<MarketId, TencentSymbol[]> = {
  us: [
    { name: "英伟达", code: "usNVDA", logo: "logos/nvidia.svg", tone: "#76b900" },
    { name: "AMD", code: "usAMD", logo: "logos/amd.svg", tone: "#ed1c24" },
    { name: "微软", code: "usMSFT", logo: "logos/microsoft.svg", tone: "#0078d4" },
    { name: "谷歌", code: "usGOOGL", logo: "logos/google.svg", tone: "#4285f4" },
    { name: "Meta", code: "usMETA", logo: "logos/meta.svg", tone: "#0866ff" },
    { name: "特斯拉", code: "usTSLA", logo: "logos/tesla.svg", tone: "#e82127" },
    { name: "苹果", code: "usAAPL", logo: "logos/apple.svg", tone: "#0f0f10" },
    { name: "博通", code: "usAVGO", tone: "#cc0000" },
  ],
  cn: [
    { name: "寒武纪", code: "sh688256", logo: "logos/cambricon.png", tone: "#c0392b" },
    { name: "摩尔线程", code: "sh688795", logo: "logos/mthreads.png", tone: "#e4572e" },
    { name: "中芯国际", code: "sh688981", logo: "logos/smic.png", tone: "#0f62fe" },
    { name: "海光信息", code: "sh688041", logo: "logos/hygon.png", tone: "#2e8b8b" },
    { name: "中际旭创", code: "sz300308", logo: "logos/innolight.png", tone: "#c23e1c" },
    { name: "新易盛", code: "sz300502", logo: "logos/eoptolink.png", tone: "#7a5bd0" },
    { name: "科大讯飞", code: "sz002230", tone: "#2f6fd0" },
    { name: "金山办公", code: "sh688111", tone: "#e04b3a" },
  ],
  hk: [
    { name: "腾讯控股", code: "hk00700", logo: "logos/tencent.svg", tone: "#1f9d55" },
    { name: "阿里巴巴", code: "hk09988", logo: "logos/alibaba.svg", tone: "#ff6a00" },
    { name: "百度集团", code: "hk09888", logo: "logos/baidu.svg", tone: "#2932e1" },
    { name: "小米集团", code: "hk01810", logo: "logos/xiaomi.svg", tone: "#ff6900" },
    { name: "快手", code: "hk01024", logo: "logos/kuaishou.svg", tone: "#ff5000" },
    { name: "地平线机器人", code: "hk09660", logo: "logos/horizon.png", tone: "#6c5ce7" },
    { name: "范式智能", code: "hk06682", tone: "#4a6cf7" },
    { name: "优必选", code: "hk09880", tone: "#3d7a5a" },
  ],
};

export type TencentQuote = {
  name: string;
  code: string;
  price: number;
  prev: number | null;
  pct: number;
  logo: string | null;
  tone: string;
  points: number[];
};

export type TencentMarket = { stocks: TencentQuote[]; source: string; updated_at: string };

const QUOTE_URL = "https://qt.gtimg.cn/q={codes}";
const MINUTE_URL = "https://web.ifzq.gtimg.cn/appstock/app/minute/query?code={code}";
const KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={code},day,,,30,qfq";
const EASTMONEY_MINUTE_URL =
  "https://push2his.eastmoney.com/api/qt/stock/kline/get?secid={secid}&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58&klt=1&fqt=1&end=20500101&lmt=390";
const CACHE_TTL = 45_000;

// Tencent's quote endpoint is good for US securities, but its minute endpoint
// returns only the latest row for these NASDAQ symbols. Eastmoney's public
// minute kline completes the trend; prices themselves still come from Tencent.
const US_SECIDS: Record<string, string> = {
  usNVDA: "105.NVDA",
  usAMD: "105.AMD",
  usMSFT: "105.MSFT",
  usGOOGL: "105.GOOGL",
  usMETA: "105.META",
  usTSLA: "105.TSLA",
  usAAPL: "105.AAPL",
  usAVGO: "105.AVGO",
};

const cache = new Map<MarketId, { at: number; value: TencentMarket }>();
const inflight = new Map<MarketId, Promise<TencentMarket>>();

const number = (value: unknown): number | null => {
  const parsed = Number(value);
  return Number.isFinite(parsed) ? parsed : null;
};

function decodeQuote(buffer: ArrayBuffer): string {
  try {
    return new TextDecoder("gbk").decode(buffer);
  } catch {
    return new TextDecoder().decode(buffer);
  }
}

async function quotePayload(symbols: TencentSymbol[]): Promise<string> {
  const codes = symbols.map((symbol) => symbol.code).join(",");
  const response = await fetch(QUOTE_URL.replace("{codes}", codes), {
    cache: "no-store",
  });
  if (!response.ok) throw new Error(`Tencent quote HTTP ${response.status}`);
  return decodeQuote(await response.arrayBuffer());
}

function parseQuote(text: string, symbol: TencentSymbol): TencentQuote | null {
  const marker = `v_${symbol.code}="`;
  const start = text.indexOf(marker);
  if (start < 0) return null;
  const raw = text.slice(start + marker.length).split('"', 1)[0];
  const fields = raw.split("~");
  if (fields.length < 35) return null;
  const price = number(fields[3]);
  const prev = number(fields[4]);
  if (price == null || !price) return null;
  const pct = number(fields[32]) ?? (prev ? ((price - prev) / prev) * 100 : 0);
  return {
    name: symbol.name,
    code: symbol.code,
    price,
    prev,
    pct,
    logo: symbol.logo ?? null,
    tone: symbol.tone,
    points: [],
  };
}

async function tencentSeries(code: string): Promise<number[]> {
  try {
    const response = await fetch(MINUTE_URL.replace("{code}", encodeURIComponent(code)), { cache: "no-store" });
    if (response.ok) {
      const payload = (await response.json()) as {
        data?: Record<string, { data?: { data?: string[] } }>;
      };
      const rows = payload.data?.[code]?.data?.data ?? [];
      const points = rows
        .map((row) => number(String(row).trim().split(/\s+/)[1]))
        .filter((point): point is number => point != null);
      if (points.length >= 3) return points.slice(-180);
    }
  } catch {
    // The daily series is an equally valid fallback when the minute feed is down.
  }
  try {
    const response = await fetch(KLINE_URL.replace("{code}", encodeURIComponent(code)), { cache: "no-store" });
    if (!response.ok) return [];
    const payload = (await response.json()) as {
      data?: Record<string, { day?: unknown[][]; qfqday?: unknown[][] }>;
    };
    const node = payload.data?.[code];
    const rows = node?.qfqday ?? node?.day ?? [];
    return rows
      .map((row) => number(row[2]))
      .filter((point): point is number => point != null)
      .slice(-30);
  } catch {
    return [];
  }
}

async function series(code: string): Promise<number[]> {
  const secid = US_SECIDS[code];
  if (!secid) return tencentSeries(code);

  try {
    const response = await fetch(EASTMONEY_MINUTE_URL.replace("{secid}", encodeURIComponent(secid)), {
      cache: "no-store",
    });
    if (response.ok) {
      const payload = (await response.json()) as { data?: { klines?: string[] } };
      const rows = payload.data?.klines ?? [];
      const points = rows
        .map((row) => number(row.split(",")[2]))
        .filter((point): point is number => point != null)
        .slice(-390);
      if (points.length > 2) return points;
    }
  } catch {
    // Tencent's daily closes still give the tile a visible trend.
  }
  return tencentSeries(code);
}

async function apiMarket(market: MarketId): Promise<TencentMarket> {
  const response = await fetch(`/api/stocks?market=${market}`, { cache: "no-store" });
  if (!response.ok) throw new Error(`stocks API HTTP ${response.status}`);
  const payload = (await response.json()) as {
    source?: string;
    updated_at?: string;
    stocks?: {
      name?: string;
      code?: string;
      price?: number;
      prev?: number | null;
      pct?: number;
      logo?: string | null;
      tone?: string;
      points?: number[];
      time?: string;
    }[];
  };
  const rows = (payload.stocks ?? []).filter((row) => row.code && typeof row.price === "number" && row.price);
  if (!rows.length) throw new Error("stocks API returned no quotes");
  // the quote's own timestamp (US Eastern for a US board), not the server clock
  const stamp = rows.find((row) => row.time)?.time ?? payload.updated_at ?? "";
  return {
    stocks: rows.map((row) => ({
      name: row.name ?? row.code ?? "",
      code: row.code as string,
      price: row.price as number,
      prev: typeof row.prev === "number" ? row.prev : null,
      pct: typeof row.pct === "number" ? row.pct : 0,
      logo: row.logo ?? null,
      tone: row.tone ?? "#c26b4f",
      points: Array.isArray(row.points) ? row.points : [],
    })),
    source: payload.source ?? "腾讯财经",
    updated_at: stamp,
  };
}

export async function fetchApiMarket(market: MarketId): Promise<TencentMarket> {
  return apiMarket(market);
}

async function directMarket(market: MarketId): Promise<TencentMarket> {
  const symbols = TENCENT_SYMBOLS[market];
  const text = await quotePayload(symbols);
  const quotes = symbols.map((symbol) => parseQuote(text, symbol)).filter((quote): quote is TencentQuote => !!quote);
  if (!quotes.length) throw new Error("Tencent returned no quotes");

  const points = await Promise.allSettled(symbols.map((symbol) => series(symbol.code)));
  symbols.forEach((symbol, index) => {
    const quote = quotes.find((item) => item.code === symbol.code);
    if (!quote) return;
    const result = points[index];
    if (result?.status === "fulfilled") quote.points = result.value;
  });

  const rawTime = text.match(/~(\d{4}[-/]\d{2}[-/]\d{2}\s+\d{2}:\d{2}:\d{2})~/)?.[1] ?? "";
  const updatedAt = rawTime.replaceAll("/", "-") || new Date().toISOString().slice(0, 19).replace("T", " ");
  return {
    source: market === "us" ? "腾讯财经 · 东方财富分时" : "腾讯财经",
    updated_at: updatedAt,
    stocks: quotes,
  };
}

/** The public endpoints, for a static build that has neither an API nor baked quotes. */
export async function fetchDirectMarket(market: MarketId): Promise<TencentMarket> {
  const hit = cache.get(market);
  if (hit && Date.now() - hit.at < CACHE_TTL) return hit.value;
  const running = inflight.get(market);
  if (running) return running;

  const task = directMarket(market)
    .then((value) => {
      cache.set(market, { at: Date.now(), value });
      return value;
    })
    .finally(() => inflight.delete(market));
  inflight.set(market, task);
  return task;
}
