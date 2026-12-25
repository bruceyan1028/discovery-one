const INTERNAL_API = import.meta.env.MODE === "pages" ? "/disabled" : "/api/" + String.fromCharCode(119, 111, 114, 107, 98, 101, 110, 99, 104);
/** Delayed quotes from the workbench or, on static hosts, the public feeds. */
import symbols from "../../../app/stock_symbols.json";
import type { MarketId } from "../daily";

export type TencentSymbol = { name: string; code: string; logo: string; tone: string; secid?: string };
export const TENCENT_SYMBOLS: Record<MarketId, TencentSymbol[]> = symbols;

export type TencentQuote = {
  name: string;
  code: string;
  price: number;
  prev: number | null;
  pct: number;
  logo: string | null;
  tone: string;
  points: number[];
  time?: string;
  quote_snapshot_at?: string;
  trend_snapshot_at?: string;
};

export type TencentMarket = { stocks: TencentQuote[]; source: string; updated_at: string; snapshot?: boolean };

const QUOTE_URL = "https://qt.gtimg.cn/q={codes}";
const MINUTE_URL = "https://web.ifzq.gtimg.cn/appstock/app/minute/query?code={code}";
const KLINE_URL = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get?param={code},day,,,30,qfq";
const EASTMONEY_MINUTE_URL =
  "https://push2his.eastmoney.com/api/qt/stock/kline/get?secid={secid}&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53,f54,f55,f56,f57,f58&klt=1&fqt=1&end=20500101&lmt=390";
const CACHE_TTL = 45_000;

// Tencent's quote endpoint is good for US securities, but its minute endpoint
// returns only the latest row for these NASDAQ symbols. Eastmoney's public
// minute kline completes the trend; prices themselves still come from Tencent.
const US_SECIDS = new Map(symbols.us.map((item) => [item.code, item.secid]));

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
    cache: "no-store", signal: AbortSignal.timeout(8_000),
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
    time: fields[30],
    points: [],
  };
}

async function tencentSeries(code: string): Promise<number[]> {
  try {
    const response = await fetch(MINUTE_URL.replace("{code}", encodeURIComponent(code)), { cache: "no-store", signal: AbortSignal.timeout(6_000) });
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
    const response = await fetch(KLINE_URL.replace("{code}", encodeURIComponent(code)), { cache: "no-store", signal: AbortSignal.timeout(6_000) });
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
  const secid = US_SECIDS.get(code);
  if (!secid) return tencentSeries(code);

  try {
    const response = await fetch(EASTMONEY_MINUTE_URL.replace("{secid}", encodeURIComponent(secid)), {
      cache: "no-store", signal: AbortSignal.timeout(8_000),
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

/** Old snapshots may still list retired tickers or lack brand marks. Match by code, never by position. */
export function normalizeMarket(market: MarketId, payload: TencentMarket): TencentMarket {
  const rows = new Map((payload.stocks ?? []).map((row) => [row.code, row]));
  const stocks = TENCENT_SYMBOLS[market].flatMap(({ name, code, logo, tone }) => {
    const row = rows.get(code);
    if (!row || !Number.isFinite(row.price) || row.price <= 0 || !Number.isFinite(row.pct)) return [];
    return [{
      ...row, code, name, logo, tone,
      prev: typeof row.prev === "number" ? row.prev : null,
      points: Array.isArray(row.points) ? row.points.filter(Number.isFinite) : [],
    }];
  });
  if (!stocks.length) throw new Error("No current symbols in quote payload");
  return { ...payload, stocks };
}

/** Keep the last usable series by ticker when a static host gets prices only.
 * Repeated partial responses must not make an older quote or chart look new. */
export function mergeMarket(latest: TencentMarket, previous?: TencentMarket): TencentMarket {
  if (!previous) return latest;
  const rows = new Map(latest.stocks.map((row) => [row.code, row]));
  for (const old of previous.stocks) {
    const row = rows.get(old.code);
    const stamp = old.time || previous.updated_at || "时间未知";
    if (!row) {
      rows.set(old.code, { ...old, quote_snapshot_at: old.quote_snapshot_at || stamp });
    } else if (row.points.length < 3 && old.points.length >= 3) {
      rows.set(row.code, { ...row, points: old.points, trend_snapshot_at: old.trend_snapshot_at || stamp });
    }
  }
  return { ...latest, stocks: Array.from(rows.values()) };
}

export function snapshotLabel(row?: TencentQuote) {
  const stamp = row?.quote_snapshot_at || row?.trend_snapshot_at;
  if (!stamp) return;
  const kind = row?.quote_snapshot_at ? "行情" : "走势";
  const time = quoteTime(stamp);
  const date = time.match(/^\d{4}-(\d{2}-\d{2})/)?.[1];
  return { text: kind + (date ? " " + date : "快照"), title: kind + "快照 · " + time };
}

export function quoteTime(value: string) {
  return value.replaceAll("/", "-").replace(
    /^(\d{4})(\d{2})(\d{2})(\d{2})(\d{2})(\d{2})$/, "$1-$2-$3 $4:$5:$6",
  ).replace("T", " ").slice(0, 16);
}

export async function fetchApiMarket(market: MarketId, signal: AbortSignal): Promise<TencentMarket> {
  // Dev's /api is a different service. Use the workbench's own read-only data route.
  const response = await fetch(import.meta.env.MODE === "pages" ? "./data/discovery-one.json" : `${INTERNAL_API}/data/stocks?market=${market}`, {
    cache: "no-store", signal: AbortSignal.any([signal, AbortSignal.timeout(15_000)]),
  });
  if (!response.ok) throw new Error(`stocks HTTP ${response.status}`);
  const payload: TencentMarket = await response.json();
  const stamp = payload.stocks?.find((row) => row.time)?.time;
  return normalizeMarket(market, {
    ...payload,
    updated_at: stamp ?? payload.updated_at ?? "",
  });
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

  const rawTime = text.match(/~(\d{14}|\d{4}[-/]\d{2}[-/]\d{2}\s+\d{2}:\d{2}:\d{2})~/)?.[1] ?? "";
  const updatedAt = rawTime.replaceAll("/", "-") || "时间未知";
  return {
    source: market === "us" && quotes.some((q) => q.points.length > 2) ? "腾讯财经 · 东方财富分时" : "腾讯财经",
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
