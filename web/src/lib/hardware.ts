export type HardwareView = "hot" | "latest" | "catalog";

export const hardwareViews: [HardwareView, string][] = [
  ["hot", "热度榜"], ["latest", "最新发布"], ["catalog", "资料库"],
];

type Entry = {
  marketEvent?: boolean;
  publishedAt?: string;
  releaseStatus?: string;
  heatRank?: number;
};

/** Never use the price check, collection timestamp or a campaign countdown as a launch date. */
export function hardwareList<T extends Entry>(items: readonly T[], view: HardwareView) {
  if (view === "catalog") return items.filter(item => !item.marketEvent);
  if (view === "hot") return items
    .filter(item => item.marketEvent && (item.heatRank ?? 0) > 0)
    .sort((a, b) => a.heatRank! - b.heatRank!);
  return items
    .filter(item => item.marketEvent && item.releaseStatus !== "交付动态" &&
      item.publishedAt && Number.isFinite(Date.parse(item.publishedAt)))
    .sort((a, b) => Date.parse(b.publishedAt!) - Date.parse(a.publishedAt!));
}

type Metrics = { votes?: number; comments?: number; backers?: number };

export function indicators(source: Metrics) {
  const pairs: [string, number | undefined][] = [
    ["票", source.votes], ["条评论", source.comments], ["人支持", source.backers],
  ];
  return pairs.flatMap(([unit, value]) =>
    value == null ? [] : [value.toLocaleString("zh-CN") + " " + unit]);
}
