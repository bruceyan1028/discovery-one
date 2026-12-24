export type ModelMetric = "intelligence" | "coding" | "speed" | "price" | "latency";

type Scores = Partial<Record<ModelMetric, number | null>>;

/** Keep the same shortlist when a publisher hasn't measured every model. */
export function rankModels<T extends Scores>(
  models: readonly T[],
  metric: ModelMetric,
  overall: boolean,
) {
  const direction = metric === "price" || metric === "latency" ? 1 : -1;
  const rows = models.map((model) => {
    const score = model[metric];
    return { model, value: typeof score === "number" && Number.isFinite(score) ? score : null };
  });
  rows.sort((a, b) => {
    if (a.value === null) return b.value === null ? 0 : 1;
    if (b.value === null) return -1;
    return overall ? direction * (a.value - b.value) : 0;
  });
  return rows.slice(0, 12).map(({ model, value }, index) => ({
    model,
    value,
    rank: value === null ? null : index + 1,
  }));
}
